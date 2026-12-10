"""Optional local audio smoke test. The rule-based dialog is limited to the four eval scenarios."""
import json
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from voice import VoiceError


class LocalAudio:
    name = "local-macos-speech-rules"

    def __init__(self):
        self.build = TemporaryDirectory(prefix="survey-speech-")
        self.recognizer = Path(self.build.name) / "transcribe"
        try:
            subprocess.run(
                ["clang", "-fobjc-arc", "-framework", "Foundation", "-framework", "Speech",
                 "-o", str(self.recognizer), str(Path(__file__).with_name("local_transcribe.m"))],
                check=True, capture_output=True, timeout=30,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise VoiceError("Local transcription requires macOS and the Xcode Command Line Tools.") from error

    def transcribe(self, audio, mime, prompt):
        with TemporaryDirectory() as directory:
            input_file = Path(directory) / "turn.wav"
            input_file.write_bytes(audio)
            try:
                result = subprocess.run(
                    [str(self.recognizer), str(input_file)], check=True, capture_output=True, text=True, timeout=25,
                )
                return json.loads(result.stdout)
            except subprocess.CalledProcessError as error:
                raise VoiceError(f"Local transcription failed: {error.stderr.strip()}") from error
            except (OSError, subprocess.TimeoutExpired, ValueError) as error:
                raise VoiceError(f"Local transcription failed: {type(error).__name__}.") from error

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
