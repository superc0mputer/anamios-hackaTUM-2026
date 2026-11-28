"""Tests for voices.py: one ElevenLabs voice per patient (no network)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ENGINE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_DIR))

from voices import CHARACTER_VOICES, voice_for, voice_for_case  # noqa: E402


@pytest.mark.parametrize("character_id, name", [
    ("woman-03", "Jessica"), ("woman-01", "Matilda"), ("woman-02", "Lily"),
    ("man-03", "Will"), ("man-01", "Chris"), ("man-02", "Bill"),
])
def test_voice_per_character(character_id, name):
    assert voice_for(character_id)["name"] == name


def test_voice_fallback_by_gender_and_age():
    assert voice_for(None, "male", 80)["name"] == "Bill"
    assert voice_for(None, "female", 30)["name"] == "Jessica"
    assert voice_for(None, "Female", 60)["name"] == "Matilda"
    assert voice_for(None, "diverse", 40)["name"] == "River"
    assert voice_for("unknown-id", "male", None)["name"] == "Chris"  # no age: middle-aged


def test_voice_for_cases_on_disk():
    case = json.loads((ENGINE_DIR / "tests" / "fixtures" / "case-102.json").read_text(encoding="utf-8"))
    voice = voice_for_case(case)
    assert voice["voice_id"] == CHARACTER_VOICES["woman-02"][0] and voice["stability"] == 0.3  # mood fear
    engine_case = json.loads((ENGINE_DIR / "data" / "mock_gerhard_mueller.json").read_text(encoding="utf-8"))
    assert voice_for_case(engine_case)["name"] == "Chris"  # male, 58
