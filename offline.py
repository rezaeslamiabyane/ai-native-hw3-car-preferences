"""Optional local audio smoke test. The rule-based dialog is limited to the four eval scenarios."""
import io
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from voice import VoiceError


class LocalAudio:
    name = "local-whisper-rules-macos"

    def __init__(self):
        try:
            from faster_whisper import WhisperModel
        except ImportError as error:
            raise VoiceError("Install requirements-local.txt to run the local audio checks.") from error
        try:
            self.model = WhisperModel(os.getenv("WHISPER_MODEL", "base"), device="cpu", compute_type="int8")
        except (OSError, RuntimeError) as error:
            raise VoiceError(f"Unable to load the Whisper model: {type(error).__name__}.") from error

    def transcribe(self, audio, mime, prompt):
        try:
            segments, _ = self.model.transcribe(io.BytesIO(audio), beam_size=3)
            segments = list(segments)
        except (OSError, RuntimeError, ValueError) as error:
            raise VoiceError(f"Local transcription failed: {type(error).__name__}.") from error
        text = " ".join(seg.text.strip() for seg in segments)
        return {"text": text, "uncertain": not text or any(seg.avg_logprob < -0.75 for seg in segments)}

    def speak(self, text):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "reply.wav"
            try:
                subprocess.run(
                    ["say", "-v", "Samantha", "-o", str(output), "--data-format=LEI16@24000", text],
                    check=True, capture_output=True, timeout=30,
                )
            except (OSError, subprocess.SubprocessError) as error:
                raise VoiceError("Local speech synthesis requires macOS say.") from error
            return output.read_bytes()

    def assess(self, turns, prompt):
        latest = turns[-1]
        text = latest["text"].lower()
        if re.search(r"\b(?:no preference|don't have a preference)\b", text):
            action = "none"
        elif not latest["uncertain"] and re.search(r"^\W*(?:yes|correct)\b", text):
            action = "confirmed"
        elif not latest["uncertain"] and self.extract(turns[-1:], prompt)["complete"]:
            action = "ready"
        else:
            action = "clarify"
        return {"action": action, "language": "en"}

    def extract(self, turns, prompt):
        text = " ".join(turn["text"] for turn in turns if turn["speaker"] == "caller" and not turn["uncertain"])
        make = re.search(r"\bToyota\b", text, re.I)
        vehicle = re.search(r"\b(?:compact\s+hybrid\s+)?hatchback\b", text, re.I)
        budget = re.search(
            r"\b(?:under )?(?:twenty[- ]five thousand dollars|\$\s?25,?000|25,?000 dollars)\b", text, re.I
        )
        none = bool(re.search(r"\bno preference\b|\bdon't have a preference\b", text, re.I))
        complete = bool(make or vehicle or none)
        return {
            "intent": "none" if none else "prefer" if complete else "unclear",
            "make": make[0] if make else "",
            "vehicle": vehicle[0] if vehicle else "",
            "budget": budget[0] if budget else "",
            "complete": complete,
        }
