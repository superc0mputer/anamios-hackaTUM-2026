"""Tests for the per-turn face director (no network, fake OpenAI client)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

ENGINE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_DIR))

from director import Director, case_floor, describe_case, parse_direction  # noqa: E402

CASE = json.loads((ENGINE_DIR.parent / "cases" / "case-106.json").read_text(encoding="utf-8"))


def test_parse_clamps_and_falls_back():
    d = parse_direction('{"emotion": "Fear", "intensity": 5, "pain": 12, "discomfort": -1}')
    assert d == {"type": "emotion", "emotion": "fear", "intensity": 2.0, "pain": 10.0, "discomfort": 0.0,
                 "crying": 0.0, "signs": {"sweaty": 0.0, "pale": 0.0, "flushed": 0.0}}
    assert parse_direction('{"emotion": "rage"}')["emotion"] == "neutral"
    assert parse_direction("not json") is None
    assert parse_direction("[1, 2]") is None


def test_crying_and_signs_with_the_case_signs_as_floor():
    case = {**CASE, "presentation": {"visible_signs": ["pale", "sweaty", "jaundice"]}}
    d = parse_direction('{"emotion": "sad", "crying": 3, "sweaty": 0.1, "flushed": 0.7}', case_floor(case))
    assert d["crying"] == 1.0
    assert d["signs"] == {"sweaty": 0.6, "pale": 0.6, "flushed": 0.7}  # case signs never below 0.6


def test_case_pain_and_discomfort_are_the_floor():
    case = {**CASE, "presentation": {"pain": 4, "discomfort": 0.3}}
    assert case_floor(case) == {"pain": 4.0, "discomfort": 0.3, "signs": {}}
    d = parse_direction('{"emotion": "neutral", "intensity": 0.4, "pain": 1, "discomfort": 0}', case_floor(case))
    assert d["pain"] == 4.0 and d["discomfort"] == 0.3


def test_describe_case_has_what_the_face_needs():
    text = describe_case({**CASE, "presentation": {"pain": 4}})
    assert "Jonas Weber" in text and CASE["diagnosis"] in text and '"pain": 4' in text


class FakeCompletions:
    def __init__(self, content):
        self.content = content
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.content, Exception):
            raise self.content
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.content))])


def make(content):
    completions = FakeCompletions(content)
    return Director(client=SimpleNamespace(chat=SimpleNamespace(completions=completions)), model="test"), completions


def test_direct_sends_case_and_recent_turns():
    director, completions = make('{"emotion": "sad", "intensity": 0.5, "pain": 2, "discomfort": 0.6}')
    history = [
        {"role": "system", "content": "ignored"},
        {"role": "user", "content": "How much do you drink?"},
    ]
    d = director.direct(CASE, history)
    assert d["emotion"] == "sad" and d["discomfort"] == 0.6
    sent = completions.calls[0]
    assert sent["response_format"] == {"type": "json_object"}
    prompt = sent["messages"][1]["content"]
    assert "Student: How much do you drink?" in prompt and "ignored" not in prompt


def test_direct_never_raises():
    director, _ = make(RuntimeError("network down"))
    assert director.direct(CASE, [{"role": "user", "content": "Hi"}]) is None
    director, _ = make("{}")
    assert director.direct(CASE, []) is None  # nothing to react to


def test_enabled_switch(monkeypatch):
    monkeypatch.setenv("DIRECTOR", "off")
    assert not Director.enabled()
    monkeypatch.delenv("DIRECTOR")
    assert Director.enabled()


def test_breathing_defaults_to_the_case_and_only_valid_values():
    from director import case_breathing

    case = {**CASE, "presentation": {"breathing": "laboured"}}
    assert case_breathing(case) == "laboured" and case_breathing({"presentation": {"breathing": 30}}) == "fast_shallow"
    assert case_breathing({"case_id": "x"}) is None
    d = parse_direction('{"emotion": "fear", "breathing": "panting"}', None, case_breathing(case))
    assert d["breathing"] == "laboured"
    d = parse_direction('{"emotion": "fear", "breathing": "fast_shallow"}', None, "normal")
    assert d["breathing"] == "fast_shallow"
    assert "breathing" not in parse_direction('{"emotion": "fear"}')


def test_instructions_have_the_face_recipes():
    from director import INSTRUCTIONS

    assert "embarrassment = happy 0.2-0.4" in INSTRUCTIONS and "never an emotion" in INSTRUCTIONS
    assert "fast_shallow" in INSTRUCTIONS
