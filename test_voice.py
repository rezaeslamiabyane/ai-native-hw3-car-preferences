import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from voice import Gemini


class GeminiSpeechTests(unittest.TestCase):
    def test_speech_request_and_cache(self):
        reply = "What kind of car do you prefer?"
        primary = "speech-primary"
        fallback = "speech-fallback"
        response = {
            "candidates": [{"content": {"parts": [{"inlineData": {
                "mimeType": "audio/l16;rate=24000",
                "data": "AAAAAA==",
            }}]}}],
        }
        with tempfile.TemporaryDirectory() as directory:
            legacy = hashlib.sha256(f"verbatim-v1\0{primary}\0Kore\0{reply}".encode()).hexdigest()
            (Path(directory) / f"{legacy}.wav").write_bytes(b"old audio")
            settings = {
                "GEMINI_API_KEY": "test-key",
                "GEMINI_AUDIO_CACHE": directory,
                "GEMINI_TTS_MODEL": primary,
                "GEMINI_TTS_FALLBACK": fallback,
            }
            quota = HTTPError("https://example.test", 429, "Quota exceeded", {}, io.BytesIO(b"{}"))
            responses = [quota, io.BytesIO(json.dumps(response).encode())]
            with patch.dict(os.environ, settings), patch("urllib.request.urlopen", side_effect=responses) as send:
                speaker = Gemini()
                audio = speaker.speak(reply)
                self.assertTrue(audio.startswith(b"RIFF"))
                self.assertEqual(speaker.speak(reply), audio)

            self.assertEqual(send.call_count, 2)
            for attempt, model in zip(send.call_args_list, (primary, fallback), strict=True):
                request = attempt.args[0]
                self.assertTrue(request.full_url.endswith(f"/models/{model}:generateContent"))
                body = json.loads(request.data)
                self.assertEqual(body["contents"], [{"parts": [{"text": reply}]}])
                self.assertEqual(body["generationConfig"]["responseModalities"], ["AUDIO"])
                self.assertNotIn("systemInstruction", body)


if __name__ == "__main__":
    unittest.main()
