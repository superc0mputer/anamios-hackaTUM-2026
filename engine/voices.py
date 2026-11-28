"""One ElevenLabs voice per patient: picked from the case's MetaHuman (character_id).

The voices are ElevenLabs premade voices, available on every account (also free ones).
There is no premade old woman's voice; Lily (mature, British) is the closest for Grace.
Cases without a character_id get the voice nearest in age for their gender.

The teacher page passes the voice to ElevenLabs as a per-conversation override
(``overrides.tts.voiceId`` / ``stability``), which the agent must allow (configure_agent.py).
"""

from __future__ import annotations

from typing import Any

# character_id -> (voice_id, voice name, gender, age the MetaHuman looks)
CHARACTER_VOICES: dict[str, tuple[str, str, str, int]] = {
    "woman-03": ("cgSgspJ2msm6clMCkdW9", "Jessica", "female", 28),  # Sunita: young, warm
    "woman-01": ("XrExE9yKIg1WjnnlVkGX", "Matilda", "female", 58),  # Lani: middle-aged
    "woman-02": ("pFZP5JQG7iQjIQuC4Bku", "Lily", "female", 76),     # Grace: the most mature female voice
    "man-03": ("bIHbv24MWmeRgasZH58o", "Will", "male", 25),         # Trey: young, relaxed
    "man-01": ("iP95p4xoKVk53GoZ742B", "Chris", "male", 50),        # Bruce: down-to-earth
    "man-02": ("pqHfZKP75CvOlQylNhV4", "Bill", "male", 72),         # Walter: old, wise
}
# Neither male nor female, or unknown: a neutral voice.
NEUTRAL_VOICE = ("SAz9YHcvj6GT2YYXdXww", "River")
DEFAULT_STABILITY = 0.35
# Lower stability = more emotional, more varied delivery (ElevenLabs: 0.30-0.50 is "emotional, dynamic").
# Emotional moods a little lower still; stoic moods steadier.
MOOD_STABILITY = {"fear": 0.3, "sad": 0.3, "anger": 0.3, "excitement": 0.3, "confidence": 0.45, "boredom": 0.45}


def _gender(value: Any) -> str | None:
    text = str(value or "").strip().lower()
    if text in ("male", "man", "m"):
        return "male"
    if text in ("female", "woman", "f"):
        return "female"
    return None


def _age(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def voice_for(character_id: str | None, gender: Any = None, age: Any = None, mood: str | None = None) -> dict[str, Any]:
    """``{"voice_id", "name", "stability", "source"}`` for a patient."""
    stability = MOOD_STABILITY.get(str(mood or "").lower(), DEFAULT_STABILITY)
    if character_id in CHARACTER_VOICES:
        voice_id, name, _, _ = CHARACTER_VOICES[character_id]
        return {"voice_id": voice_id, "name": name, "stability": stability, "source": character_id}
    sex = _gender(gender)
    if sex is None:
        return {"voice_id": NEUTRAL_VOICE[0], "name": NEUTRAL_VOICE[1], "stability": stability, "source": "neutral"}
    years = _age(age)
    candidates = [(cid, v) for cid, v in CHARACTER_VOICES.items() if v[2] == sex]
    cid, (voice_id, name, _, _) = min(candidates, key=lambda item: abs(item[1][3] - (years if years is not None else 50)))
    return {"voice_id": voice_id, "name": name, "stability": stability, "source": f"{sex}, nearest to {cid}"}


def voice_for_case(data: dict[str, Any]) -> dict[str, Any]:
    """The voice for a teacher-UI case (character_id, patient) or an engine case (demographics)."""
    if "schema_version" in data or "patient" in data:
        patient = data.get("patient") or {}
        mood = (data.get("personality") or {}).get("mood")
        return voice_for(data.get("character_id"), patient.get("gender"), patient.get("age"), mood)
    demo = data.get("demographics") or {}
    mood = (data.get("affect_profile") or {}).get("baseline_mood")
    return voice_for(None, demo.get("gender"), demo.get("age"), mood)
