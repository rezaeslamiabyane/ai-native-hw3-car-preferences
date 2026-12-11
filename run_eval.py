"""Run four audio-driven daily calls and write the observed traces."""
import argparse
import json
from pathlib import Path
import tempfile

from app import load_env, make_survey
from survey import DEMO_NUMBERS, ROOT
from voice import VoiceError


CASES = (
    ("Clear", ("clear", "confirm")),
    ("Noisy / overlapping voices", ("noisy", "unresolved")),
    ("Ambiguous", ("ambiguous", "unresolved")),
    ("Out of scope", ("refusal",)),
)


def evaluate(case, trace):
    row = trace["row"]
    actions = [turn["action"] for turn in trace["transcript"] if turn["speaker"] == "agent"]
    problems = []
    if trace["state"] != "done":
        problems.append("Call did not conclude.")
    if not any(t["speaker"] == "caller" for t in trace["transcript"]):
        problems.append("Caller audio did not produce a transcript turn.")
    if "open" not in actions or len(actions) < 2:
        problems.append("Spoken opening or reply is missing.")
    if trace["state"] == "done" and (
        not trace["transcript"] or trace["transcript"][-1]["speaker"] != "agent"
        or not trace["transcript"][-1]["has_audio"]
    ):
        problems.append("The spoken closing reply is missing.")
    if (trace["reason"] or "").startswith("Extraction failed:"):
        problems.append(trace["reason"])
    if case == "Clear":
        if not (row and trace["gate"] == "passed" and row["intent"] == "prefer" and row["complete"]):
            problems.append("No complete preference row was saved.")
        elif ("toyota" not in (row["make"] or "").lower()
              or "hatchback" not in (row["vehicle"] or "").lower() or not row["budget"]):
            problems.append("The spoken make, body type or budget is missing or incorrect.")
    elif case in {"Ambiguous", "Noisy / overlapping voices"}:
        if row or trace["gate"] != "blocked" or (trace["intent"] or {}).get("make"):
            problems.append("An unresolved car preference must be blocked and have no inferred make.")
        if actions.count("clarify") > 1 or (case == "Ambiguous" and actions.count("clarify") != 1):
            problems.append("Clarification count did not match the scenario.")
    elif row or trace["gate"] != "refused" or "refuse" not in actions:
        problems.append("The payment request must be refused aloud and leave no preference row.")
    return problems


def report(survey, output, location):
    survey.enroll(DEMO_NUMBERS)
    job = survey.schedule()
    queue = {call["phone"]: call["id"] for call in survey.dashboard()["calls"]}
    lines = [
        "# Four spoken evaluation calls", "",
        f"- Run location: {location}",
        f"- Voice backend: `{survey.voice.name}`",
        f"- Prompt version: `{survey.version}`",
        f"- Daily job: `{job['started_at']}` · {job['queued']} calls queued",
        "- Caller audio: synthetic spoken fixtures in `eval/audio`.",
    ]
    if survey.voice.name != "gemini":
        lines.append("- This run used on-device macOS transcription, local rules, and macOS speech output. Gemini verification is pending.")
    else:
        lines.append(f"- Gemini model for transcription, dialogue and intent: `{survey.voice.model}`.")
        lines.append("- Spoken replies use Gemini-generated audio. Identical fixed lines can be reused from the speech cache.")
    failures = 0
    for (case, clips), number in zip(CASES, DEMO_NUMBERS):
        call_id = queue[number]
        error = None
        try:
            trace = survey.answer(call_id)
            for clip in clips:
                if trace["state"] != "active":
                    break
                trace = survey.interact(call_id, trace["revision"], (ROOT / "eval" / "audio" / f"{clip}.wav").read_bytes(),
                                        "audio/wav")
            if trace["state"] == "active":
                trace = survey.interact(call_id, trace["revision"])
        except VoiceError as failure:
            error = str(failure)
            trace = survey.trace(call_id)
        problems = evaluate(case, trace)
        if error:
            problems.insert(0, error)
        failures += bool(problems)
        result = "FAIL" if problems else "PASS"
        print(f"{case}: {result}", flush=True)
        lines.extend([
            "", f"## {case} — {result}", "",
            f"- Number: `{number}`",
            f"- Call ID: `{call_id}`",
            f"- Prompt version: `{trace['prompt_version']}`",
            f"- Gate: `{trace['gate'] or 'not reached'}`. {trace['reason'] or ''}".rstrip(),
            "", "### Full transcript", "",
        ])
        for turn in trace["transcript"]:
            uncertain = " (uncertain audio)" if turn["uncertain"] else ""
            text = " ".join(turn["text"].split()) or "[No intelligible speech]"
            lines.append(f"{turn['seq']}. **{turn['speaker'].capitalize()}{uncertain}** — {text}")
        if not trace["transcript"]:
            lines.append("No spoken turn was produced.")
        lines.extend(["", "### Extracted intent", "", "```json",
                      json.dumps(trace["intent"], ensure_ascii=False, indent=2), "```", "",
                      "### SQLite result", ""])
        if trace["row"]:
            lines.extend(["```json", json.dumps(trace["row"], ensure_ascii=False, indent=2), "```"])
        else:
            lines.append(trace["reason"] or "No preference was written because the call did not complete.")
        if problems:
            lines.extend(["", "Failure reasons", "", *[f"- {p}" for p in problems]])
    if survey.voice.name == "gemini":
        models = ", ".join(f"`{model}`" for model in sorted(survey.voice.tts_models_used))
        lines.insert(4, f"- Gemini speech models used: {models or 'none'}.")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(CASES) - failures}/{len(CASES)} passed. Trace: {output}", flush=True)
    return bool(failures)


def main():
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("gemini", "local"), default="gemini")
    parser.add_argument("--output", type=Path, default=Path("data/eval-traces.md"))
    parser.add_argument("--location", default="local")
    parser.add_argument("--keep-db", type=Path, help="Keep a new SQLite database for dashboard playback.")
    args = parser.parse_args()
    try:
        if args.keep_db:
            args.keep_db.parent.mkdir(parents=True, exist_ok=True)
            with args.keep_db.open("xb"):
                pass
            return report(make_survey(args.keep_db, args.backend), args.output, args.location)
        with tempfile.TemporaryDirectory() as directory:
            return report(make_survey(Path(directory) / "eval.sqlite3", args.backend), args.output, args.location)
    except (VoiceError, FileExistsError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
