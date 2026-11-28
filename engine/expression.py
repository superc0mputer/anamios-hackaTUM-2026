"""One vocabulary for the patient's voice and face.

``AUDIO_TAGS`` is the only table: what each ElevenLabs audio tag is for (taught to the patient
model by the voice addendum, voice_turns.py) and the face cue Unreal gets when the tag is spoken.
``TurnFace`` sends a turn's face messages in order (the director's face, then one cue per tag)
without ever delaying the text stream. Breathing rides along in every ``emotion`` message.

Breathing (Unreal ``SetBreathing``): ``normal``, ``fast_shallow``, ``laboured``, ``slow_deep`` or
breaths per minute (4-60). The case's ``presentation.breathing`` is the baseline. A patient whose
illness affects breathing (fast_shallow, laboured, or more than 20 per minute) never breathes
calmer than that baseline: laboured stays laboured.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Callable

log = logging.getLogger("expression")


@dataclass(frozen=True)
class FaceCue:
    """How the face reacts when a tag is spoken. ``emotion=None`` keeps the current emotion."""

    emotion: str | None = None
    intensity: float | None = None
    discomfort: float | None = None  # raised to at least this
    breathing: str | None = None  # for a few seconds, then back to the baseline
    keep_if: tuple[str, ...] = ()  # current emotions that already fit the tag: keep them


@dataclass(frozen=True)
class AudioTag:
    use: str  # when to use it (the voice addendum shows this to the patient model)
    face: FaceCue | None  # None: no face change
    fits: tuple[str, ...]  # faces (director emotions) this tag suits: the addendum suggests it then


# The ElevenLabs v4 tags that describe a sound, all from the ElevenLabs docs (TTS best practices,
# "Prompting Eleven v4" and the "Enhance" prompt's non-verbal tags). Anything else is removed.
# Face cues follow the research report's state table ("One performance object drives voice, face
# and debrief"): irritation = a sigh then a curt reply, relief = one exhale then slow, deep breaths,
# shame = quieter with eyes down, joking while scared = a thin laugh.
AUDIO_TAGS: dict[str, AudioTag] = {
    "sighs": AudioTag(
        "resignation, tiredness, frustration or relief",
        FaceCue("sad", 0.4, keep_if=("sad", "anger", "boredom", "disgust")),
        ("neutral", "sad", "anger", "boredom", "disgust"),
    ),
    "exhales": AudioTag(
        "relief, or letting out tension", FaceCue("neutral", 0.3, breathing="slow_deep"), ("sad", "neutral"),
    ),
    "exhales sharply": AudioTag("a stab of pain, or sudden irritation", None, ("anger", "disgust")),
    "inhales deeply": AudioTag(
        "gathering yourself before something hard to say", FaceCue(None, discomfort=0.4),
        ("fear", "surprise", "excitement"),
    ),
    "short pause": AudioTag(
        "a moment of hesitation or searching for a word", None, ("neutral", "fear", "surprise", "confusion"),
    ),
    "clears throat": AudioTag("awkwardness before an embarrassing topic", None, ("confusion",)),
    "gulps": AudioTag("nervousness or fear", FaceCue("fear", 0.4, keep_if=("fear",)), ("fear",)),
    "chuckles": AudioTag(
        "light, slightly awkward or nervous amusement", FaceCue("happy", 0.3), ("happy", "confidence", "playfulness"),
    ),
    "laughs": AudioTag(
        "real amusement, or a thin laugh when joking about something scary", FaceCue("happy", 0.4),
        ("happy", "excitement", "playfulness"),
    ),
    "whispers": AudioTag("something private or shameful, said quietly", FaceCue(None, discomfort=0.7), ("sad",)),
    "crying": AudioTag("only at a big emotional moment, when you are very sad", FaceCue("sad", 1.0), ("sad",)),
}
# With real pain (5 or more) these fit whatever the face shows.
PAIN_TAGS = ("exhales sharply", "inhales deeply", "sighs")
CRYING_MIN_INTENSITY = 1.0


def fitting_tags(face: dict[str, Any] | None) -> list[str]:
    """The tags the voice addendum suggests for the face Unreal shows now."""
    face = face or {}
    if float(face.get("pain") or 0.0) >= 5:
        return list(PAIN_TAGS)
    emotion = str(face.get("emotion") or "neutral")
    tags = [tag for tag, entry in AUDIO_TAGS.items() if emotion in entry.fits]
    if float(face.get("intensity") or 0.0) < CRYING_MIN_INTENSITY and "crying" in tags:
        tags.remove("crying")  # crying only at a strong moment
    return tags or [tag for tag, entry in AUDIO_TAGS.items() if "neutral" in entry.fits]

BREATHING_PATTERNS = ("normal", "fast_shallow", "laboured", "slow_deep")
# How much the breathing shows illness or arousal; a baseline of 2 or more is the floor.
_SEVERITY = {"slow_deep": 0, "normal": 1, "fast_shallow": 2, "laboured": 3}
FEAR_FAST_BREATHING = 0.7  # fear at or above this intensity: fast, shallow breathing


def valid_breathing(value: Any) -> str | float | None:
    """A breathing value Unreal accepts, or None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if 4 <= value <= 60 else None
    if isinstance(value, str):
        name = value.strip().lower()
        if name == "labored":
            name = "laboured"
        return name if name in BREATHING_PATTERNS else None
    return None


def _severity(value: str | float) -> int:
    if isinstance(value, float):
        return 0 if value <= 10 else 1 if value <= 20 else 2
    return _SEVERITY[value]


def case_breathing(case: dict[str, Any] | None) -> str | float:
    """The case's own breathing (teacher cases: presentation.breathing), normal if none."""
    presentation = (case or {}).get("presentation") or {}
    return valid_breathing(presentation.get("breathing")) or "normal"


def breathing_with_floor(requested: Any, baseline: str | float) -> str | float:
    """``requested``, but never calmer than a baseline that shows illness (laboured stays laboured)."""
    value = valid_breathing(requested) or baseline
    if _severity(baseline) >= 2 and _severity(value) <= _severity(baseline):
        return baseline
    return value


def turn_breathing(
    emotion: str, intensity: float, case: dict[str, Any] | None, requested: Any = None,
) -> str | float:
    """Breathing for the director's face of a turn.

    ``requested`` is the director's own choice (panic = fast_shallow, calm relief = slow_deep), the
    case's baseline if it gives none. Strong fear breathes at least fast and shallow, and the
    baseline floor always holds.
    """
    baseline = case_breathing(case)
    value = valid_breathing(requested) or baseline
    if emotion == "fear" and intensity >= FEAR_FAST_BREATHING and _severity(value) < _severity("fast_shallow"):
        value = "fast_shallow"
    return breathing_with_floor(value, baseline)


def case_floor(case: dict[str, Any] | None) -> dict[str, float]:
    presentation = (case or {}).get("presentation") or {}
    out = {}
    for key, high in (("pain", 10.0), ("discomfort", 1.0)):
        try:
            out[key] = max(0.0, min(high, float(presentation.get(key) or 0.0)))
        except (TypeError, ValueError):
            out[key] = 0.0
    return out


def face_cue(tag: str, current: dict[str, Any] | None, case: dict[str, Any] | None) -> dict[str, Any] | None:
    """The ``emotion`` message for a spoken tag, given the face Unreal shows now; None = no change."""
    entry = AUDIO_TAGS.get(tag)
    if entry is None or entry.face is None:
        return None
    cue, current = entry.face, current or {}
    now_emotion = str(current.get("emotion") or "neutral")
    now_intensity = float(current["intensity"]) if current.get("intensity") is not None else 0.5
    if cue.emotion is None or now_emotion in cue.keep_if:
        emotion, intensity = now_emotion, max(now_intensity, cue.intensity or 0.0)
    else:
        emotion, intensity = cue.emotion, float(cue.intensity if cue.intensity is not None else now_intensity)
    floor = case_floor(case)
    discomfort = max(floor["discomfort"], float(current.get("discomfort") or 0.0), cue.discomfort or 0.0)
    baseline = case_breathing(case)
    breathing = breathing_with_floor(cue.breathing or current.get("breathing") or baseline, baseline)
    return {
        "type": "emotion", "emotion": emotion, "intensity": round(intensity, 2),
        "pain": round(max(floor["pain"], float(current.get("pain") or 0.0)), 1),
        "discomfort": round(min(1.0, discomfort), 2),
        "breathing": breathing,
        "cue": tag,
    }


class TurnFace:
    """The face messages of one turn, in order: the director's face first, then the tag cues.

    ``tag()`` may be called from the thread that streams the reply; it only schedules work on the
    event loop, so the text is never delayed. A cue waits for the director's face (at most
    ``DIRECTOR_WAIT`` seconds) so the turn's face never overwrites it. Results of an older turn
    (a newer request has started, e.g. a speculative turn was replaced) are dropped.
    """

    DIRECTOR_WAIT = 2.5
    BREATH_HOLD = 8.0  # seconds a cue's breathing (relief: slow_deep) lasts before the baseline returns

    def __init__(
        self, send: Callable[[dict[str, Any]], Any], current: Callable[[], dict[str, Any]],
        case: dict[str, Any] | None, *, is_current: Callable[[], bool], director_pending: bool,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        self._send, self._current, self.case = send, current, case
        self._is_current = is_current
        self._loop = loop or asyncio.get_running_loop()
        self._director_done = asyncio.Event()
        if not director_pending:
            self._director_done.set()
        self._chain: asyncio.Future | None = None
        self.sent: list[dict[str, Any]] = []

    async def director(self, direction: dict[str, Any] | None) -> None:
        """The director's face for this turn (None when it failed), with the turn's breathing."""
        try:
            if direction is not None and self._is_current():
                message = dict(direction)
                message["breathing"] = turn_breathing(
                    str(message.get("emotion")), float(message.get("intensity") or 0.0), self.case,
                    requested=message.get("breathing"),
                )
                await self._emit(message)
            elif direction is not None:
                log.info("dropped the director's face of an older turn")
        finally:
            self._director_done.set()

    def tag(self, tag: str) -> None:
        """A tag passed the spoken-text filter (any thread)."""
        self._loop.call_soon_threadsafe(self._schedule, tag)

    def _schedule(self, tag: str) -> None:
        previous = self._chain
        self._chain = asyncio.ensure_future(self._cue(tag, previous))

    async def _cue(self, tag: str, previous: asyncio.Future | None) -> None:
        if previous is not None:
            await asyncio.shield(previous)  # keep the cues in the order of the text
        try:
            await asyncio.wait_for(self._director_done.wait(), self.DIRECTOR_WAIT)
        except asyncio.TimeoutError:
            pass
        if not self._is_current():
            return
        message = face_cue(tag, self._current(), self.case)
        if message is None:
            return
        stored = await self._emit(message)
        cue = AUDIO_TAGS[tag].face
        if cue is not None and cue.breathing and message["breathing"] != case_breathing(self.case):
            # only the tag's own breathing is brief (relief); the director's lasts the turn
            asyncio.ensure_future(self._restore_breathing(stored))

    async def _restore_breathing(self, stored: dict[str, Any] | None) -> None:
        await asyncio.sleep(self.BREATH_HOLD)
        if stored is None or self._current() is not stored or not self._is_current():
            return  # a newer face message (or turn) carries its own breathing
        message = {k: v for k, v in stored.items() if k != "cue"}
        message["breathing"] = case_breathing(self.case)
        await self._emit(message)

    async def _emit(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """Send through the hub; returns the message as the hub stored it."""
        self.sent.append(message)
        return await self._send(message)

    async def drain(self) -> None:
        """Wait for scheduled cues (tests and tools)."""
        await asyncio.sleep(0)
        if self._chain is not None:
            await self._chain
