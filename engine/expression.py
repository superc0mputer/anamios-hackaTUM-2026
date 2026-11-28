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

# The 12 Unreal emotions (as director.EMOTIONS; kept here so this module has no LLM imports)
EMOTION_NAMES = (
    "neutral", "happy", "sad", "fear", "disgust", "anger", "surprise",
    "boredom", "confidence", "confusion", "excitement", "playfulness",
)
BASELINE_INTENSITY = 0.4  # the face for a reply without a usable marker: the case's mood, calm


def baseline_marker(case: dict[str, Any] | None) -> dict[str, Any]:
    """The face for a reply without a usable marker: the case's mood (neutral if none) at a calm intensity."""
    mood = str(((case or {}).get("personality") or {}).get("mood") or "neutral").strip().lower()
    return {"emotion": mood if mood in EMOTION_NAMES else "neutral", "intensity": BASELINE_INTENSITY}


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

# The actor's own face marker (<<emotion intensity>>, voice_turns.FaceMarker) also colours the voice:
# a clearly emotional turn whose reply does not start with a tag gets ONE of these, chosen by intensity
# (lower bound -> tag). The marker's face already shows the feeling, so an inserted tag sends no face cue.
MARKER_TAG_MIN_INTENSITY = 0.6
MARKER_TAGS: dict[str, tuple[tuple[float, str], ...]] = {
    "sad": ((0.0, "sighs"),),
    "fear": ((0.0, "inhales deeply"), (0.9, "gulps")),
    "anger": ((0.0, "exhales sharply"),),
    "disgust": ((0.0, "exhales sharply"),),
    "happy": ((0.0, "exhales"), (0.8, "chuckles")),  # relief, then real amusement
    "surprise": ((0.0, "short pause"),),
}


# How much of a feeling is left one student turn later (research report, "Emotion state": Verduyn &
# Lavrijsen 2015 durations). Irritation and surprise go fast, sadness lingers.
DECAY_PER_TURN = {
    "surprise": 0.3, "happy": 0.3, "confusion": 0.3, "excitement": 0.3, "playfulness": 0.3,
    "anger": 0.5, "disgust": 0.6, "fear": 0.6, "boredom": 0.7, "confidence": 0.7, "sad": 0.85,
}
CARRY_MIN = 0.25  # a carried feeling below this is gone: back to the case's mood
NEW_TRIGGER_RISE = 0.2  # a marker this much above the carried feeling (or a new emotion) is a new reaction


def carried_feeling(faces: list[dict[str, Any] | None], case: dict[str, Any] | None) -> dict[str, Any]:
    """The feeling the patient starts this turn with: the faces of their earlier replies (oldest first),
    each faded by one step per student turn since; the strongest one left, or the case's mood (calm).

    ``fading`` is True when it is a leftover of an earlier reaction, not the mood."""
    base = baseline_marker(case)
    best: dict[str, Any] | None = None
    for age, face in enumerate(reversed(faces), start=1):
        if not face or face.get("emotion") in (None, "neutral", base["emotion"]):
            continue
        try:
            level = float(face.get("intensity") or 0.0) * DECAY_PER_TURN.get(str(face["emotion"]), 0.5) ** age
        except (TypeError, ValueError):
            continue
        if level >= CARRY_MIN and (best is None or level > best["intensity"]):
            best = {"emotion": face["emotion"], "intensity": round(level, 2), "fading": True}
    return best or {**base, "fading": False}


def marker_tag(
    face: dict[str, Any] | None, carried: dict[str, Any] | None = None, previous_tags: tuple[str, ...] | list[str] = (),
    previous_face: dict[str, Any] | None = None,
) -> str | None:
    """The tag to start a reply with for the actor's face marker, or None (calm, neutral or unmapped).

    Only for a new reaction: none when the previous reply already showed the same emotion strongly, or when
    the feeling merely carries over (same emotion as the ``carried`` one and not clearly stronger), and never
    the tag the patient's previous reply already had.
    """
    if not face:
        return None
    try:
        intensity = float(face.get("intensity") or 0.0)
    except (TypeError, ValueError):
        return None
    steps = MARKER_TAGS.get(str(face.get("emotion") or ""))
    if not steps or intensity < MARKER_TAG_MIN_INTENSITY:
        return None
    if previous_face and previous_face.get("emotion") == face.get("emotion") and \
            float(previous_face.get("intensity") or 0.0) >= MARKER_TAG_MIN_INTENSITY:
        return None  # the same strong feeling as last turn: going on, not new
    if carried and carried.get("emotion") == face.get("emotion") and \
            intensity < float(carried.get("intensity") or 0.0) + NEW_TRIGGER_RISE:
        return None  # the same feeling going on, no new trigger
    tag = [tag for low, tag in steps if intensity >= low][-1]
    return None if tag in previous_tags else tag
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


# The director's face and body details that are not an emotion (tears, sweat, pallor, flushing): they go to
# Unreal with the turn's face, whatever set its emotion (the reply's marker or, as fallback, the case's mood)
BODY_FIELDS = ("crying", "signs")


def face_cue(tag: str, current: dict[str, Any] | None, case: dict[str, Any] | None) -> dict[str, Any] | None:
    """The ``emotion`` message for a spoken tag, given the face Unreal shows now; None = no change."""
    entry = AUDIO_TAGS.get(tag)
    if entry is None or entry.face is None:
        return None
    cue, current = entry.face, current or {}
    now_emotion = str(current.get("emotion") or "neutral")
    now_intensity = float(current["intensity"]) if current.get("intensity") is not None else 0.5
    if cue.emotion is None or now_emotion in cue.keep_if or (now_emotion == cue.emotion != "neutral"):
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
        **{k: current[k] for k in BODY_FIELDS if current.get(k) is not None},  # tears and skin stay as they are
        "cue": tag,
    }


# A marker at or above this intensity keeps its emotion for the rest of the turn.
STRONG_MARKER = 0.6


class TurnFace:
    """The face messages of one turn, in order: the turn's face first, then the tag cues.

    The turn's face is the actor's own marker (``actor()``, parsed from the first tokens of the
    reply, so it arrives before the voice). The director's face is the fallback when the marker is
    missing or broken (``actor_missing()``); when the marker came, the director only adds what the
    marker does not say (pain, breathing, and discomfort if the marker had none) in one update.

    ``tag()``, ``actor()`` and ``actor_missing()`` may be called from the thread that streams the
    reply; they only schedule work on the event loop, so the text is never delayed. A cue waits for
    the turn's face (at most ``DIRECTOR_WAIT`` seconds) so it never overwrites it. Results of an
    older turn (a newer request has started, e.g. a speculative turn was replaced) are dropped.
    """

    DIRECTOR_WAIT = 2.5
    BREATH_HOLD = 8.0  # seconds a cue's breathing (relief: slow_deep) lasts before the baseline returns

    def __init__(
        self, send: Callable[[dict[str, Any]], Any], current: Callable[[], dict[str, Any]],
        case: dict[str, Any] | None, *, is_current: Callable[[], bool], director_pending: bool,
        actor_pending: bool = False, loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        self._send, self._current, self.case = send, current, case
        self._is_current = is_current
        self._loop = loop or asyncio.get_running_loop()
        self._director_done = asyncio.Event()
        if not director_pending:
            self._director_done.set()
        self._face_ready = asyncio.Event()  # the turn's face is out (or will not come): cues may follow
        self._actor = "pending" if actor_pending else "missing"  # pending | sent | missing
        self._marker: dict[str, Any] | None = None
        self._direction: dict[str, Any] | None = None
        self._director_sent = False
        self._baseline = False  # the marker was missing: the case's mood stands in for it
        if not actor_pending and not director_pending:
            self._face_ready.set()
        self._chain: asyncio.Future | None = None
        self.sent: list[dict[str, Any]] = []

    @property
    def source(self) -> str:
        """Where this turn's face came from: "marker", "baseline", "director" or "none" (so far)."""
        if self._actor == "sent":
            return "baseline" if self._baseline else "marker"
        return "director" if self._director_sent else "none"

    async def director(self, direction: dict[str, Any] | None) -> None:
        """The director's face for this turn (None when it failed)."""
        try:
            self._direction = direction
            if direction is None:
                return
            if not self._is_current():
                log.info("dropped the director's face of an older turn")
                return
            if self._actor == "missing":
                await self._emit_director()
            elif self._actor == "sent":
                await self._emit_update()
            # pending: the marker's face takes the director's pain and breathing when it comes
        finally:
            self._director_done.set()
            if self._actor != "pending":
                self._face_ready.set()

    def actor(self, marker: dict[str, Any]) -> None:
        """The actor's face marker for this turn ({emotion, intensity, discomfort?}; any thread)."""
        self._loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._actor_face(marker)))

    def actor_missing(self) -> None:
        """The reply has no usable marker: the case's mood at a calm intensity is the turn's face; the
        director still adds pain, breathing and discomfort, never its emotion (any thread)."""
        self._loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._actor_gone()))

    async def _actor_face(self, marker: dict[str, Any]) -> None:
        if self._actor != "pending":
            return  # only the first marker counts
        self._actor, self._marker = "sent", dict(marker)
        try:
            if self._is_current():
                await self._emit(self._marker_message())
        finally:
            self._face_ready.set()

    async def _actor_gone(self) -> None:
        if self._actor != "pending":
            return
        self._baseline = True
        await self._actor_face(baseline_marker(self.case))

    def _marker_message(self) -> dict[str, Any]:
        marker, direction, current = self._marker or {}, self._direction or {}, self._current() or {}
        floor = case_floor(self.case)
        emotion = str(marker.get("emotion") or "neutral")
        intensity = float(marker.get("intensity") if marker.get("intensity") is not None else 0.5)
        discomfort = marker.get("discomfort")
        if discomfort is None:
            discomfort = direction.get("discomfort", current.get("discomfort"))
        pain = direction.get("pain", current.get("pain"))
        return {
            "type": "emotion", "emotion": emotion, "intensity": round(intensity, 2),
            "pain": round(max(floor["pain"], float(pain or 0.0)), 1),
            "discomfort": round(max(floor["discomfort"], min(1.0, float(discomfort or 0.0))), 2),
            "breathing": turn_breathing(emotion, intensity, self.case, requested=direction.get("breathing")),
            **{k: direction[k] for k in BODY_FIELDS if direction.get(k) is not None},
        }

    async def _emit_director(self) -> None:
        message = dict(self._direction or {})
        message["breathing"] = turn_breathing(
            str(message.get("emotion")), float(message.get("intensity") or 0.0), self.case,
            requested=message.get("breathing"),
        )
        self._director_sent = True
        await self._emit(message)

    async def _emit_update(self) -> None:
        """The director came after the marker's face: add its pain, breathing (and discomfort if the
        marker had none) to the face Unreal shows now, keeping the emotion."""
        current = self._current() or {}
        wanted = self._marker_message()
        update = {k: wanted[k] for k in ("pain", "breathing", *BODY_FIELDS) if k in wanted}
        cue = AUDIO_TAGS.get(str(current.get("cue") or ""))
        if cue is not None and cue.face is not None and cue.face.breathing:
            del update["breathing"]  # a cue's own breathing (relief) runs its course, then the baseline returns
        if (self._marker or {}).get("discomfort") is None:
            update["discomfort"] = wanted["discomfort"]
        if all(_same(current.get(k), v) for k, v in update.items()):
            return
        message = {k: v for k, v in current.items() if k != "cue"}
        message.update({"type": "emotion", **update})
        message.setdefault("emotion", wanted["emotion"])
        message.setdefault("intensity", wanted["intensity"])
        await self._emit(message)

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
            await asyncio.wait_for(self._face_ready.wait(), self.DIRECTOR_WAIT)
        except asyncio.TimeoutError:
            pass
        if not self._is_current():
            return
        message = face_cue(tag, self._current(), self.case)
        if message is None:
            return
        if self._marker is not None and float(self._marker.get("intensity") or 0) >= STRONG_MARKER:
            # A strong feeling from the actor's own marker holds for the whole turn: a tag may add
            # discomfort or breathing, but never swaps the emotion (e.g. fear 0.8 + [exhales] stays fear)
            shown = self._current() or {}
            message["emotion"] = shown.get("emotion", message["emotion"])
            message["intensity"] = shown.get("intensity", message["intensity"])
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


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 0.05
    return a == b
