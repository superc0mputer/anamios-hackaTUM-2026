"""Tests for the ElevenLabs custom-LLM voice server (no network, fake OpenAI client)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ENGINE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_DIR))
os.environ["VOICE_SERVER_NO_AUTOLOAD"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from llm_client import ChatActorClient  # noqa: E402
from voice_server import PatientSession, create_app  # noqa: E402

CASE = ENGINE_DIR / "data" / "mock_gerhard_mueller.json"


@pytest.fixture(autouse=True)
def _no_engine_key(monkeypatch):
    # load_dotenv() may pick up a developer's .env (it never overrides an existing
    # variable), so pin an empty key: tests start without auth.
    monkeypatch.setenv("ENGINE_API_KEY", "")
    # No real director calls in tests (tests that need one pass a fake).
    monkeypatch.setenv("DIRECTOR", "off")
    monkeypatch.setenv("TURN_LOG", "off")  # tests that check the log pass a folder


class FakeCompletions:
    def __init__(self, pieces: list[str]):
        self.pieces = pieces
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        assert kwargs["stream"] is True
        return iter(
            SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=p))]) for p in self.pieces
        )


def make_client(pieces=("Well... ", "it's my chest."), director=None, log_folder=None, case=CASE):
    completions = FakeCompletions(list(pieces))
    fake = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    session = PatientSession(
        client_factory=lambda prompt: ChatActorClient(prompt, client=fake, model="test-model"), director=director,
    )
    session.log_folder = log_folder
    session.load(case)
    return TestClient(create_app(session, load_case=False)), completions


def history():
    return [
        {"role": "system", "content": "ElevenLabs system prompt that must be ignored"},
        {"role": "user", "content": "Hello, what brings you in today?"},
    ]


def test_streaming_sse_format_and_system_prompt():
    client, completions = make_client()
    r = client.post("/v1/chat/completions", json={"model": "x", "stream": True, "messages": history()})
    assert r.status_code == 200
    lines = [l for l in r.text.splitlines() if l.startswith("data: ")]
    assert lines[-1] == "data: [DONE]"
    chunks = [json.loads(l[6:]) for l in lines[:-1]]
    assert chunks[0]["choices"][0]["delta"] == {"role": "assistant"}
    text = "".join(c["choices"][0]["delta"].get("content", "") for c in chunks)
    assert text == "Well... it's my chest."
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
    sent = completions.calls[0]["messages"]
    assert sent[0]["role"] == "system" and "ElevenLabs system prompt" not in sent[0]["content"]
    assert [m["role"] for m in sent] == ["system", "user"]


def test_non_streaming():
    client, _ = make_client()
    r = client.post("/v1/chat/completions", json={"messages": history()})
    assert r.json()["choices"][0]["message"]["content"] == "Well... it's my chest."


def test_auth_and_tunnel_guard(monkeypatch):
    client, _ = make_client()
    monkeypatch.setenv("ENGINE_API_KEY", "secret")
    assert client.post("/v1/chat/completions", json={"messages": history()}).status_code == 401
    ok = client.post("/v1/chat/completions", json={"messages": history()}, headers={"Authorization": "Bearer secret"})
    assert ok.status_code == 200
    # Through the tunnel only the public routes are reachable.
    assert client.get("/prompt", headers={"cf-ray": "x"}).status_code == 403
    assert client.get("/health", headers={"cf-ray": "x"}).status_code == 200
    assert client.get("/prompt").status_code == 200


@pytest.mark.parametrize("pieces", [()])
def test_empty_reply_is_not_a_crash(pieces):
    client, _ = make_client(pieces)
    r = client.post("/v1/chat/completions", json={"stream": True, "messages": history()})
    assert r.status_code == 200 and r.text.rstrip().endswith("data: [DONE]")


def test_load_teacher_case_and_list(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_AGENT_ID", "agent_test")
    client, completions = make_client()
    listed = client.get("/cases").json()
    assert any(c["case_id"] == "case-001" for c in listed["cases"])

    r = client.post("/case", json={"case_id": "case-001"})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Martin Keller"
    assert r.json()["talk_url"].endswith("agent_id=agent_test")
    assert client.get("/health").json()["case_id"] == "case-001"

    client.post("/v1/chat/completions", json={"messages": history()})
    assert "Martin Keller" in completions.calls[-1]["messages"][0]["content"]

    assert client.post("/case", json={"case_id": "nope"}).status_code == 404
    # Loading cases is local only, never through the public tunnel.
    assert client.post("/case", json={"case_id": "case-001"}, headers={"cf-ray": "x"}).status_code == 403


def test_stage_relays_audio_and_emotion_to_unreal():
    client, _ = make_client()
    with client.websocket_connect("/ws/unreal") as unreal:
        assert json.loads(unreal.receive_text()) == {"type": "emotion", "emotion": "neutral", "intensity": 0.6}
        with client.websocket_connect("/ws/stage") as stage:
            assert json.loads(stage.receive_text()) == {"type": "status", "unreal": 1}
            stage.send_text(json.dumps({"type": "audio", "sample_rate": 16000, "pcm_b64": "AAABAA=="}))
            assert json.loads(unreal.receive_text()) == {"type": "audio", "sample_rate": 16000, "pcm_b64": "AAABAA=="}
            stage.send_text(json.dumps({"type": "emotion", "emotion": "furious", "intensity": 3}))
            assert json.loads(unreal.receive_text()) == {"type": "emotion", "emotion": "neutral", "intensity": 2.0}
            stage.send_text(json.dumps({"type": "emotion", "emotion": "confusion", "intensity": 0.5}))
            assert json.loads(unreal.receive_text())["emotion"] == "confusion"
            stage.send_text(json.dumps({"type": "state", "state": "listening"}))
            assert json.loads(unreal.receive_text()) == {"type": "state", "state": "listening"}
            stage.send_text(json.dumps({"type": "interrupt"}))
            assert json.loads(unreal.receive_text()) == {"type": "interrupt"}
        # Loading a teacher case sends who the patient is and how they look, then the mood.
        case = json.loads((ENGINE_DIR.parent / "cases" / "case-001.json").read_text(encoding="utf-8"))
        case["personality"]["mood"] = "sad"
        case["presentation"] = {"pain": 4, "breathing": "fast_shallow", "visible_signs": ["pale", "sweaty"]}
        assert client.post("/case", json={"case": case}).json()["mood"] == "sad"
        look = json.loads(unreal.receive_text())
        assert look["type"] == "case"
        assert look["case"]["character_id"] == "man-01" and look["case"]["patient"]["age"] == 58
        assert look["case"]["presentation"]["visible_signs"] == ["pale", "sweaty"]
        # Unreal gets the look only: never the diagnosis, the facts or the secrets
        assert "diagnosis" not in look["case"] and "secrets" not in look["case"] and "symptoms" not in look["case"]
        assert "life_story" not in look["case"]["patient"]
        assert json.loads(unreal.receive_text())["emotion"] == "sad"
        # A student turn makes the patient think until the voice arrives
        client.post("/v1/chat/completions", json={"messages": history()})
        assert json.loads(unreal.receive_text()) == {"type": "state", "state": "thinking"}

    # A patient window that connects later still gets the loaded case first
    with client.websocket_connect("/ws/unreal") as late:
        assert json.loads(late.receive_text())["type"] == "case"
        assert json.loads(late.receive_text())["emotion"] == "sad"


class FakeDirector:
    def __init__(self):
        self.calls = []

    def direct(self, case, history):
        self.calls.append((case, history))
        return {"type": "emotion", "emotion": "fear", "intensity": 0.7, "pain": 5.0, "discomfort": 0.4}


def test_director_sets_the_face_per_turn():
    director = FakeDirector()
    client, _ = make_client(director=director)
    with client.websocket_connect("/ws/unreal") as unreal:
        unreal.receive_text()  # starting emotion
        client.post("/v1/chat/completions", json={"messages": history()})
        assert json.loads(unreal.receive_text()) == {"type": "state", "state": "thinking"}
        assert json.loads(unreal.receive_text()) == {
            "type": "emotion", "emotion": "fear", "intensity": 0.7, "pain": 5.0, "discomfort": 0.4,
        }
    case, turns = director.calls[0]
    assert case["case_id"] and turns[-1]["content"] == "Hello, what brings you in today?"


def test_websockets_closed_through_tunnel():
    from starlette.websockets import WebSocketDisconnect

    client, _ = make_client()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/unreal", headers={"cf-ray": "x"}) as ws:
            ws.receive_text()


GOOD = {
    "question_type": "open", "explores": True, "empathy": True, "explains_purpose": False, "jargon": [],
    "tone": "warm", "secret_topics": ["secrets-001"], "off_role": False,
}


class AppraisingDirector:
    """Fake director with the v2 API: face + appraisal in one call."""

    def __init__(self):
        self.calls = []

    def perform(self, case, history, secrets=()):
        self.calls.append(history[-1]["content"])
        face = {"type": "emotion", "emotion": "sad", "intensity": 0.5, "pain": 1.0, "discomfort": 0.3}
        return {"face": face, "appraisal": GOOD, "latency_ms": 5}


TEACHER_CASE = ENGINE_DIR.parent / "cases" / "case-001.json"


def wait_for_appraisals(client):
    session = client.app.state.session
    for future in list(session.pipeline.cache._futures.values()):
        future.result(timeout=5)


def test_duplicate_and_speculative_requests_appraise_once():
    director = AppraisingDirector()
    client, _ = make_client(director=director, case=TEACHER_CASE)
    body = {"messages": history()}
    for _ in range(3):  # speculative + final + a retry of the same turn
        client.post("/v1/chat/completions", json=body)
    wait_for_appraisals(client)
    assert director.calls == ["Hello, what brings you in today?"]
    # The next turn sees the appraisal of the confirmed one exactly once
    follow = history() + [{"role": "assistant", "content": "Well... it's my chest."},
                          {"role": "user", "content": "Can you tell me more?"}]
    client.post("/v1/chat/completions", json={"messages": follow})
    client.post("/v1/chat/completions", json={"messages": follow})
    state = client.get("/state").json()
    assert state["turn_count"] == 1 and state["trust_score"] == 5 + 8
    assert len(director.calls) == 2


def test_silence_turn_is_not_appraised():
    director = AppraisingDirector()
    client, completions = make_client(director=director, case=TEACHER_CASE)
    silent = history() + [{"role": "assistant", "content": "It's my chest."}, {"role": "user", "content": "..."}]
    r = client.post("/v1/chat/completions", json={"messages": silent})
    assert r.status_code == 200
    wait_for_appraisals(client)
    assert director.calls == ["Hello, what brings you in today?"]  # only the real student turn
    assert client.get("/state").json()["turn_count"] == 1


def test_locked_secrets_stay_out_of_the_actor_prompt():
    client, completions = make_client(case=TEACHER_CASE)
    client.post("/v1/chat/completions", json={"messages": history()})
    prompt = completions.calls[-1]["messages"][0]["content"]
    case = json.loads(TEACHER_CASE.read_text(encoding="utf-8"))
    for secret in case["secrets"]:
        assert secret not in prompt
    assert "PRIVATE TOPICS" in prompt and "Never deny it outright" in prompt


def test_reply_is_capped_and_turn_is_logged(tmp_path):
    long = ["Well, ", " ".join(["word"] * 36), ". This sentence is cut. ", "More."]
    director = AppraisingDirector()
    client, completions = make_client(pieces=long, director=director, log_folder=tmp_path, case=TEACHER_CASE)
    r = client.post("/v1/chat/completions", json={"stream": True, "messages": history()})
    text = "".join(
        json.loads(l[6:])["choices"][0]["delta"].get("content", "")
        for l in r.text.splitlines() if l.startswith("data: {")
    )
    assert text.endswith("word.") and "cut" not in text
    session = client.app.state.session
    wait_for_appraisals(client)
    session.pipeline.log.flush()
    files = list(tmp_path.glob("*.jsonl"))
    assert len(files) == 1
    record = json.loads(files[0].read_text(encoding="utf-8").splitlines()[-1])
    assert record["student"] == "Hello, what brings you in today?" and record["reply"] == text
    assert record["cut"] is True and record["silence"] is False
    assert record["state_before"]["trust"] == 5 and record["state_after"]["trust"] == 13
    assert record["director"]["appraisal"]["tone"] == "warm"
    assert record["timings_ms"]["ttft"] is not None and record["timings_ms"]["appraisal"] == 5
    assert "OPENAI_API_KEY" not in files[0].read_text(encoding="utf-8")
