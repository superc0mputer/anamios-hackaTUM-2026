"""One patient turn: gate, act, appraise next to the reply, log.

Used by the voice server and the eval harness (``eval/``). Per request:

1. ``prepare``: rebuild the state from the history and the cached appraisals of
   the confirmed turns (``StateManager.plan``) and build the actor prompt. Pure
   Python, no LLM call.
2. ``start_appraisal``: one director call (face + appraisal) for the current
   student turn in a worker thread, cached by turn key so speculative and
   duplicate requests share it. It never blocks the reply; its trust and unlocks
   count from the next turn.
3. ``stream``: the actor's reply, cut at a sentence boundary once it passes
   ``REPLY_MAX_WORDS`` words.
4. ``finish``: one JSON line per patient turn in ``engine/logs/<session>.jsonl``,
   written in a worker thread once the appraisal is in.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from covers import SecretCover, known_words, leaked_words
from models import PatientConfig
from prompt_builder import build_static_prompt, build_system_prompt, build_turn_context
from state_manager import ConversationState, StateManager, StudentTurn, TurnPlan, normalise, student_turns

log = logging.getLogger("turns")

LOG_DIR = Path(__file__).resolve().parent / "logs"
REPLY_MAX_WORDS = 35  # cut at the first sentence end after this many words
REPLY_HARD_WORDS = 60  # cut here even mid-sentence
_CACHE_SIZE = 2000
BACKFILL_TURNS = 12  # confirmed turns without an appraisal get one in the background, newest first
APPRAISAL_RETRIES = 1
_REHYDRATE_FILES = 50  # newest turn-log files read at load
_REHYDRATE_AGE_S = 12 * 3600
_SESSION_NEW_S = 10  # a first request this soon after another first request is a duplicate of it
_SESSION_IDLE_S = 15 * 60


def state_note_mode() -> str:
    """ENGINE_STATE_NOTE: "system" (default, end of the system prompt) or "tail" (system message after the turns)."""
    return "tail" if (os.getenv("ENGINE_STATE_NOTE") or "").strip().lower() == "tail" else "system"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name) or default)
    except ValueError:
        return default


def cap_reply(pieces: Iterable[str], max_words: int | None = None, hard_words: int | None = None) -> Iterator[str]:
    """Stream ``pieces`` but stop at the first sentence end after ``max_words`` words.

    An ellipsis ("...") is not a sentence end. Stops mid-sentence at ``hard_words``. A reply
    that ends without a sentence end (our hard cut, or the model hitting its token limit,
    ``finish_reason == "length"``) gets a closing "…", so the next request's history does not
    look like the student interrupted the patient.
    """
    max_words = max_words or _env_int("REPLY_MAX_WORDS", REPLY_MAX_WORDS)
    hard_words = hard_words or max(max_words, _env_int("REPLY_HARD_WORDS", REPLY_HARD_WORDS))
    words = 0
    in_word = False
    pending_end = False  # a sentence just ended past max_words: cut at the next whitespace
    prev = ""
    last = ""  # last non-space character sent
    for piece in pieces:
        out: list[str] = []
        for ch in piece:
            if pending_end:
                if ch.isspace():
                    if out:
                        yield "".join(out)
                    return
                if ch not in "\"')\u201d\u2019":  # closing quotes stay with the sentence; anything else continues it
                    pending_end = False
            if ch.isspace():
                in_word = False
            elif not in_word:
                in_word = True
                words += 1
                if words > hard_words:
                    text = "".join(out).rstrip()
                    yield (text + "…") if (text or last) and not (text or last).endswith(_ENDS) else text
                    return
            out.append(ch)
            if not ch.isspace():
                last = ch
            if ch in ".!?\u2026" and words >= max_words and not (ch == "." and prev == "."):
                pending_end = True
            prev = ch
        if out:
            yield "".join(out)
    if last and not last.endswith(_ENDS):
        yield "…"


_ENDS = (".", "!", "?", "…", '"', "'", "\u201d", "\u2019", ")")


class AppraisalCache:
    """Director results by turn key: one call per key (bounded LRU).

    A call that raised or returned no appraisal is dropped once, so the next request's
    backfill tries it again; after a second failure it stays failed.
    """

    def __init__(self, workers: int = 4) -> None:
        self._futures: OrderedDict[str, Future] = OrderedDict()
        self._failures: dict[str, int] = {}
        self._lock = threading.RLock()
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="appraise")

    def submit(self, key: str, fn: Callable[[], dict[str, Any]], *, retry: bool = True) -> Future:
        with self._lock:
            future = self._futures.get(key)
            if future is None:
                future = self._pool.submit(fn)
                self._futures[key] = future
                while len(self._futures) > _CACHE_SIZE:
                    self._futures.popitem(last=False)
                if retry:
                    future.add_done_callback(lambda f, k=key: self._drop_if_failed(k, f))
            return future

    def _drop_if_failed(self, key: str, future: Future) -> None:
        failed = future.exception() is not None or not (future.result() or {}).get("appraisal")
        if not failed:
            return
        with self._lock:
            self._failures[key] = self._failures.get(key, 0) + 1
            if self._failures[key] <= APPRAISAL_RETRIES and self._futures.get(key) is future:
                del self._futures[key]

    def result(self, key: str) -> dict[str, Any] | None:
        """The finished director result for ``key``, or None (missing, running or failed)."""
        with self._lock:
            future = self._futures.get(key)
        if future is None or not future.done() or future.exception() is not None:
            return None
        return future.result()

    def appraisal(self, key: str) -> dict[str, Any] | None:
        result = self.result(key)
        return result.get("appraisal") if result else None

    def future(self, key: str) -> Future | None:
        with self._lock:
            return self._futures.get(key)

    def put(self, key: str, result: dict[str, Any]) -> None:
        """Store a finished result (tests, CLI)."""
        future: Future = Future()
        future.set_result(result)
        with self._lock:
            self._futures[key] = future


@dataclass
class _Session:
    id: str
    confirmed: list[str]
    first: str
    seen: float


class SessionTracker:
    """Which conversation a request belongs to (for the log only; the state never depends on it).

    An explicit id from the request wins. A request with no confirmed turns starts a new
    session (unless the newest one is also still at its first turn and was seen seconds
    ago: a speculative duplicate). Otherwise a request continues the most recent session
    whose confirmed student turns are a prefix of its own.
    """

    def __init__(self) -> None:
        self._sessions: list[_Session] = []
        self._lock = threading.Lock()

    def resolve(self, student_texts: list[str], confirmed: int, explicit: str | None = None) -> str:
        texts = [normalise(t) for t in student_texts]
        now = time.time()
        with self._lock:
            if explicit:
                return explicit
            first = texts[0] if texts else ""
            match = None
            if confirmed == 0:
                newest = self._sessions[-1] if self._sessions else None
                if newest and not newest.confirmed and now - newest.seen < _SESSION_NEW_S:
                    match = newest
            else:
                for session in reversed(self._sessions):
                    n = len(session.confirmed)
                    if now - session.seen > _SESSION_IDLE_S or len(texts) < n:
                        continue
                    if (n and texts[:n] == session.confirmed) or (not n and session.first == first):
                        match = session
                        break
            if match is not None:
                match.confirmed = texts[:confirmed]
                match.first = match.first or first
                match.seen = now
                return match.id
            sid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
            self._sessions.append(_Session(id=sid, confirmed=texts[:confirmed], first=first, seen=now))
            self._sessions = self._sessions[-8:]
            return sid


class SessionLog:
    """Appends JSON lines to engine/logs/<session>.jsonl from a single worker thread."""

    def __init__(self, folder: Path | None = LOG_DIR) -> None:
        self.folder = folder
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="turnlog")

    def write(self, session: str, record: dict[str, Any]) -> Future | None:
        if self.folder is None:
            return None
        return self._pool.submit(self._append, session, record)

    def run(self, fn: Callable[[], None]) -> Future | None:
        """Run ``fn`` (build a record and append it) in the log thread."""
        if self.folder is None:
            return None
        return self._pool.submit(fn)

    def _append(self, session: str, record: dict[str, Any]) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in session)[:80]
            with (self.folder / f"{safe}.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError as exc:
            log.warning("turn log failed: %s", exc)

    def flush(self) -> None:
        self._pool.submit(lambda: None).result(timeout=5)


@dataclass
class PreparedTurn:
    plan: TurnPlan
    prompt: str  # system prompt: constant for the case, so the provider caches it with the history
    tail: str  # per-turn state (private topics, stance, already said): a system message after the history
    history: list[dict[str, Any]]
    session: str
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    t0: float = field(default_factory=time.perf_counter)
    future: Future | None = None
    missing: list[StudentTurn] = field(default_factory=list)  # confirmed turns without an appraisal yet

    @property
    def silence(self) -> bool:
        return self.plan.silence

    @property
    def key(self) -> str | None:
        return self.plan.current.key if self.plan.current else None


class TurnPipeline:
    """Gate, act, appraise and log for one loaded case."""

    def __init__(
        self,
        config: PatientConfig,
        case_data: dict[str, Any] | None,
        *,
        director: Any | None = None,
        covers: list[SecretCover] | None = None,
        log_folder: Path | None = LOG_DIR,
    ) -> None:
        self.config = config
        self.case_data = case_data
        self.director = director
        self.state_manager = StateManager(config, covers)
        self.cache = AppraisalCache()
        self.sessions = SessionTracker()
        self.log = SessionLog(log_folder)
        self.system_prompt = build_static_prompt(config)  # constant for the case
        self._known: set[str] | None = None  # words the patient may use freely (secret leak check)
        if log_folder is not None:
            self.rehydrate(log_folder)

    def rehydrate(self, folder: Path) -> int:
        """Load this case's appraisals from recent turn logs, so a restart does not re-lock secrets."""
        try:
            files = sorted(folder.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            return 0
        loaded = 0
        cutoff = time.time() - _REHYDRATE_AGE_S
        for path in files[:_REHYDRATE_FILES]:
            try:
                if path.stat().st_mtime < cutoff:
                    break
                lines = path.read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            for line in lines:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                director = record.get("director") or {}
                key = record.get("key")
                if record.get("case") != self.config.case_id or not key or not director.get("appraisal"):
                    continue
                if self.cache.future(key) is None:
                    self.cache.put(key, {**director, "latency_ms": None})
                    loaded += 1
        if loaded:
            log.info("rehydrated %d appraisals for %s from %s", loaded, self.config.case_id, folder)
        return loaded

    # Covers can arrive after loading (generated in the background).
    def set_covers(self, covers: list[SecretCover]) -> None:
        self.state_manager.covers = covers

    @property
    def state(self) -> ConversationState:
        return self.state_manager.state

    def constant_prompt(self, prompt_suffix: str = "") -> str:
        """The case prompt plus a caller's constant suffix (the voice route's rules): the cached prefix."""
        suffix = (prompt_suffix or "").strip()
        return f"{self.system_prompt}\n\n{suffix}" if suffix else self.system_prompt

    def prompt_for(self, state: ConversationState | None, prompt_suffix: str = "") -> str:
        """The whole prompt as one text (for /prompt and the CLI)."""
        if not prompt_suffix:
            return build_system_prompt(self.config, state=state, covers=self.state_manager.covers)
        note = self.tail_for(state)
        base = self.constant_prompt(prompt_suffix)
        return f"{base}\n\n{note}" if note else base

    def tail_for(self, state: ConversationState | None, inner: str | None = None) -> str:
        return build_turn_context(self.config, state=state, covers=self.state_manager.covers, inner=inner)

    def prompts(
        self, state: ConversationState | None, prompt_suffix: str = "", inner: str | None = None,
    ) -> tuple[str, str]:
        """(system prompt, tail) for the actor: everything that changes per turn comes after the constant part.

        ``prompt_suffix`` is constant text that goes right after the case prompt, before the per-turn
        state note (the voice route's rules), so it stays in the cached prefix.
        """
        base = self.constant_prompt(prompt_suffix)
        state_note = self.tail_for(state, inner)
        if state_note_mode() == "tail":  # constant system prompt + the state as a system message after the history
            return base, state_note
        # default: the state at the very end of the system prompt (measured faster, see eval/RESULTS.md)
        return (f"{base}\n\n{state_note}" if state_note else base), ""

    def prepare(
        self, history: list[dict[str, Any]], session_hint: str | None = None, *, prompt_suffix: str = "",
    ) -> PreparedTurn:
        plan = self.state_manager.plan(history, self.cache.appraisal)
        students = student_turns(history)
        confirmed = len(students) - (1 if plan.current else 0)
        session = self.sessions.resolve([t.text for t in students], confirmed, session_hint)
        missing = [t for t in reversed(students[:confirmed]) if self.cache.future(t.key) is None][:BACKFILL_TURNS]
        prompt, tail = self.prompts(plan.state, prompt_suffix, self.inner_monologue(students[:confirmed], plan.state))
        return PreparedTurn(
            plan=plan, prompt=prompt, tail=tail, history=history, session=session, missing=missing,
        )

    def silence_prompt(self, history: list[dict[str, Any]], *, prompt_suffix: str = "") -> tuple[str, str]:
        """(system prompt, tail) for a reply that is not a student turn (the voice route's silence continuation).

        The same gated prompt as ``prepare`` for this history (state from the confirmed turns and their
        cached appraisals, locked secrets as covers), but no session, no appraisal and no turn log.
        """
        plan = self.state_manager.plan(history, self.cache.appraisal)
        students = student_turns(history)
        confirmed = students[: len(students) - (1 if plan.current else 0)]
        return self.prompts(plan.state, prompt_suffix, self.inner_monologue(confirmed, plan.state))

    def start_appraisal(self, turn: PreparedTurn) -> Future | None:
        """Director call for the current student turn (shared by duplicate requests).

        Confirmed turns that never got one (server restart, a request that never came)
        are appraised in the background too; they count from the next request on.
        Returns the current turn's future (None for silence or without a director).
        """
        if self.director is None:
            return None
        for missed in turn.missing:
            self.cache.submit(missed.key, self._call(missed), retry=hasattr(self.director, "perform"))
        current = turn.plan.current
        if current is None:
            return None
        turn.future = self.cache.submit(current.key, self._call(current), retry=hasattr(self.director, "perform"))
        return turn.future

    def _call(self, student: StudentTurn) -> Callable[[], dict[str, Any]]:
        # The engine's own secret list and ids (the adapted config), never the raw case's numbering
        texts = dict(zip(self.state_manager.secret_ids, self.config.information_tiers.gated_secrets))
        topics = {c.id: f"{texts.get(c.id, c.text)} (area: {c.topic})" for c in self.state_manager.covers}
        case, director = self.case_data, self.director

        def call() -> dict[str, Any]:
            if hasattr(director, "perform"):
                return director.perform(case, student.history, topics)
            return {"face": director.direct(case, student.history), "appraisal": None, "latency_ms": None}

        return call

    def inner_monologue(self, confirmed: list[StudentTurn], state: ConversationState) -> str | None:
        """What is on the patient's mind: the inner monologue from the newest confirmed turn's director call.

        One turn behind, like trust. Falls back to the turn before while the newest is still running. Dropped
        when it uses a word that only a still-locked secret contains (the director knows the secrets).
        """
        inner = None
        for student in reversed(confirmed[-2:]):
            inner = (self.cache.result(student.key) or {}).get("inner")
            if inner:
                break
        if not inner:
            return None
        if self._known is None:
            self._known = known_words(self.config)
        for sid in self.state_manager.secret_ids:
            if sid not in state.unlocked_secrets and leaked_words(inner, self.state_manager.secret_text(sid), self._known):
                log.info("inner monologue dropped: it uses words of a locked secret")
                return None
        return inner

    def stream(self, turn: PreparedTurn, pieces: Iterable[str]) -> Iterator[str]:
        """The actor's pieces with the length cap applied."""
        return cap_reply(pieces)

    def finish(
        self, turn: PreparedTurn, reply: str, *, ttft_ms: float | None, total_ms: float, aborted: bool = False,
        cut: bool = False, face: dict[str, Any] | None = None,
    ) -> None:
        """Log the turn once its appraisal is in (never blocks the caller)."""
        before = turn.plan.state.summary()
        current = turn.plan.current
        record: dict[str, Any] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "session": turn.session, "request": turn.request_id,
            "case": self.config.case_id,
            "turn": current.index if current else None, "key": current.key if current else None,
            "silence": turn.plan.silence, "student": current.text if current else _last_user(turn.history),
            "reply": reply, "words": len(reply.split()), "cut": cut, "aborted": aborted,
            "hint": {"delta": turn.plan.hint_delta, "signals": turn.plan.hint_signals},
            "state_before": before,
            "timings_ms": {"ttft": round(ttft_ms) if ttft_ms is not None else None, "total": round(total_ms)},
        }
        if face is not None:
            record["face"] = face  # the face the reply was spoken with (the actor's marker or the director's)

        def write(_: Any = None) -> None:
            result = self.cache.result(current.key) if current else None
            if result:
                record["director"] = {
                    "face": result.get("face"), "appraisal": result.get("appraisal"), "inner": result.get("inner"),
                }
                record["timings_ms"]["appraisal"] = result.get("latency_ms")
            try:
                record["state_after"] = self.state_manager.after(turn.history, self.cache.appraisal).summary()
            except Exception as exc:  # never let logging break a turn
                record["state_after"] = {"error": str(exc)[:200]}
            self.log._append(turn.session, record)

        # The fold and the write run in the log thread, never before the reply's stop chunk
        if turn.future is not None and not turn.future.done():
            turn.future.add_done_callback(lambda _: self.log.run(write))
        else:
            self.log.run(write)


def _last_user(history: list[dict[str, Any]]) -> str:
    return next((str(m.get("content")) for m in reversed(history) if isinstance(m, dict) and m.get("role") == "user"), "")
