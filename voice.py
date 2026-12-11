"""Speech and Gemini REST adapter."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
import urllib.error
import urllib.request
import wave


class VoiceError(RuntimeError):
    def __init__(self, message, status_code=None, retryable=False):
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


def object_schema(**properties):
    return {"type": "object", "properties": properties, "required": list(properties)}


STRING = {"type": "string"}
BOOLEAN = {"type": "boolean"}
TRANSCRIPT = object_schema(text=STRING, uncertain=BOOLEAN)
ACTIONS = ("opt_out", "refuse", "none", "end", "confirmed", "ready", "clarify")
ASSESSMENT = object_schema(
    action={"type": "string", "enum": list(ACTIONS)},
    language={"type": "string", "enum": ["en", "fa"]},
)
INTENTS = ("prefer", "none", "opt-out", "unclear")
EXTRACTION = object_schema(
    intent={"type": "string", "enum": list(INTENTS)},
    make=STRING, vehicle=STRING, budget=STRING, complete=BOOLEAN,
)


def conversation_data(turns):
    return json.dumps(
        [{k: turn[k] for k in ("speaker", "text", "action", "uncertain")} for turn in turns],
        ensure_ascii=False,
    )


class Gemini:
    name = "gemini"

    def __init__(self):
        self.key = os.getenv("GEMINI_API_KEY")
        if not self.key:
            raise VoiceError("Set GEMINI_API_KEY in .env or in the environment.")
        self.model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.tts_model = os.getenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-lite-tts")
        self.tts_fallback = os.getenv("GEMINI_TTS_FALLBACK", "gemini-3.8-flash-tts")
        self.audio_cache = Path(os.getenv("GEMINI_AUDIO_CACHE", str(Path(__file__).parent / "data" / "speech")))
        self.tts_models_used = set()

    def generate(self, model, parts, config, instruction=None):
        for delay in (0.8, 2, None):
            try:
                return self.request(model, parts, config, instruction)
            except VoiceError as error:
                if not error.retryable or delay is None:
                    raise
                time.sleep(delay)

    def request(self, model, parts, config, instruction):
        body = {"contents": [{"parts": parts}], "generationConfig": config}
        if instruction:
            body["systemInstruction"] = {"parts": [{"text": instruction}]}
        request = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "x-goog-api-key": self.key},
        )
        try:
            with urllib.request.urlopen(request, timeout=50) as response:
                result = json.load(response)
            return result["candidates"][0]["content"]["parts"]
        except urllib.error.HTTPError as error:
            try:
                status = json.loads(error.read()).get("error", {}).get("status", "")
            except ValueError:
                status = ""
            raise VoiceError(f"Gemini {model} HTTP {error.code} {status}".strip(),
                             status_code=error.code,
                             retryable=error.code in {502, 503, 504}) from error
        except OSError as error:
            raise VoiceError(f"Gemini {model}: {type(error).__name__}", retryable=True) from error
        except (KeyError, IndexError, ValueError) as error:
            raise VoiceError(f"Gemini {model}: {type(error).__name__}") from error

    def structured(self, instruction, parts, schema):
        reply = self.generate(
            self.model, parts,
            {"responseMimeType": "application/json", "responseJsonSchema": schema},
            instruction,
        )
        try:
            decoded = json.loads("".join(p.get("text", "") for p in reply if not p.get("thought")))
            for field, rule in schema["properties"].items():
                expected_type = str if rule["type"] == "string" else bool
                value = decoded[field]
                if type(value) is not expected_type or ("enum" in rule and value not in rule["enum"]):
                    raise ValueError(field)
            return decoded
        except (ValueError, KeyError, TypeError) as error:
            raise VoiceError("Gemini returned an invalid structured response.") from error

    def transcribe(self, audio, mime, prompt):
        return self.structured(
            prompt["transcribe"],
            [{"text": "Transcribe this single survey caller turn."},
             {"inlineData": {"mimeType": mime, "data": base64.b64encode(audio).decode()}}],
            TRANSCRIPT,
        )

    def assess(self, turns, prompt):
        return self.structured(prompt["assess"], [{"text": conversation_data(turns)}], ASSESSMENT)

    def extract(self, turns, prompt):
        return self.structured(prompt["extract"], [{"text": conversation_data(turns)}], EXTRACTION)

    def speak(self, text):
        models = [self.tts_model]
        if self.tts_fallback and self.tts_fallback != self.tts_model:
            models.append(self.tts_fallback)
        for model in models:
            path = self.speech_path(model, text)
            try:
                audio = path.read_bytes()
            except FileNotFoundError:
                continue
            self.tts_models_used.add(model)
            return audio
        for model in models:
            try:
                audio = self.render_speech(model, text)
            except VoiceError as error:
                if model == models[-1] or (not error.retryable and error.status_code not in {404, 429}):
                    raise
                continue
            path = self.speech_path(model, text)
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
                staged = Path(file.name)
                try:
                    file.write(audio)
                    file.close()
                    staged.replace(path)
                finally:
                    staged.unlink(missing_ok=True)
            self.tts_models_used.add(model)
            return audio

    def speech_path(self, model, text):
        identity = f"speech-text-v2\0{model}\0Kore\0{text}".encode()
        return self.audio_cache / f"{hashlib.sha256(identity).hexdigest()}.wav"

    def render_speech(self, model, text):
        # The speech model can read the entire contents field aloud.
        parts = self.generate(
            model, [{"text": text}],
            {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Kore"}}},
            },
        )
        try:
            data = next(p["inlineData"] for p in parts if "inlineData" in p)
            audio = base64.b64decode(data["data"], validate=True)
            mime = data.get("mimeType", "").lower()
            if mime.startswith("audio/wav"):
                return audio
            if not mime.startswith("audio/l16") and not mime.startswith("audio/pcm"):
                raise ValueError(mime)
            attrs = dict(item.strip().split("=", 1) for item in mime.split(";")[1:] if "=" in item)
            stream = io.BytesIO()
            with wave.open(stream, "wb") as file:
                file.setparams((1, 2, int(attrs.get("rate", "24000")), 0, "NONE", "not compressed"))
                file.writeframes(audio)
            return stream.getvalue()
        except (StopIteration, KeyError, ValueError, wave.Error) as error:
            raise VoiceError("Gemini TTS did not return valid audio.") from error
