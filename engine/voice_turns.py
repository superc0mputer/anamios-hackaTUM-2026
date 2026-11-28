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

* ``FaceMarker``: the actor starts every reply with a hidden ``<<emotion intensity discomfort>>``
  marker for its own face (same call as the words, so face and words agree). It is parsed from the
  first streamed tokens, split chunks included, and never spoken or logged as speech.

Environment (engine/.env):
    VOICE_AUDIO_TAGS        "off" removes every audio tag (for agents on eleven_flash_v2,
                            which would read "[sighs]" aloud). Default on.
    VOICE_FACE_MARKER       "off": no face marker in the prompt; the director's face is used. Default on.
    VOICE_FACE_NOTE         where the per-turn face note goes: "system" (end of the system prompt,
                            default, measured faster) or "tail" (a system message after the history)
    VOICE_REQUEST_LOG       path of the JSONL log (default logs/voice_requests.jsonl), "off" disables
    VOICE_REQUEST_LOG_MAX_MB size cap; the file is rotated to .1 when it grows past it (default 5)
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from collections import OrderedDict, deque
from collections.abc import Callable, Iterable, Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from director import EMOTIONS
from expression import AUDIO_TAGS, PAIN_TAGS, fitting_tags

ENGINE_DIR = Path(__file__).resolve().parent
DEFAULT_LOG_PATH = ENGINE_DIR / "logs" / "voice_requests.jsonl"

# The audio tags, what they are for and how the face reacts: one table in expression.py
MAX_TAGS_PER_REPLY = 2
__all__ = ["AUDIO_TAGS", "PAIN_TAGS"]  # re-exported for callers of this module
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
The student has said nothing for a while after your last answer; they are waiting attentively, as doctors are
taught to do. Real patients keep talking when the doctor waits, so this is the one moment where "only answer what
is asked" is relaxed: go on with what you were just saying in ONE short sentence (at most fifteen words). Add one
small, natural detail about the same complaint or topic as your last answer: what it feels like, when it happens,
what you were doing, how it affects your day, or how you feel about it. Use only things that are true in your case
and that you would readily tell if asked; never a secret, never anything you hold back, nothing new and unrelated.
Never ask the student anything, never suggest what they could ask, never prompt them to speak, never repeat
yourself. Only if your last answer clearly finished the topic and there is nothing natural to add, reply with
exactly: SKIP"""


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
    """True when ElevenLabs re-runs the turn without new student words: a turn timeout ("..."),
    or a history that ends with the patient's own message or a tool result (e.g. after skip_turn)."""
    turns = [m for m in history if m.get("role") in ("user", "assistant", "tool")]
    if not turns:
        return False
    last = turns[-1]
    return last.get("role") != "user" or is_silence_text(message_text(last))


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


# The end of a sentence: . ! ? followed by a space or the end, but not an ellipsis ("Well... it")
_SENTENCE_END_RE = re.compile(r"(?:(?<!\.)\.|[!?])(?=\s|$)")


def first_sentence(pieces: Iterable[str]) -> str:
    """Read a streamed reply only up to the end of its first sentence (then stop the stream)."""
    text = ""
    try:
        for piece in pieces:
            text += piece
            match = _SENTENCE_END_RE.search(text)
            if (match and _words(text[:match.end()]) >= 2) or _words(text) > CONTINUATION_MAX_WORDS + 5:
                return text[:match.end()] if match else text
            if re.fullmatch(r"\W*skip\W*", text, re.IGNORECASE) and len(text) >= 4:
                return text
    finally:
        close = getattr(pieces, "close", None)
        if close is not None:
            close()  # stops the model's stream
    return text


def clean_continuation(text: str, allow_tags: bool = True) -> str | None:
    """The continuation sentence to speak, or None when it should be skipped instead."""
    spoken = filter_text(text, allow_tags=allow_tags).strip()
    if not spoken or re.fullmatch(r"\W*skip\W*", strip_tags(spoken), re.IGNORECASE):
        return None
    if "?" in spoken or _NAG_RE.search(spoken):
        return None
    match = _SENTENCE_END_RE.search(spoken)
    first = (spoken[:match.end()] if match else spoken).strip()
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


def spoken_tags(text: str) -> list[str]:
    """The allowed tags in already filtered text, in order."""
    return [_normalize_tag(m) for m in re.findall(r"\[([^\]]*)\]", text or "") if _normalize_tag(m) in AUDIO_TAGS]


def strip_tags(text: str) -> str:
    """Text without any [bracketed] tags (for word counts and checks)."""
    return re.sub(r"\[[^\]]*\]", "", text or "")


# First words of an *action* the model sometimes writes ("*shifts in the chair*"); other *spans*
# are emphasis ("I did *not* take them") and keep their words.
ACTION_WORDS = frozenset("""
sigh sighs laugh laughs chuckle chuckles smile smiles grin grins wince winces grimace grimaces cough coughs
clear clears nod nods shrug shrugs shake shakes look looks glance glances pause pauses rub rubs point points
shift shifts fidget fidgets sniff sniffs sniffle sniffles cry cries sob sobs swallow swallows gulp gulps
exhale exhales inhale inhales breathe breathes frown frowns hesitate hesitates whisper whispers mumble mumbles
mutter mutters groan groans moan moans gasp gasps lean leans touch touches hold holds wipe wipes take takes
sit sits stare stares blink blinks bite bites scratch scratches roll rolls raise raises lower lowers tear tears
clutch clutches squirm squirms tremble trembles shiver shivers yawn yawns
""".split())
_SENTENCE_END = ".!?…"


def looks_like_action(span: str) -> bool:
    words = [w.strip(",.;:!?").lower() for w in span.split()[:2]]
    return any(w in ACTION_WORDS or (len(w) > 4 and w.endswith("ing")) for w in words)


class SpokenTextFilter:
    """Streaming filter for the text that ElevenLabs turns into speech.

    Keeps the allowed audio tags (at most ``max_tags`` per reply) and drops every other
    ``[tag]``, ``(parenthesised direction)`` and ``*action*``; ``*emphasis*`` keeps its words.
    Spans may be split across chunks. Only an open span (at most ``MAX_HOLD`` characters) and
    the spaces at the end of a chunk are held back, so the filter adds no latency. A longer
    ``[``/``(`` span, or a long ``*action``, is dropped up to its closer or the end of the
    sentence (at most ``MAX_DROP`` characters). Emoticons such as ":)" and ":(" are text.
    """

    _CLOSERS = {"[": "]", "*": "*", "(": ")"}
    # Text is held back only while a span is open, and never more than this.
    MAX_HOLD = 40
    MAX_DROP = 200
    _PUNCTUATION = ".,!?;:…"

    def __init__(
        self, allowed: Iterable[str] | None = None, max_tags: int = MAX_TAGS_PER_REPLY,
        on_tag: Callable[[str], None] | None = None,
    ) -> None:
        self.allowed = {_normalize_tag(t) for t in (AUDIO_TAGS if allowed is None else allowed)}
        self.max_tags = max_tags
        self.on_tag = on_tag  # called with each kept tag (the face follows the voice, expression.py)
        self.tags_used = 0
        self._opener: str | None = None
        self._span = ""
        self._dropping: str | None = None  # the closer a long direction is dropped up to
        self._dropped_chars = 0
        self._swallow_star = False  # the closing * of a released long *span*
        self._prev = ""  # previous text character (emoticons)
        self._last = ""  # last character emitted
        self._ws = ""  # spaces not yet emitted (before a span or at a chunk end)
        self._dropped = False  # a span was dropped since the last emitted text
        self._ws_after = False  # ... and spaces followed it
        self._inserted = False  # insert_tag() put a tag before the reply
        self._sentence_done = False  # the first sentence has ended

    def insert_tag(self, tag: str) -> str:
        """Put one tag before the reply (from the actor's face marker): counts towards ``max_tags``,
        sends no ``on_tag`` cue (the marker's face shows the feeling already), and a tag the model
        writes in the same first sentence is dropped, so that sentence has one tag."""
        tag = _normalize_tag(tag)
        if tag not in self.allowed or self.tags_used >= self.max_tags or self._last:
            return ""
        self.tags_used += 1
        self._inserted = True
        self._ws = ""
        out = self._emit(f"[{tag}]")
        self._ws = " "
        return out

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
            if not self._sentence_done and _SENTENCE_END_RE.search(strip_tags(body)):
                self._sentence_done = True
        return body

    def _close_tag(self, inner: str) -> str:
        tag = _normalize_tag(inner)
        first_sentence_taken = self._inserted and not self._sentence_done
        if tag in self.allowed and self.tags_used < self.max_tags and not first_sentence_taken:
            self.tags_used += 1
            if self.on_tag is not None:
                self.on_tag(tag)
            return self._emit(f"[{tag}]")
        self._dropped = True
        return ""

    def feed(self, chunk: str) -> str:
        out: list[str] = []
        plain: list[str] = []
        queue = deque(chunk)
        while queue:
            ch = queue.popleft()
            if self._dropping is not None:  # inside a long direction
                self._dropped_chars += 1
                if ch == self._dropping or ch in _SENTENCE_END or self._dropped_chars > self.MAX_DROP:
                    self._dropping, self._dropped = None, True
                continue
            if self._opener is None:
                emoticon = self._prev in (":", ";")
                self._prev = ch
                if ch in "])" and not emoticon:
                    continue  # a stray closer is never spoken
                if ch == "*" and self._swallow_star:
                    self._swallow_star = False
                    continue
                if ch in self._CLOSERS and not (ch == "(" and emoticon):
                    out.append(self._emit("".join(plain)))
                    plain = []
                    self._opener = ch
                    continue
                plain.append(ch)
                continue
            if ch == self._CLOSERS[self._opener]:
                opener, inner = self._opener, self._span
                self._opener, self._span = None, ""
                if opener == "[":
                    out.append(self._close_tag(inner))
                elif opener == "*" and inner.strip() and not looks_like_action(inner):
                    queue.extendleft(reversed(inner))  # emphasis: keep the words (scanned again)
                else:
                    self._dropped = True
                continue
            self._span += ch
            if len(self._span) > self.MAX_HOLD:
                opener, inner = self._opener, self._span
                self._opener, self._span = None, ""
                if opener == "*" and not looks_like_action(inner):
                    # a long *aside* or a stray asterisk: speak it (scanned again), skip its closing *
                    self._swallow_star = True
                    queue.extendleft(reversed(inner))
                else:
                    self._dropping, self._dropped_chars = self._CLOSERS[opener], len(inner)
        out.append(self._emit("".join(plain)))
        return "".join(out)

    def flush(self) -> str:
        """End of reply: an unclosed direction is dropped (cut short); unclosed *emphasis* keeps its words."""
        opener, inner = self._opener, self._span
        self._opener, self._span, self._dropping = None, "", None
        tail = ""
        if opener == "*" and inner.strip() and not looks_like_action(inner):
            tail = self.feed(inner)
        self._ws = ""
        return tail

    def filter_stream(self, pieces: Iterable[str]) -> Iterator[str]:
        for piece in pieces:
            out = self.feed(piece)
            if out:
                yield out
        tail = self.flush()
        if tail:
            yield tail


# ---------------------------------------------------------------------------
# The actor's face marker: <<emotion intensity [discomfort]>> at the start of every reply

MARKER_MAX_INTENSITY = 1.5
MARKER_MAX = 48  # characters between << and >>; longer is not a marker (dropped, never spoken)
_MARKER_RE = re.compile(
    r"^\s*([a-z_]+)\s*[,:;/]?\s*(\d+(?:[.,]\d+)?)?\s*[,;/]?\s*"
    r"(?:(?:d|disc|discomfort)\s*[=:]?\s*)?(\d+(?:[.,]\d+)?)?\s*$",
    re.IGNORECASE,
)
# Words models use instead of the 12 Unreal emotion names
_EMOTION_ALIASES = {
    "calm": "neutral", "angry": "anger", "annoyed": "anger", "irritated": "anger", "irritation": "anger",
    "indignant": "anger", "sadness": "sad", "upset": "sad", "scared": "fear", "afraid": "fear",
    "worried": "fear", "anxious": "fear", "anxiety": "fear", "frightened": "fear", "shock": "surprise",
    "shocked": "surprise", "surprised": "surprise", "confused": "confusion", "relief": "happy",
    "relieved": "happy", "joy": "happy", "disgusted": "disgust", "bored": "boredom", "excited": "excitement",
    "playful": "playfulness", "confident": "confidence",
}


# The marker-shaped start of an unclosed span ("<<sad 0.4 It hurts..."): the rest is text
_MARKER_PREFIX_RE = re.compile(
    r"\s*[a-z_]+\s*[,:;/]?\s*(?:\d+(?:[.,]\d+)?)?\s*[,;/]?\s*(?:(?:d|disc|discomfort)\s*[=:]?\s*\d+(?:[.,]\d+)?)?\s*"
    r"(?:\d+(?:[.,]\d+)?)?\s*",
    re.IGNORECASE,
)


def marker_enabled() -> bool:
    return (os.getenv("VOICE_FACE_MARKER") or "on").strip().lower() not in ("off", "0", "false", "no")


def _clamp(value: str | None, high: float) -> float | None:
    if value is None:
        return None
    try:
        return max(0.0, min(high, float(value.replace(",", "."))))
    except ValueError:
        return None


def parse_marker(inner: str) -> dict[str, Any] | None:
    """``{"emotion", "intensity", "discomfort"?}`` from the text between << and >>, or None."""
    match = _MARKER_RE.match(inner or "")
    if not match:
        return None
    emotion = match.group(1).lower()
    emotion = _EMOTION_ALIASES.get(emotion, emotion)
    if emotion not in EMOTIONS:
        return None
    intensity = _clamp(match.group(2), MARKER_MAX_INTENSITY)
    face: dict[str, Any] = {"emotion": emotion, "intensity": 0.4 if intensity is None else intensity}
    discomfort = _clamp(match.group(3), 1.0)
    if discomfort is not None:
        face["discomfort"] = discomfort
    return face


class FaceMarker:
    """Streaming: takes the leading ``<<emotion intensity [discomfort]>>`` off the actor's reply.

    The first marker at the start of the reply is the turn's face (``on_face``); a reply that starts
    with anything else, or with a broken marker, calls ``on_missing`` once (the director's face is
    then used). Any later ``<<...>>`` is dropped as well, never spoken. Only "<" at a chunk end and
    an open marker (at most ``MARKER_MAX`` characters) are held back.
    """

    def __init__(
        self, on_face: Callable[[dict[str, Any]], None] | None = None,
        on_missing: Callable[[], None] | None = None,
    ) -> None:
        self.on_face, self.on_missing = on_face, on_missing
        self.face: dict[str, Any] | None = None
        self.raw: str | None = None  # the marker text as the model wrote it (for the logs)
        self.decided = False
        self.t_decided: float | None = None
        self._lt = False  # one "<" held back
        self._span: str | None = None  # inside << >>
        self._gt = False  # one ">" seen inside the span
        self._started = False  # text has been emitted (spaces before it are dropped)

    def _decide(self, face: dict[str, Any] | None) -> None:
        if self.decided:
            return
        self.decided, self.face, self.t_decided = True, face, time.perf_counter()
        if face is not None and self.on_face is not None:
            self.on_face(face)
        elif face is None and self.on_missing is not None:
            self.on_missing()

    def _close(self) -> None:
        inner, self._span, self._gt = self._span or "", None, False
        if not self.decided:
            self.raw = inner.strip()
            self._decide(parse_marker(inner))

    def _broken(self) -> str:
        """An unclosed span: its marker-shaped start is the marker, the rest is text."""
        span, self._span, self._gt = self._span or "", None, False
        match = _MARKER_PREFIX_RE.match(span)
        cut = match.end() if match else 0
        if not self.decided:
            self.raw = span[:cut].strip()
            self._decide(parse_marker(span[:cut]))
        return span[cut:]

    def feed(self, chunk: str) -> str:
        out: list[str] = []
        queue = deque(chunk)
        while queue:
            ch = queue.popleft()
            if self._span is not None:
                if self._gt:
                    self._gt = False
                    if ch == ">":
                        self._close()
                        continue
                    self._close()  # a single ">" closed it; this character is text again
                elif ch == ">":
                    self._gt = True
                    continue
                else:
                    self._span += ch
                    if len(self._span) > MARKER_MAX:
                        queue.extendleft(reversed(self._broken()))
                    continue
            if self._lt:
                self._lt = False
                if ch == "<":
                    self._span = ""
                    continue
                self._decide(None)
                self._started = True
                out.append("<")
            if ch == "<":
                self._lt = True
                continue
            if not self._started:
                if ch.isspace():
                    continue  # spaces around the marker are never spoken
                self._decide(None)
                self._started = True
            out.append(ch)
        return "".join(out)

    def flush(self) -> str:
        """End of reply: an unclosed marker gives its text back; a reply without one is a missing marker."""
        out = ""
        if self._span is not None:
            if self._gt:
                self._close()
            else:
                out = self.feed(self._broken())
        if self._lt:
            self._lt = False
            out += "<"
        self._decide(None)
        return out


def format_marker(face: dict[str, Any]) -> str:
    """``<<emotion intensity [discomfort]>>`` for a face (as the actor writes it)."""
    parts = [str(face.get("emotion") or "neutral"), f"{float(face.get('intensity') or 0.4):g}"]
    if face.get("discomfort") is not None:
        parts.append(f"{float(face['discomfort']):g}")
    return "<<" + " ".join(parts) + ">>"


def _reply_key(text: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", strip_tags(_MARKER_ANY_RE.sub(" ", text or "")).lower()).split())


_MARKER_ANY_RE = re.compile(r"<<[^>]*>>?")


class ReplyFaces:
    """The face each spoken reply had, so the patient's earlier replies in the history show their marker again.

    ElevenLabs sends back only the spoken text, so without this every earlier reply in the history lacks
    the marker, and the model soon stops writing it. Lookups are by normalised text (tags removed); a reply
    cut short by an interruption matches the start of the stored one. Bounded LRU, thread-safe.
    """

    MIN_PREFIX = 20  # characters of a cut-off reply needed to match the start of a stored one

    def __init__(self, size: int = 500) -> None:
        self._faces: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._size = size
        self._lock = threading.Lock()

    def remember(self, text: str, face: dict[str, Any] | None) -> None:
        key = _reply_key(text)
        if not key or not face:
            return
        with self._lock:
            self._faces[key] = dict(face)
            self._faces.move_to_end(key)
            while len(self._faces) > self._size:
                self._faces.popitem(last=False)

    def face_for(self, text: str) -> dict[str, Any] | None:
        key = _reply_key(text)
        if not key:
            return None
        with self._lock:
            face = self._faces.get(key)
            if face is None and len(key) >= self.MIN_PREFIX:
                face = next((f for k, f in reversed(self._faces.items()) if k.startswith(key)), None)
        return face

    def marked(self, history: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """``history`` with each known patient reply starting with its marker (copies; nothing else changes)."""
        out = []
        for m in history:
            content = m.get("content")
            if m.get("role") == "assistant" and isinstance(content, str) and not content.lstrip().startswith("<<"):
                face = self.face_for(content)
                if face is not None:
                    m = {**m, "content": f"{format_marker(face)} {content.lstrip()}"}
            out.append(m)
        return out


def strip_marker(pieces: Iterable[str], marker: FaceMarker) -> Iterator[str]:
    """``pieces`` without the face marker; closing it closes the model's stream."""
    try:
        for piece in pieces:
            out = marker.feed(piece)
            if out:
                yield out
        rest = marker.flush()
        if rest:
            yield rest
    finally:
        close = getattr(pieces, "close", None)
        if close is not None:
            close()


def filter_text(text: str, allow_tags: bool = True) -> str:
    f = SpokenTextFilter(allowed=None if allow_tags else ())
    return f.feed(text) + f.flush()


# ---------------------------------------------------------------------------
# Voice prompt addendum


@lru_cache(maxsize=4)
def _template(name: str = "voice.j2"):
    env = Environment(
        loader=FileSystemLoader(ENGINE_DIR / "prompts"), autoescape=False, undefined=StrictUndefined,
        trim_blocks=True, lstrip_blocks=True,
    )
    return env.get_template(name)


def _number(value: Any, default: float) -> float:
    """A float from a face field; 0 stays 0 (only a missing or broken value becomes ``default``)."""
    try:
        return float(value) if value is not None else default
    except (TypeError, ValueError):
        return default


def feeling(face: dict[str, Any] | None) -> str:
    """ "calm", "a little sad", "afraid", "very angry" ... for the face Unreal shows."""
    face = face or {}
    emotion = str(face.get("emotion") or "neutral")
    word = EMOTION_WORDS.get(emotion, "calm")
    if emotion == "neutral":
        return word
    intensity = _number(face.get("intensity"), 0.5)
    if intensity < 0.35:
        return f"a little {word}"
    return f"very {word}" if intensity >= 0.8 else word


def suggested_tags(face: dict[str, Any] | None) -> list[str]:
    return fitting_tags(face)


def voice_addendum(allow_tags: bool, marker: bool | None = None) -> str:
    """The voice rules appended to the system prompt. Constant, so the prompt prefix stays cacheable.

    ``marker`` (default: ``VOICE_FACE_MARKER``) adds the face-marker rule.
    """
    return _voice_addendum(allow_tags, marker_enabled() if marker is None else marker)


@lru_cache(maxsize=4)
def _voice_addendum(allow_tags: bool, marker: bool) -> str:
    text = _template("voice.j2").render(
        allow_tags=allow_tags,
        tags={tag: entry.use for tag, entry in AUDIO_TAGS.items()},
        max_tags=MAX_TAGS_PER_REPLY,
        marker=marker,
        emotions=", ".join(EMOTIONS),
    )
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def prompt_parts(rules: str, note: str) -> tuple[str, str | None]:
    """(system_suffix, tail_system) for ChatActorClient.stream_reply.

    The per-turn note goes at the very end of the system prompt by default: the constant part
    before it stays a cached prefix, and a 15-turn test (gpt-6-luna, case-103) answered about
    150 ms sooner than with the note as a trailing system message (median first token 644 vs
    794 ms). VOICE_FACE_NOTE=tail sends it after the history instead, which also keeps the
    history in the cached prefix (it may pay off in much longer conversations).
    """
    if face_note_in_tail():
        return rules, note
    return f"{rules}\n\n{note}", None


def face_note_in_tail() -> bool:
    """VOICE_FACE_NOTE=tail: the per-turn face note goes in a system message after the history."""
    return (os.getenv("VOICE_FACE_NOTE") or "system").strip().lower() == "tail"


def voice_now(face: dict[str, Any] | None, allow_tags: bool, marker: bool | None = None) -> str:
    """The per-turn note (end of the system prompt): how the patient felt a moment ago, as the face showed it."""
    face = face or {}
    return _template("voice_now.j2").render(
        allow_tags=allow_tags,
        marker=marker_enabled() if marker is None else marker,
        fading=bool(face.get("fading")),
        feeling=feeling(face),
        pain=round(_number(face.get("pain"), 0.0)),
        discomfort=_number(face.get("discomfort"), 0.0),
        fitting=suggested_tags(face),
    ).strip()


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
        self._lock = threading.Lock()

    def write(self, record: dict[str, Any]) -> None:
        if not self.enabled:
            return
        line = json.dumps({"ts": round(time.time(), 3), **record}, ensure_ascii=False, default=str) + "\n"
        try:
            with self._lock:  # requests run in parallel threads: rotate and append one at a time
                self.path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    if self.path.stat().st_size > self.max_bytes:
                        self.path.replace(self.path.with_name(self.path.name + ".1"))
                except FileNotFoundError:
                    pass
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(line)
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
