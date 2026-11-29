"""Tests for the debrief (engine/debrief.py) and its /debrief route, with a fake OpenAI client."""

from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

ENGINE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_DIR))
os.environ["VOICE_SERVER_NO_AUTOLOAD"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from debrief import PARTS, DebriefError, case_facts, clean_transcript, grade_conversation, grade_part  # noqa: E402
from voice_server import PatientSession, create_app  # noqa: E402

CASE = json.loads((ENGINE_DIR.parent / "cases" / "case-103.json").read_text(encoding="utf-8"))
TRANSCRIPT = [
    {"role": "student", "text": "Hello, what brings you in?"},
    {"role": "patient", "text": "I'm tired all the time. Maybe I need a blood test."},
    {"role": "student", "text": "Any allergies?"},
    {"role": "patient", "text": "None that I know of."},
]


@pytest.fixture(autouse=True)
def _no_engine_key(monkeypatch):
    monkeypatch.setenv("ENGINE_API_KEY", "")


class FakeCompletions:
    """Answers each part with its own reply, chosen by the structured-output schema's name."""

    def __init__(self, replies: dict):
        self.replies = replies
        self.calls: list[dict] = []
        self.lock = threading.Lock()

    def create(self, **kwargs):
        with self.lock:
            self.calls.append(kwargs)
        part = kwargs["response_format"]["json_schema"]["name"].removeprefix("debrief_")
        message = SimpleNamespace(content=json.dumps(self.replies[part]))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def fake_client(replies: dict | None = None):
    completions = FakeCompletions(replies or model_replies())
    return SimpleNamespace(chat=SimpleNamespace(completions=completions)), completions


def model_replies() -> dict:
    return {
        "diagnosis": {"verdict": "partly", "note": "Close.", "clues": ["symptoms-002", "not-a-fact", "symptoms-002"]},
        "history": {"facts": [
            {"id": "symptoms-001", "found": "yes", "turn": 1, "missing": "x", "how_to_ask": "x"},
            {"id": "symptoms-004", "found": "partly", "turn": 1, "missing": "Appetite.", "how_to_ask": "And your appetite?"},
            {"id": "allergies-001", "found": "yes", "turn": 3, "missing": "", "how_to_ask": ""},
            {"id": "secrets-001", "found": "no", "turn": 3, "missing": "x", "how_to_ask": "Have you had thoughts that life isn't worth living?"},
            {"id": "lifestyle-001", "found": "maybe", "turn": 1, "missing": "", "how_to_ask": ""},
            {"id": "not-a-fact", "found": "yes", "turn": 1, "missing": "", "how_to_ask": ""},
        ]},
        "talk": {
            "communication": [
                {"key": "structure", "score": 3, "turn": 0, "reason": "ok"},
                {"key": "patient_centred", "score": 9, "turn": 99, "reason": "too high, bad turn"},
                {"key": "focused_questions", "score": 2, "turn": 1, "reason": "a patient turn"},
                {"key": "emotions", "score": 1, "turn": None, "reason": "none"},
            ],
            "annotations": [
                {"turn": 2, "kind": "improve", "quote": "any allergies?", "note": "Abrupt.", "better": "Do you have allergies?"},
                {"turn": 0, "kind": "strength", "quote": "what brings you in", "note": "Open start.", "better": "x"},
                {"turn": 1, "kind": "improve", "quote": "tired", "note": "a patient turn", "better": ""},
                {"turn": 2, "kind": "harmful", "quote": "not in the text", "note": "No quote.", "better": "y"},
                {"turn": 2, "kind": "jargon", "quote": "Any", "note": "not a kind any more", "better": ""},
                {"turn": 42, "kind": "improve", "quote": "x", "note": "out of range", "better": ""},
            ],
        },
        "coach": {"next_time": [
            {"action": "Ask about smoking", "why": "Missed.", "done_when": "You asked.",
             "covers": ["lifestyle-001", "not-a-fact", "lifestyle-001"], "area": "focused_questions"},
            {"action": "Open softly", "why": "Abrupt.", "done_when": "You said hello.",
             "covers": [], "area": "charm"},
            {"action": "", "why": "no action", "done_when": "", "covers": [], "area": None},
        ]},
    }


def test_case_facts_use_the_evaluation_ids():
    facts = case_facts(CASE)
    assert len(facts) == 18
    assert facts[0]["id"] == "symptoms-001"
    assert {f["category"] for f in facts} >= {"symptoms", "secrets"}


def test_engine_format_cases_have_facts_too():
    data = json.loads((ENGINE_DIR / "data" / "mock_gerhard_mueller.json").read_text(encoding="utf-8"))
    ids = [f["id"] for f in case_facts(data)]
    assert "spontaneous-001" in ids and "gated_secrets-001" in ids


def test_clean_transcript_maps_roles_and_drops_empty_turns():
    turns = clean_transcript([{"role": "user", "text": " hi "}, {"role": "agent", "text": ""}, {"role": "x", "text": "?"}, "bad"])
    assert turns == [{"role": "student", "text": "hi", "t": None}]


def test_history_ticks_every_fact_of_the_case():
    client, completions = fake_client()
    result = grade_part("history", CASE, TRANSCRIPT, client=client, model="test-model")
    assert result["part"] == "history" and len(result["transcript"]) == 4
    by_id = {f["id"]: f for f in result["facts"]}
    assert len(result["facts"]) == 18 and "not-a-fact" not in by_id
    assert by_id["symptoms-001"] == {**by_id["symptoms-001"], "found": "yes", "turn": 1, "missing": "", "how_to_ask": ""}
    assert by_id["symptoms-004"]["found"] == "partly" and by_id["symptoms-004"]["missing"] == "Appetite."
    assert by_id["symptoms-002"]["found"] == "no"  # missing from the reply counts as missed
    assert by_id["lifestyle-001"]["found"] == "no"  # not yes, partly or no
    assert by_id["secrets-001"]["turn"] is None and by_id["secrets-001"]["missing"] == ""
    assert by_id["secrets-001"]["how_to_ask"] == "Have you had thoughts that life isn't worth living?"
    # Structured output with the case's fact ids as the only allowed ids, one call
    (request,) = completions.calls
    schema = request["response_format"]["json_schema"]["schema"]
    assert "secrets-004" in schema["properties"]["facts"]["items"]["properties"]["id"]["enum"]
    assert "two or three glasses of wine" in request["messages"][0]["content"]


def test_talk_keeps_notes_on_the_students_own_words():
    client, _ = fake_client()
    result = grade_part("talk", CASE, TRANSCRIPT, client=client)
    scores = {c["key"]: c for c in result["communication"]}
    assert scores["patient_centred"]["score"] == 5 and scores["patient_centred"]["turn"] is None
    assert scores["focused_questions"]["turn"] is None  # a patient turn
    notes = result["annotations"]
    assert [(a["turn"], a["kind"]) for a in notes] == [(0, "strength"), (2, "improve"), (2, "harmful")]
    assert notes[0]["better"] == ""  # none for a strength
    assert notes[1]["quote"] == "Any allergies?"  # as it stands in the transcript
    assert notes[2]["quote"] == ""  # not in the text: the page puts the number at the end of the turn


def test_diagnosis_verdict_and_the_findings_behind_it():
    client, _ = fake_client()
    result = grade_part("diagnosis", CASE, TRANSCRIPT, client=client)
    assert result["diagnosis"]["verdict"] == "partly" and result["diagnosis"]["note"] == "Close."
    assert [c["id"] for c in result["diagnosis"]["clues"]] == ["symptoms-002"]
    assert result["diagnosis"]["clues"][0]["text"].startswith("She wakes around four")
    assert result["case"]["diagnosis"] == CASE["diagnosis"]


def test_unknown_diagnosis_verdict_counts_as_none():
    replies = {**model_replies(), "diagnosis": {"verdict": "maybe", "note": "", "clues": []}}
    client, _ = fake_client(replies)
    assert grade_part("diagnosis", CASE, TRANSCRIPT, client=client)["diagnosis"]["verdict"] == "none"


def test_coach_is_an_action_plan():
    client, _ = fake_client()
    result = grade_part("coach", CASE, TRANSCRIPT, client=client)
    assert [n["action"] for n in result["next_time"]] == ["Ask about smoking", "Open softly"]
    assert result["next_time"][0]["covers"] == ["lifestyle-001"]
    assert [n["area"] for n in result["next_time"]] == ["focused_questions", None]
    assert "try_saying" not in result["next_time"][0]


def test_whole_debrief_asks_for_the_four_parts_together():
    client, completions = fake_client()
    result = grade_conversation(CASE, TRANSCRIPT, client=client)
    assert len(completions.calls) == 4
    assert result["parts"] == list(PARTS)
    assert {"diagnosis", "facts", "communication", "annotations", "next_time"} <= set(result)


def test_no_student_turns_is_an_error():
    client, _ = fake_client()
    with pytest.raises(DebriefError):
        grade_part("talk", CASE, [{"role": "patient", "text": "Hello?"}], client=client)


def test_unknown_part_is_an_error():
    client, _ = fake_client()
    with pytest.raises(DebriefError):
        grade_part("everything", CASE, TRANSCRIPT, client=client)


def test_submitted_diagnosis_goes_into_the_prompt():
    client, completions = fake_client()
    grade_part("diagnosis", CASE, TRANSCRIPT, {"diagnosis": "Burnout"}, client=client)
    assert "- Diagnosis: Burnout" in completions.calls[0]["messages"][0]["content"]


@pytest.mark.parametrize("body", [{"case_id": "case-103"}, {"case": CASE}])
def test_debrief_route_grades_one_part(body):
    client, _ = fake_client()
    app = create_app(PatientSession(), load_case=False)
    app.state.debrief_client = client
    response = TestClient(app).post("/debrief", json={**body, "part": "history", "transcript": TRANSCRIPT})
    assert response.status_code == 200
    assert len(response.json()["facts"]) == 18


def test_debrief_route_without_a_part_grades_everything():
    client, _ = fake_client()
    app = create_app(PatientSession(), load_case=False)
    app.state.debrief_client = client
    response = TestClient(app).post("/debrief", json={"case_id": "case-103", "transcript": TRANSCRIPT})
    assert response.status_code == 200 and response.json()["parts"] == list(PARTS)
    assert TestClient(app).post("/debrief", json={"case_id": "case-103", "part": "x", "transcript": TRANSCRIPT}).status_code == 400


def test_debrief_route_is_closed_to_the_tunnel():
    app = create_app(PatientSession(), load_case=False)
    response = TestClient(app).post("/debrief", json={"case_id": "case-103", "transcript": TRANSCRIPT},
                                    headers={"cf-ray": "1"})
    assert response.status_code == 403
