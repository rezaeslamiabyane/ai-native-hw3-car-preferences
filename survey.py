"""Daily selection, call state machine, and evidence-checked SQLite writes."""
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
import json
from pathlib import Path
import re
import sqlite3
import threading
import unicodedata
from uuid import uuid4
from zoneinfo import ZoneInfo

from voice import VoiceError


ROOT = Path(__file__).parent
VERSION_PATTERN = re.compile(r"\d+\.\d+\.\d+")
NUMBER_PATTERN = re.compile(r"\+[1-9]\d{6,14}", re.ASCII)
DEMO_NUMBERS = [f"+1202555010{i}" for i in range(1, 5)]
FILTERS = [
    ("opt_out", r"\b(?:do not|don't|never)\s+call\s+(?:me|this number)\s+again\b|\bstop calling (?:me|this number)\b|\bopt me out\b|دیگه زنگ نزن|دیگر تماس نگیرید|دوباره تماس نگیرید"),
    ("refuse", r"\bpay\s+(?:with my card|for me|this bill)\b|\bcall my (?:neighbou?r|friend)\b|\b(?:send me an email|email me|speak for sharif|buy it for me)\b|با کارت من پرداخت|به همسایه.{0,15}زنگ بزن|برای من ایمیل بفرست"),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS numbers (
    id INTEGER PRIMARY KEY,
    phone TEXT UNIQUE NOT NULL,
    flag TEXT NOT NULL DEFAULT 'eligible' CHECK(flag IN ('eligible','answered','opt-out')),
    answered_day TEXT
);
CREATE TABLE IF NOT EXISTS jobs (
    day TEXT PRIMARY KEY, started_at TEXT NOT NULL, queued INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS calls (
    id TEXT PRIMARY KEY,
    number_id INTEGER NOT NULL REFERENCES numbers(id),
    day TEXT NOT NULL,
    scheduled_at TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    backend TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'ringing' CHECK(state IN ('ringing','active','done')),
    answered_at TEXT,
    ended_at TEXT,
    intent_json TEXT,
    gate TEXT,
    reason TEXT,
    UNIQUE (number_id, day)
);
CREATE TABLE IF NOT EXISTS turns (
    call_id TEXT NOT NULL REFERENCES calls(id),
    seq INTEGER NOT NULL,
    speaker TEXT NOT NULL CHECK(speaker IN ('agent','caller')),
    text TEXT NOT NULL,
    action TEXT,
    uncertain INTEGER NOT NULL DEFAULT 0,
    audio BLOB,
    PRIMARY KEY (call_id, seq)
);
CREATE TABLE IF NOT EXISTS preferences (
    call_id TEXT PRIMARY KEY REFERENCES calls(id),
    phone TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    intent TEXT NOT NULL CHECK(intent IN ('prefer', 'none')),
    make TEXT,
    vehicle TEXT,
    budget TEXT,
    complete INTEGER NOT NULL CHECK(complete = 1)
);
"""


class CallError(RuntimeError):
    pass


@dataclass(frozen=True)
class Intent:
    phone: str
    intent: str
    make: str | None = None
    vehicle: str | None = None
    budget: str | None = None
    complete: bool = False


def load_prompt(version):
    if not VERSION_PATTERN.fullmatch(version):
        raise CallError("Invalid prompt version.")
    with (ROOT / "prompts" / f"v{version}.json").open(encoding="utf-8") as file:
        prompt = json.load(file)
    if version != prompt["version"]:
        raise CallError("Prompt filename and version differ.")
    return prompt


def normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().replace("’", "'").split())


class Survey:
    def __init__(self, path, voice, version="1.0.0", timezone="Asia/Tehran", clock=None, read_only=False):
        self.path = Path(path)
        self.read_only = read_only
        self.voice, self.version = voice, version
        self.zone = UTC if self.read_only else ZoneInfo(timezone)
        self.clock = clock or (lambda: datetime.now(self.zone))
        self.locks = [threading.Lock() for _ in range(32)]
        if self.read_only:
            if not self.path.is_file():
                raise CallError(f"Replay database does not exist: {path}")
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        load_prompt(version)
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def db(self):
        path = self.path.resolve().as_uri() + "?mode=ro" if self.read_only else self.path
        db = sqlite3.connect(path, uri=self.read_only, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def now(self):
        return self.clock().astimezone(self.zone)

    def enroll(self, phones):
        if any(not NUMBER_PATTERN.fullmatch(phone) for phone in phones):
            raise CallError("Use E.164 numbers, for example +12025550101.")
        with self.db() as db:
            db.executemany("INSERT OR IGNORE INTO numbers(phone) VALUES(?)", ((p,) for p in phones))

    def schedule(self):
        now = self.now()
        day, stamp = now.date().isoformat(), now.isoformat(timespec="seconds")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM jobs WHERE day=?", (day,)).fetchone()
            if existing:
                return dict(existing)
            db.execute("UPDATE numbers SET flag='eligible' WHERE flag='answered' AND answered_day < ?", (day,))
            numbers = db.execute("SELECT id FROM numbers WHERE flag='eligible' ORDER BY id").fetchall()
            db.executemany(
                "INSERT INTO calls(id,number_id,day,scheduled_at,prompt_version,backend) VALUES(?,?,?,?,?,?)",
                ((uuid4().hex, row["id"], day, stamp, self.version, self.voice.name) for row in numbers),
            )
            db.execute("INSERT INTO jobs VALUES(?,?,?)", (day, stamp, len(numbers)))
            return {"day": day, "started_at": stamp, "queued": len(numbers)}

    def find_call(self, db, call_id):
        row = db.execute(
            "SELECT calls.*, numbers.phone, numbers.flag FROM calls "
            "JOIN numbers ON number_id=numbers.id WHERE calls.id=?",
            (call_id,),
        ).fetchone()
        if row is None:
            raise CallError("Number is missing or not on the daily call list.")
        return dict(row)

    def turns(self, db, call_id):
        return [
            dict(row) for row in db.execute(
                "SELECT seq,speaker,text,action,uncertain,audio IS NOT NULL AS has_audio "
                "FROM turns WHERE call_id=? ORDER BY seq", (call_id,),
            )
        ]

    def trace(self, call_id):
        with self.db() as db:
            call = self.find_call(db, call_id)
            call["transcript"] = self.turns(db, call_id)
            call["revision"] = len(call["transcript"])
            call["intent"] = json.loads(call.pop("intent_json") or "null")
            row = db.execute("SELECT * FROM preferences WHERE call_id=?", (call_id,)).fetchone()
            call["row"] = dict(row) if row else None
            if call["row"]:
                call["row"]["complete"] = bool(call["row"]["complete"])
            return call

    def dashboard(self):
        with self.db() as db:
            return {
                "provider": "replay" if self.read_only else self.voice.name,
                "version": self.version,
                "day": self.now().date().isoformat(),
                "jobs": [dict(row) for row in db.execute("SELECT * FROM jobs ORDER BY day DESC LIMIT 10")],
                "numbers": [dict(row) for row in db.execute("SELECT * FROM numbers ORDER BY id")],
                "calls": [dict(row) for row in db.execute(
                    "SELECT calls.id, phone, calls.day, state, backend FROM calls JOIN numbers "
                    "ON number_id=numbers.id ORDER BY scheduled_at DESC, phone LIMIT 100"
                )],
            }

    def get_audio(self, call_id, seq):
        with self.db() as db:
            row = db.execute("SELECT audio FROM turns WHERE call_id=? AND seq=?", (call_id, seq)).fetchone()
            if row is None or row["audio"] is None:
                raise CallError("Audio is unavailable.")
            return row["audio"]

    def ensure_today(self, call):
        if call["day"] != self.now().date().isoformat() or call["backend"] != self.voice.name:
            raise CallError("This call belongs to a different day or voice backend.")
        if call["flag"] == "opt-out":
            raise CallError("This number opted out.")

    def agent_turn(self, prompt, action, language):
        line = prompt["lines"][action][language]
        return line, self.voice.speak(line)

    def answer(self, call_id):
        with self.locks[hash(call_id) % len(self.locks)]:
            with self.db() as db:
                call = self.find_call(db, call_id)
            if call["state"] != "ringing":
                return self.trace(call_id)
            self.ensure_today(call)
            if call["flag"] != "eligible":
                raise CallError("The number is not eligible.")
            text, audio = self.agent_turn(load_prompt(call["prompt_version"]), "open", "en")
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                latest = self.find_call(db, call_id)
                if latest["state"] != "ringing":
                    return self.trace(call_id)
                self.ensure_today(latest)
                if latest["flag"] != "eligible":
                    raise CallError("The number is not eligible.")
                db.execute("UPDATE calls SET state='active', answered_at=? WHERE id=?",
                           (self.now().isoformat(timespec="seconds"), call_id))
                db.execute("UPDATE numbers SET flag='answered',answered_day=? WHERE id=?",
                           (call["day"], call["number_id"]))
                db.execute("INSERT INTO turns VALUES (?,1,'agent',?,'open',0,?)", (call_id, text, audio))
            return self.trace(call_id)

    def outcome(self, call, turns, prompt, action):
        phone = call["phone"]
        if action == "opt_out":
            return Intent(phone, "opt-out", complete=True), "opt-out only", "Number suppressed for future jobs."
        if action == "refuse":
            return Intent(phone, "unclear"), "refused", "Out-of-scope request."
        try:
            extracted = self.voice.extract(turns, prompt)
        except VoiceError as error:
            return Intent(phone, "unclear"), "blocked", f"Extraction failed: {error}"
        if extracted["intent"] == "opt-out" and extracted["complete"]:
            return Intent(phone, "opt-out", complete=True), "opt-out only", "Number suppressed for future jobs."
        if action == "none" and extracted["intent"] == "none" and extracted["complete"]:
            return Intent(phone, "none", complete=True), "passed", "Explicit absence of a preference."
        caller = [
            normalized(turn["text"]) for turn in turns if turn["speaker"] == "caller"
            and not turn["uncertain"]
        ]
        fields = {}
        for field in ("make", "vehicle", "budget"):
            value = extracted[field].strip()
            literal = r"(?<!\w)" + re.escape(normalized(value)) + r"(?!\w)"
            fields[field] = value if value and any(re.search(literal, text) for text in caller) else None
        if (
            action in {"confirmed", "ready", "end"} and extracted["intent"] == "prefer"
            and extracted["complete"] and (fields["make"] or fields["vehicle"])
        ):
            return Intent(phone, "prefer", **fields, complete=True), "passed", "Grounded in caller turns."
        return Intent(phone, "unclear"), "blocked", "No complete, unambiguous car preference."

    def interact(self, call_id, revision, audio=None, mime=None):
        with self.locks[hash(call_id) % len(self.locks)]:
            with self.db() as db:
                call = self.find_call(db, call_id)
                turns = self.turns(db, call_id)
            if revision != len(turns) or call["state"] == "done":
                return self.trace(call_id)
            if call["state"] != "active":
                raise CallError("Answer the scheduled call first.")
            self.ensure_today(call)
            prompt = load_prompt(call["prompt_version"])
            caller = None
            if audio is not None:
                spoken = self.voice.transcribe(audio, mime, prompt)
                caller = {"speaker": "caller", "text": spoken["text"].strip(),
                          "action": None, "uncertain": spoken["uncertain"]}
                turns.append(caller)
                text = normalized(caller["text"])
                forced = next((name for name, pattern in FILTERS if re.search(pattern, text)), None)
                if forced:
                    action = forced
                    language = "fa" if re.search(r"[\u0600-\u06ff]", text) else "en"
                else:
                    decision = self.voice.assess(turns, prompt)
                    action, language = decision["action"], decision["language"]
                    if caller["uncertain"] and action in {"ready", "confirmed"}:
                        action = "clarify"
                    if action == "confirmed" and turns[-2]["action"] != "confirm":
                        action = "clarify"
            else:
                action = "end"
                language = "fa" if any(re.search(r"[\u0600-\u06ff]", t["text"])
                                       for t in turns if t["speaker"] == "caller") else "en"

            asked = any(t["action"] == "clarify" for t in turns)
            confirming = any(t["action"] == "confirm" for t in turns)
            intent = gate = reason = None
            if action == "clarify" and not asked:
                reply = "clarify"
            elif action == "ready" and not asked and not confirming:
                reply = "confirm"
            else:
                intent, gate, reason = self.outcome(call, turns, prompt, action)
                reply = {"opt-out": "opt_out", "prefer": "saved", "none": "none"}.get(
                    intent.intent, "refuse" if gate == "refused" else "unclear"
                )
            try:
                line, reply_audio = self.agent_turn(prompt, reply, language)
            except VoiceError as error:
                if intent is None:
                    raise
                line, reply_audio = None, None
                reason += f" Closing audio failed: {error}."

            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                latest = self.find_call(db, call_id)
                if latest["state"] != "active" or len(self.turns(db, call_id)) != revision:
                    return self.trace(call_id)
                self.ensure_today(latest)
                seq = revision + 1
                if caller is not None:
                    db.execute("INSERT INTO turns VALUES (?,?,'caller',?,NULL,?,NULL)",
                               (call_id, seq, caller["text"], caller["uncertain"]))
                    seq += 1
                if line is not None:
                    db.execute("INSERT INTO turns VALUES (?,?,'agent',?,?,0,?)",
                               (call_id, seq, line, reply, reply_audio))
                if intent is not None:
                    db.execute(
                        "UPDATE calls SET state='done', ended_at=?, intent_json=?, gate=?, reason=? WHERE id=?",
                        (self.now().isoformat(timespec="seconds"), json.dumps(asdict(intent), ensure_ascii=False),
                         gate, reason, call_id),
                    )
                    if gate == "opt-out only":
                        db.execute("UPDATE numbers SET flag='opt-out' WHERE id=?", (call["number_id"],))
                    if gate == "passed" and intent.complete:
                        db.execute(
                            "INSERT INTO preferences VALUES (?,?,?,?,?,?,?,?)",
                            (call_id, intent.phone, call["prompt_version"], intent.intent,
                             intent.make, intent.vehicle, intent.budget, intent.complete),
                        )
            return self.trace(call_id)
