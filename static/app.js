"use strict";

const $ = id => document.getElementById(id);
let dashboard, current, recorder, timer;
let busy = false;

async function request(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw Error(data.error);
  return data;
}

function status(message) {
  $("status").textContent = message;
}

function add(tag, text, parent, className) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  parent.append(element);
  return element;
}

function updateControls() {
  const available = current?.day === dashboard?.day && current?.backend === dashboard?.provider;
  const recording = recorder?.state === "recording";
  $("refresh").disabled = busy || recording;
  $("answer").hidden = !available || current?.state !== "ringing";
  $("record").hidden = !available || current?.state !== "active" || recording;
  $("hangup").hidden = !available || current?.state !== "active" || recording;
  $("stop").hidden = !recording;
  for (const id of ["answer", "record", "hangup"]) $(id).disabled = busy;
  for (const button of $("calls").querySelectorAll("button")) button.disabled = busy || recording;
}

function showCall(trace) {
  current = trace;
  $("call-title").textContent = trace.phone;
  $("call-state").textContent = trace.state;
  $("call-meta").textContent = `Prompt ${trace.prompt_version} · ${trace.backend} · Scheduled ${trace.scheduled_at}`;
  $("transcript").replaceChildren();
  for (const turn of trace.transcript) {
    const item = add("li", "", $("transcript"), turn.speaker);
    const label = turn.speaker === "agent" ? "Agent" : "Caller";
    add("span", turn.uncertain ? `${label} · uncertain audio` : label, item, "speaker");
    add("p", turn.text || "[No intelligible speech]", item).dir = "auto";
    if (turn.has_audio) {
      const audio = add("audio", "", item);
      audio.controls = true;
      audio.preload = "none";
      audio.src = `/api/calls/${trace.id}/audio/${turn.seq}`;
    }
  }
  $("result").hidden = !trace.intent;
  if (trace.intent) {
    $("gate").textContent = `${trace.gate} · ${trace.reason}`;
    $("fields").replaceChildren();
    for (const [field, value] of Object.entries(trace.intent)) {
      add("dt", field, $("fields"));
      add("dd", value ?? "—", $("fields"));
    }
    $("row").textContent = trace.row ? JSON.stringify(trace.row, null, 2) : "No preference row written.";
  }
  for (const button of $("calls").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.call === trace.id));
  }
  updateControls();
}

async function refresh() {
  dashboard = await request("/api/dashboard");
  $("environment").textContent = `${dashboard.provider} · Prompt ${dashboard.version}`;
  const job = dashboard.jobs[0];
  $("job").textContent = job ? `${job.queued} queued · ${job.started_at}` : "The daily job has not run.";
  $("numbers").replaceChildren();
  for (const number of dashboard.numbers) {
    const item = add("li", number.phone, $("numbers"));
    add("small", number.flag, item);
  }
  $("calls").replaceChildren();
  for (const call of dashboard.calls) {
    const button = add("button", call.phone, $("calls"));
    button.dataset.call = call.id;
    button.setAttribute("aria-pressed", String(current?.id === call.id));
    add("small", `${call.day} · ${call.state}`, button);
    button.onclick = () => work(async () => showCall(await request(`/api/calls/${call.id}`)));
  }
  updateControls();
}

async function work(task, message = "") {
  if (busy) return;
  busy = true;
  status(message);
  updateControls();
  try {
    await task();
  } catch (error) {
    status(error.message);
  } finally {
    busy = false;
    updateControls();
  }
}

async function send(action, audio) {
  const previous = current.revision;
  const headers = {"X-Survey-Request": "1", "X-Call-Revision": String(previous)};
  if (audio) headers["Content-Type"] = "audio/wav";
  const trace = await request(`/api/calls/${current.id}/${action}`, {method: "POST", headers, body: audio});
  showCall(trace);
  const players = $("transcript").querySelectorAll("audio");
  if (players.length && trace.transcript.some(turn => turn.has_audio && turn.seq > previous)) {
    players[players.length - 1].play().catch(() => {});
  }
  status("");
  await refresh();
}

async function wav(blob) {
  const context = new AudioContext();
  try {
    const decoded = await context.decodeAudioData(await blob.arrayBuffer());
    const length = Math.min(480000, Math.floor(decoded.duration * 16000));
    const rendered = new OfflineAudioContext(1, length, 16000);
    const source = rendered.createBufferSource();
    source.buffer = decoded;
    source.connect(rendered.destination);
    source.start();
    const samples = (await rendered.startRendering()).getChannelData(0);
    const bytes = new DataView(new ArrayBuffer(44 + samples.length * 2));
    function tag(offset, value) {
      for (let i = 0; i < value.length; i++) bytes.setUint8(offset + i, value.charCodeAt(i));
    }
    tag(0, "RIFF"); tag(8, "WAVE"); tag(12, "fmt "); tag(36, "data");
    bytes.setUint32(4, bytes.byteLength - 8, true);
    bytes.setUint32(16, 16, true);
    bytes.setUint16(20, 1, true);
    bytes.setUint16(22, 1, true);
    bytes.setUint32(24, 16000, true);
    bytes.setUint32(28, 32000, true);
    bytes.setUint16(32, 2, true);
    bytes.setUint16(34, 16, true);
    bytes.setUint32(40, samples.length * 2, true);
    samples.forEach((value, i) => bytes.setInt16(44 + i * 2, Math.max(-1, Math.min(1, value)) * 32767, true));
    return bytes.buffer;
  } finally {
    await context.close();
  }
}

$("refresh").onclick = () => work(async () => {
  await refresh();
  if (current) showCall(await request(`/api/calls/${current.id}`));
});
$("answer").onclick = () => work(() => send("answer"), "Starting the spoken session…");
$("hangup").onclick = () => work(() => send("hangup"), "Extracting the final intent…");
$("record").onclick = () => work(async () => {
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    throw Error("The microphone requires a supported browser on HTTPS or localhost.");
  }
  for (const player of $("transcript").querySelectorAll("audio")) player.pause();
  const stream = await navigator.mediaDevices.getUserMedia({audio: true});
  try {
    recorder = new MediaRecorder(stream);
    const chunks = [];
    recorder.ondataavailable = event => chunks.push(event.data);
    recorder.onerror = () => {
      clearTimeout(timer);
      stream.getTracks().forEach(track => track.stop());
      recorder = null;
      status("Could not record audio.");
      updateControls();
    };
    recorder.onstop = () => {
      clearTimeout(timer);
      stream.getTracks().forEach(track => track.stop());
      if (!recorder) return;
      const mime = recorder.mimeType;
      recorder = null;
      work(async () => send("turn", await wav(new Blob(chunks, {type: mime}))), "Transcribing and preparing a spoken reply…");
    };
    recorder.start();
    timer = setTimeout(() => { if (recorder?.state === "recording") recorder.stop(); }, 29000);
    status("Recording. Send when you finish speaking.");
  } catch (error) {
    stream.getTracks().forEach(track => track.stop());
    throw error;
  }
}, "Waiting for microphone permission…");
$("stop").onclick = () => { if (recorder?.state === "recording") recorder.stop(); };
work(refresh);
