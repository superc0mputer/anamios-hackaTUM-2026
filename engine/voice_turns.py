"""Voice-route turn handling for the ElevenLabs custom LLM (used by ``voice_server``).

Four pieces, each small and testable without network:

* ``RequestLog``: raw request logging (JSONL under ``engine/logs/``, size-capped,
  secrets redacted), so we can see what ElevenLabs sends on silence, interruptions and
  speculative turns.
* Silence turns: when the student says nothing for ``turn_timeout`` seconds, ElevenLabs
  calls us again with a last user message of just "...". ``silence_decision`` picks one of
  two answers: continue once with one short sentence (the patient was telling their story),
  or stay quiet by calling ElevenLabs' ``skip_turn`` system tool. The patient never nags
  ("Could you ask me what's been happening?").
* ``voice_addendum``: the voice-route prompt section (prompts/voice.j2) that lets the
  patient use a few ElevenLabs v4 audio tags, matched to the face the director chose.
* ``SpokenTextFilter``: a streaming filter that drops tags not on the list and *asterisk*
  or (parenthesised) stage directions, even when they are split across chunks.

Environment (engine/.env):
    VOICE_AUDIO_TAGS        "off" removes every audio tag (for agents on eleven_flash_v2,
                            which would read "[sighs]" aloud). Default on.
    VOICE_REQUEST_LOG       path of the JSONL log (default logs/voice_requests.jsonl), "off" disables
    VOICE_REQUEST_LOG_MAX_MB size cap; the file is rotated to .1 when it grows past it (default 5)
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from collections.abc import Iterable, Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

ENGINE_DIR = Path(__file__).resolve().parent
DEFAULT_LOG_PATH = ENGINE_DIR / "logs" / "voice_requests.jsonl"

# ElevenLabs v4 audio tags that describe a sound, all from the ElevenLabs docs
# (TTS best practices: "Prompting Eleven v4" voice-related and sound-effect tags, and the
# non-verbal tags of the "Enhance" prompt). Anything else in brackets is removed.
AUDIO_TAGS: dict[str, str] = {
    "sighs": "resignation, tiredness, frustration or relief",
    "exhales": "relief, or letting out tension",
    "exhales sharply": "a stab of pain, or sudden irritation",
    "inhales deeply": "gathering yourself before something hard to say",
    "short pause": "a moment of hesitation or searching for a word",
    "clears throat": "awkwardness before an embarrassing topic",
    "gulps": "nervousness or fear",
    "chuckles": "light, slightly awkward or nervous amusement",
    "laughs": "real amusement, or a thin laugh when joking about something scary",
    "whispers": "something private or shameful, said quietly",
    "crying": "only at a big emotional moment, when you are very sad",
}
MAX_TAGS_PER_REPLY = 2

# Which tags fit which face (director.EMOTIONS). Pain overrides the face.
TAGS_FOR_EMOTION: dict[str, tuple[str, ...]] = {
    "neutral": ("sighs", "short pause"),
    "happy": ("chuckles", "laughs"),
    "sad": ("sighs", "exhales", "whispers", "crying"),
    "fear": ("inhales deeply", "gulps", "short pause"),
    "disgust": ("exhales sharply", "sighs"),
    "anger": ("sighs", "exhales sharply"),
    "surprise": ("inhales deeply", "short pause"),
    "boredom": ("sighs",),
    "confidence": ("chuckles",),
    "confusion": ("short pause", "clears throat"),
    "excitement": ("laughs", "inhales deeply"),
    "playfulness": ("chuckles", "laughs"),
}
PAIN_TAGS = ("exhales sharply", "inhales deeply", "sighs")
EMOTION_WORDS = {
    "neutral": "calm", "happy": "happy", "sad": "sad", "fear": "afraid", "disgust": "disgusted", "anger": "angry",
    "surprise": "surprised", "boredom": "bored", "confidence": "confident", "confusion": "confused",
    "excitement": "excited", "playfulness": "playful",
}

# A silence turn: the last user message is only dots (ElevenLabs sends "..." on turn timeout).
_SILENCE_RE = re.compile(r"^[\s.…]*$")
# Student prompts that invite the patient to tell their story.
_OPEN_PROMPT_RE = re.compile(
    r"\b(tell me|what (brings|brought|happened|has been|'s been|is going on|seems|kind|exactly|else)|"
    r"how (did|does|has|have|are|is|would|do)|describe|walk me through|go on|explain|why|"
    r"when did|in your own words|anything else)\b",
    re.IGNORECASE,
)
# A continuation must never coach or prompt the student.
_NAG_RE = re.compile(
    r"\b(ask me|you (could|can|might|should|may|want to|wanted to) (ask|know)|any(thing)? (else )?you|"
    r"what else (do|would|can|should) you|are you (still )?there|still there|go ahead|doctor\?|"
    r"should i (go on|continue|tell))\b",
    re.IGNORECASE,
)
CONTINUATION_MAX_WORDS = 25

CONTINUATION_INSTRUCTIONS = """## The student is quiet
The student has said nothing for a while after your last answer; they may be thinking or writing notes.
Continue what you were just saying with ONE short sentence (at most fifteen words) that adds one small,
natural detail a real patient would add unprompted: when it started, what it feels like, what you were doing,
how it affects your day. Only details from your case; never a secret and nothing you would hold back.
Never ask the student anything, never suggest what they could ask, never prompt them to speak, never repeat
yourself. If there is nothing natural to add, reply with exactly: SKIP"""


# ---------------------------------------------------------------------------
# Silence turns


def message_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # OpenAI content parts
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


def is_silence_text(text: str) -> bool:
    return bool(_SILENCE_RE.match(text or ""))


def is_silence_turn(history: list[dict[str, Any]]) -> bool:
    """True when ElevenLabs re-runs the turn without new student words (turn timeout)."""
    turns = [m for m in history if m.get("role") in ("user", "assistant")]
    if not turns:
        return False
    last = turns[-1]
    return last.get("role") == "user" and is_silence_text(message_text(last))


def without_silence(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The history without the "..." placeholders (they are not words the student said)."""
    return [m for m in history if not (m.get("role") == "user" and is_silence_text(message_text(m)))]


def _words(text: str) -> int:
    return len(re.findall(r"[\w']+", strip_tags(text)))


def silence_decision(history: list[dict[str, Any]]) -> tuple[str, str]:
    """("continue" | "skip", reason) for a silence turn. Stateless, so speculative retries agree."""
    last_student = None
    for index in range(len(history) - 1, -1, -1):
        m = history[index]
        if m.get("role") == "user" and not is_silence_text(message_text(m)):
            last_student = index
            break
    if last_student is None:
        return "skip", "the student has not spoken yet"
    replies = [
        message_text(m) for m in history[last_student + 1:]
        if m.get("role") == "assistant" and strip_tags(message_text(m)).strip()
    ]
    if not replies:
        return "skip", "no patient reply since the student spoke"
    if len(replies) > 1:
        return "skip", "already continued once since the student spoke"
    reply = strip_tags(replies[0]).strip()
    if reply.endswith("?"):
        return "skip", "the patient asked something and waits for the answer"
    student = message_text(history[last_student])
    words = _words(reply)
    open_prompt = bool(_OPEN_PROMPT_RE.search(student))
    if (open_prompt and words >= 6) or words >= 18:
        return "continue", "the patient was telling their story"
    return "skip", "the last answer was short or closed"


def continuation_history(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """History for the continuation call: placeholders replaced by one note that the student is quiet."""
    return [*without_silence(history), {"role": "user", "content": "(The student stays silent.)"}]


def clean_continuation(text: str, allow_tags: bool = True) -> str | None:
    """The continuation sentence to speak, or None when it should be skipped instead."""
    spoken = filter_text(text, allow_tags=allow_tags).strip()
    if not spoken or strip_tags(spoken).strip().upper().startswith("SKIP"):
        return None
    if "?" in spoken or _NAG_RE.search(spoken):
        return None
    first = re.split(r"(?<=[.!…])\s+", spoken, maxsplit=1)[0].strip()
    words = first.split()
    if len(words) > CONTINUATION_MAX_WORDS:
        first = " ".join(words[:CONTINUATION_MAX_WORDS]).rstrip(",;:") + "..."
    return first if strip_tags(first).strip() else None


# ---------------------------------------------------------------------------
# OpenAI-format responses (streamed and not)


def _chunk(completion_id: str, created: int, model: str, delta: dict[str, Any], finish: str | None = None) -> str:
    payload = {
        "id": completion_id, "object": "chat.completion.chunk", "created": created, "model": model,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }
    return f"data: {json.dumps(payload)}\n\n"


def skip_turn_sse(completion_id: str, created: int, model: str, reason: str) -> Iterator[str]:
    """ElevenLabs' skip_turn system tool as an OpenAI streamed tool call (finish_reason "tool_calls")."""
    call = {
        "index": 0, "id": f"call_{uuid.uuid4().hex[:24]}", "type": "function",
        "function": {"name": "skip_turn", "arguments": json.dumps({"reason": reason})},
    }
    yield _chunk(completion_id, created, model, {"role": "assistant", "content": None, "tool_calls": [call]})
    yield _chunk(completion_id, created, model, {}, "tool_calls")
    yield "data: [DONE]\n\n"


def skip_turn_message(reason: str) -> dict[str, Any]:
    """The same tool call for a non-streamed response (choices[0])."""
    return {
        "index": 0,
        "message": {
            "role": "assistant", "content": None,
            "tool_calls": [{
                "id": f"call_{uuid.uuid4().hex[:24]}", "type": "function",
                "function": {"name": "skip_turn", "arguments": json.dumps({"reason": reason})},
            }],
        },
        "finish_reason": "tool_calls",
    }


def text_sse(completion_id: str, created: int, model: str, pieces: Iterable[str]) -> Iterator[str]:
    yield _chunk(completion_id, created, model, {"role": "assistant"})
    for piece in pieces:
        if piece:
            yield _chunk(completion_id, created, model, {"content": piece})
    yield _chunk(completion_id, created, model, {}, "stop")
    yield "data: [DONE]\n\n"


def offers_skip_turn(body: dict[str, Any]) -> bool:
    """Whether the agent has the skip_turn system tool (it then appears in ``tools``)."""
    for tool in body.get("tools") or []:
        function = tool.get("function") if isinstance(tool, dict) else None
        if isinstance(function, dict) and function.get("name") == "skip_turn":
            return True
    return False


# ---------------------------------------------------------------------------
# Audio tags and the spoken-text filter


def tags_enabled() -> bool:
    return (os.getenv("VOICE_AUDIO_TAGS") or "on").strip().lower() not in ("off", "0", "false", "no")


def _normalize_tag(inner: str) -> str:
    return " ".join(inner.strip().lower().split())


def strip_tags(text: str) -> str:
    """Text without any [bracketed] tags (for word counts and checks)."""
    return re.sub(r"\[[^\]]*\]", "", text or "")


class SpokenTextFilter:
    """Streaming filter for the text that ElevenLabs turns into speech.

    Keeps the allowed audio tags (at most ``max_tags`` per reply) and drops every other
    ``[tag]``, ``*stage direction*`` and ``(parenthesised direction)``. Spans may be split
    across chunks. Only an open span (at most ``MAX_HOLD`` characters) and the spaces at the
    end of a chunk are held back, so a dropped span never leaves "away ." behind; all other
    text is passed on as soon as it arrives, so the filter adds no latency.
    """

    _CLOSERS = {"[": "]", "*": "*", "(": ")"}
    # Text is held back only while a span is open, and never more than this: a longer span was
    # not a tag or direction, so its words are released (without the opener).
    MAX_HOLD = 40
    _PUNCTUATION = ".,!?;:…"

    def __init__(self, allowed: Iterable[str] | None = None, max_tags: int = MAX_TAGS_PER_REPLY) -> None:
        self.allowed = {_normalize_tag(t) for t in (AUDIO_TAGS if allowed is None else allowed)}
        self.max_tags = max_tags
        self.tags_used = 0
        self._opener: str | None = None
        self._span = ""
        self._last = ""  # last character emitted
        self._ws = ""  # spaces not yet emitted (before a span or at a chunk end)
        self._dropped = False  # a span was dropped since the last emitted text
        self._ws_after = False  # ... and spaces followed it

    def _emit(self, text: str) -> str:
        if not text:
            return ""
        if self._dropped:
            stripped = text.lstrip(" \t")
            if not stripped:
                self._ws_after = True
                return ""
            spaced = bool(self._ws) or self._ws_after or len(stripped) < len(text)
            sep = "" if not self._last or stripped[0] in self._PUNCTUATION else (" " if spaced else "")
            text = sep + stripped
            self._dropped = self._ws_after = False
        else:
            text = self._ws + text
        body = text.rstrip(" \t")
        self._ws = text[len(body):]
        if body:
            self._last = body[-1]
        return body

    def _close_span(self) -> str:
        opener, inner = self._opener, self._span
        self._opener, self._span = None, ""
        if opener == "[":
            tag = _normalize_tag(inner)
            if tag in self.allowed and self.tags_used < self.max_tags:
                self.tags_used += 1
                return self._emit(f"[{tag}]")
        self._dropped = True
        return ""

    def feed(self, chunk: str) -> str:
        out: list[str] = []
        plain: list[str] = []
        for ch in chunk:
            if self._opener is None:
                if ch in "])":
                    continue  # a stray closer (its span was released as words) is never spoken
                if ch in self._CLOSERS:
                    out.append(self._emit("".join(plain)))
                    plain = []
                    self._opener = ch
                else:
                    plain.append(ch)
                continue
            if ch == self._CLOSERS[self._opener]:
                out.append(self._close_span())
            else:
                self._span += ch
                if len(self._span) > self.MAX_HOLD:
                    # Not a direction after all: keep the words, drop the stray opener
                    released = self._span
                    self._opener, self._span = None, ""
                    plain.append(released)
        out.append(self._emit("".join(plain)))
        return "".join(out)

    def flush(self) -> str:
        """End of reply: an unclosed span is dropped (it was a direction cut short), as are trailing spaces."""
        self._opener, self._span, self._ws = None, "", ""
        return ""

    def filter_stream(self, pieces: Iterable[str]) -> Iterator[str]:
        for piece in pieces:
            out = self.feed(piece)
            if out:
                yield out
        tail = self.flush()
        if tail:
            yield tail


def filter_text(text: str, allow_tags: bool = True) -> str:
    f = SpokenTextFilter(allowed=None if allow_tags else ())
    return f.feed(text) + f.flush()


# ---------------------------------------------------------------------------
# Voice prompt addendum


@lru_cache(maxsize=1)
def _template():
    env = Environment(
        loader=FileSystemLoader(ENGINE_DIR / "prompts"), autoescape=False, undefined=StrictUndefined,
        trim_blocks=True, lstrip_blocks=True,
    )
    return env.get_template("voice.j2")


def _intensity_word(intensity: float) -> str:
    if intensity < 0.35:
        return "slightly"
    if intensity < 0.8:
        return "clearly"
    return "strongly"


def suggested_tags(face: dict[str, Any] | None) -> list[str]:
    face = face or {}
    pain = float(face.get("pain") or 0.0)
    if pain >= 5:
        return list(PAIN_TAGS)
    tags = list(TAGS_FOR_EMOTION.get(str(face.get("emotion") or "neutral"), TAGS_FOR_EMOTION["neutral"]))
    if "crying" in tags and float(face.get("intensity") or 0.0) < 1.0:
        tags.remove("crying")  # crying only at a strong moment
    return tags


def voice_addendum(face: dict[str, Any] | None = None, allow_tags: bool | None = None) -> str:
    """The voice-route prompt section, with the face the patient shows right now."""
    face = face or {}
    allow = tags_enabled() if allow_tags is None else allow_tags
    emotion = str(face.get("emotion") or "neutral")
    intensity = float(face.get("intensity") or 0.5)
    text = _template().render(
        allow_tags=allow,
        tags=AUDIO_TAGS,
        max_tags=MAX_TAGS_PER_REPLY,
        emotion=EMOTION_WORDS.get(emotion, "calm"),
        intensity_word=_intensity_word(intensity),
        pain=round(float(face.get("pain") or 0.0)),
        discomfort=float(face.get("discomfort") or 0.0),
        fitting=suggested_tags(face),
    )
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# ---------------------------------------------------------------------------
# Raw request log

_REDACT_HEADERS = {"authorization", "cookie", "xi-api-key", "x-api-key", "proxy-authorization"}
_TAIL = 6
_MAX_CONTENT = 600


def _short_message(m: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in m.items():
        if key == "content" and isinstance(value, str) and len(value) > _MAX_CONTENT:
            out[key] = value[:_MAX_CONTENT] + f"... ({len(value)} chars)"
        else:
            out[key] = value
    return out


class RequestLog:
    """Append-only JSONL log of what ElevenLabs sends, capped in size (one rotated backup)."""

    def __init__(self, path: Path | str | None = None, max_bytes: int | None = None) -> None:
        raw = os.getenv("VOICE_REQUEST_LOG") if path is None else str(path)
        raw = (raw or "").strip()
        self.enabled = raw.lower() not in ("off", "0", "false", "no")
        self.path = Path(raw) if raw and self.enabled else DEFAULT_LOG_PATH
        if not self.path.is_absolute():
            self.path = ENGINE_DIR / self.path
        if max_bytes is None:
            try:
                max_bytes = int(float(os.getenv("VOICE_REQUEST_LOG_MAX_MB") or 5) * 1024 * 1024)
            except ValueError:
                max_bytes = 5 * 1024 * 1024
        self.max_bytes = max_bytes

    def write(self, record: dict[str, Any]) -> None:
        if not self.enabled:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size > self.max_bytes:
                self.path.replace(self.path.with_name(self.path.name + ".1"))
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"ts": round(time.time(), 3), **record}, ensure_ascii=False, default=str) + "\n")
        except OSError:
            pass  # logging must never break a conversation

    def request(self, completion_id: str, body: dict[str, Any], headers: Any, turn: dict[str, Any]) -> None:
        messages = [m for m in body.get("messages") or [] if isinstance(m, dict)]
        system = next((message_text(m) for m in messages if m.get("role") == "system"), None)
        self.write({
            "type": "request",
            "id": completion_id,
            "headers": {k: ("<redacted>" if k.lower() in _REDACT_HEADERS else v) for k, v in dict(headers).items()},
            "body_keys": sorted(body.keys()),
            "extra": {k: v for k, v in body.items() if k not in ("messages", "tools")},
            "n_messages": len(messages),
            "roles": "".join((m.get("role") or "?")[0] for m in messages),
            "system_head": system[:4000] if system else None,  # what ElevenLabs injects
            "messages_tail": [_short_message(m) for m in messages[-_TAIL:]],
            "tools": body.get("tools"),
            "turn": turn,
        })

    def reply(self, completion_id: str, raw: str, spoken: str, **extra: Any) -> None:
        self.write({"type": "reply", "id": completion_id, "raw": raw, "spoken": spoken, **extra})
