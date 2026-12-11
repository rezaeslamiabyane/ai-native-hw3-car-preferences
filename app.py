"""Local and hosted HTTP entry point for the browser voice simulator."""
import argparse
import base64
from datetime import time
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import re
import threading
from urllib.parse import urlsplit
import wave

from survey import CallError, DEMO_NUMBERS, ROOT, Survey
from voice import Gemini, VoiceError


ROUTE = re.compile(r"/api/calls/([a-f0-9]{32})(?:/(answer|turn|hangup|audio/[0-9]{1,3}))?")
MIME_TYPES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}


def load_env():
    file = ROOT / ".env"
    if file.exists():
        for line in file.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


def make_survey(path, backend):
    if backend == "local":
        from offline import LocalAudio
        provider = LocalAudio()
    else:
        provider = Gemini()
    return Survey(path, provider, os.getenv("PROMPT_VERSION", "1.0.0"), os.getenv("TZ_NAME", "Asia/Tehran"))


def handler(survey, password):
    credential = "Basic " + base64.b64encode(f"reviewer:{password}".encode()).decode()

    class Handler(BaseHTTPRequestHandler):
        def send(self, code, payload, mime):
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; media-src 'self' blob:; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(payload)

        def reply(self, payload, code=200):
            self.send(code, json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def authorized(self):
            if not password or hmac.compare_digest(self.headers.get("Authorization", "").encode(), credential.encode()):
                return True
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="Survey dashboard"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return False

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/healthz":
                return self.reply({"status": "ok"})
            if not self.authorized():
                return
            try:
                if path in MIME_TYPES:
                    file, mime = MIME_TYPES[path]
                    return self.send(200, (ROOT / "static" / file).read_bytes(), mime)
                if path == "/api/dashboard":
                    return self.reply(survey.dashboard())
                match = ROUTE.fullmatch(path)
                if not match:
                    return self.reply({"error": "Not found."}, 404)
                call_id, action = match.groups()
                if action is None:
                    return self.reply(survey.trace(call_id))
                if action.startswith("audio/"):
                    return self.send(200, survey.get_audio(call_id, int(action.split("/")[1])), "audio/wav")
                return self.reply({"error": "Not found."}, 404)
            except CallError as error:
                return self.reply({"error": str(error)}, 404)

        def audio_body(self):
            from io import BytesIO

            size = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "audio/wav" or not 44 < size <= 4_000_000:
                raise ValueError("Send one WAV recording up to 30 seconds.")
            audio = self.rfile.read(size)
            try:
                with wave.open(BytesIO(audio)) as file:
                    if not 0 < file.getnframes() / file.getframerate() <= 30.1:
                        raise ValueError("Record up to 30 seconds.")
                    if len(file.readframes(file.getnframes())) != file.getnframes() * file.getnchannels() * file.getsampwidth():
                        raise ValueError("The WAV recording was truncated.")
            except (wave.Error, EOFError) as error:
                raise ValueError("The recording is not a valid WAV file.") from error
            return audio

        def do_POST(self):
            if not self.authorized():
                return
            if survey.read_only:
                return self.reply({"error": "The dashboard is in replay mode."}, 405)
            if self.headers.get("X-Survey-Request") != "1":
                return self.reply({"error": "Missing request header."}, 403)
            match = ROUTE.fullmatch(urlsplit(self.path).path)
            if not match or match[2] not in {"answer", "turn", "hangup"}:
                return self.reply({"error": "Not found."}, 404)
            call_id, action = match.groups()
            try:
                if action == "answer":
                    return self.reply(survey.answer(call_id))
                revision = int(self.headers.get("X-Call-Revision", "-1"))
                if revision < 0:
                    raise ValueError("Missing or invalid call revision.")
                if action == "turn":
                    return self.reply(survey.interact(call_id, revision, self.audio_body(), "audio/wav"))
                return self.reply(survey.interact(call_id, revision))
            except (CallError, ValueError) as error:
                return self.reply({"error": str(error)}, 400)
            except VoiceError as error:
                return self.reply({"error": str(error)}, 502)

    return Handler


def run_scheduler(survey, start_time, stop):
    while not stop.is_set():
        try:
            now = survey.now()
            if now.time() >= start_time:
                with survey.db() as db:
                    ran = db.execute("SELECT 1 FROM jobs WHERE day=?", (now.date().isoformat(),)).fetchone()
                if not ran:
                    logging.info("Daily job: %s", survey.schedule())
        except Exception:
            logging.exception("Daily job failed. Retrying.")
        stop.wait(15)


def main():
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=os.getenv("DATABASE_PATH", "data/survey.sqlite3"))
    parser.add_argument("--backend", choices=("gemini", "local"), default="gemini")
    commands = parser.add_subparsers(dest="command", required=True)
    enroll = commands.add_parser("enroll")
    enroll.add_argument("numbers", nargs="*")
    enroll.add_argument("--demo", action="store_true")
    commands.add_parser("daily")
    serve = commands.add_parser("serve")
    serve.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(os.getenv("PORT", "8080")))
    serve.add_argument("--replay", action="store_true", help="Review saved calls without a Gemini key or changes to the database.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    try:
        if args.command == "enroll":
            # Enrollment is a database operation and works before voice credentials exist.
            store = Survey(args.db, None)
            store.enroll(DEMO_NUMBERS if args.demo else args.numbers)
            return
        replay = args.command == "serve" and args.replay
        store = Survey(args.db, None, read_only=True) if replay else make_survey(args.db, args.backend)
        if args.command == "daily":
            print(json.dumps(store.schedule()))
            return
        password = os.getenv("DASHBOARD_PASSWORD") or ""
        if args.host not in ("127.0.0.1", "::1", "localhost") and not password:
            parser.error("Set DASHBOARD_PASSWORD for a non-local listener.")
        if not replay:
            if os.getenv("DEMO_SEED") == "1":
                store.enroll(DEMO_NUMBERS)
            start_time = time.fromisoformat(os.getenv("CALL_TIME", "09:00"))
            if start_time.tzinfo is not None:
                parser.error("Set CALL_TIME as a local time, for example 09:00.")
        stop = threading.Event()
        with ThreadingHTTPServer((args.host, args.port), handler(store, password)) as server:
            logging.info("Listening at %s:%s.", args.host, args.port)
            if not replay:
                logging.info("Daily job at %s (%s).", start_time, store.zone)
                threading.Thread(target=run_scheduler, args=(store, start_time, stop), daemon=True).start()
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                stop.set()
    except (CallError, VoiceError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
