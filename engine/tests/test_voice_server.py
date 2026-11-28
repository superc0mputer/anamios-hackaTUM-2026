"""Tests for the ElevenLabs custom-LLM voice server (no network, fake OpenAI client)."""

from __future__ import annotations

import json
import time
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
    # Tests never write the raw request log (tests that check it point it at tmp_path).
    monkeypatch.setenv("VOICE_REQUEST_LOG", "off")
    monkeypatch.setenv("VOICE_AUDIO_TAGS", "on")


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


def make_client(pieces=("Well... ", "it's my chest."), director=None):
    completions = FakeCompletions(list(pieces))
    fake = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    session = PatientSession(
        client_factory=lambda prompt: ChatActorClient(prompt, client=fake, model="test-model"), director=director,
    )
    session.load(CASE)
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
    assert sent[0]["content"].rstrip().endswith("Tags that fit now: [sighs], [exhales], [short pause].")  # face note last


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
            "breathing": "fast_shallow",  # fear at 0.7 or more (expression.py)
        }
    case, turns = director.calls[0]
    assert case["case_id"] and turns[-1]["content"] == "Hello, what brings you in today?"


def test_websockets_closed_through_tunnel():
    from starlette.websockets import WebSocketDisconnect

    client, _ = make_client()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/unreal", headers={"cf-ray": "x"}) as ws:
            ws.receive_text()


# ---- voice route: silence turns, tags, per-patient voice (voice_turns.py, voices.py) ----

SKIP_TOOL = {"type": "function", "function": {"name": "skip_turn", "description": "x", "parameters": {"type": "object"}}}


def story_history():
    return [
        {"role": "system", "content": "ElevenLabs system prompt"},
        {"role": "user", "content": "What brings you in today?"},
        {"role": "assistant", "content": "Well... I've had this pressure in my chest for three days now."},
        {"role": "user", "content": "..."},
    ]


def sse_chunks(text):
    lines = [l for l in text.splitlines() if l.startswith("data: ")]
    assert lines[-1] == "data: [DONE]"
    return [json.loads(l[6:]) for l in lines[:-1]]


def test_silence_after_story_continues_once_with_one_sentence():
    client, completions = make_client(pieces=("It started when I was carrying ", "boxes at work. And then more."))
    r = client.post("/v1/chat/completions", json={"stream": True, "messages": story_history(), "tools": [SKIP_TOOL]})
    chunks = sse_chunks(r.text)
    text = "".join(c["choices"][0]["delta"].get("content") or "" for c in chunks)
    assert text == "It started when I was carrying boxes at work."
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
    sent = completions.calls[0]["messages"]
    assert "The student is quiet" in sent[0]["content"] and "never suggest what they could ask" in sent[0]["content"]
    assert sent[-1] == {"role": "user", "content": "(The student stays silent.)"}
    assert not any(m["content"] == "..." for m in sent)


def test_second_silence_skips_turn():
    client, completions = make_client()
    history = story_history() + [
        {"role": "assistant", "content": "It started at work."},
        {"role": "user", "content": "..."},
    ]
    r = client.post("/v1/chat/completions", json={"stream": True, "messages": history, "tools": [SKIP_TOOL]})
    chunks = sse_chunks(r.text)
    call = chunks[0]["choices"][0]["delta"]["tool_calls"][0]
    assert call["function"]["name"] == "skip_turn" and call["type"] == "function" and call["id"].startswith("call_")
    assert "reason" in json.loads(call["function"]["arguments"])
    assert chunks[-1]["choices"][0]["finish_reason"] == "tool_calls"
    assert completions.calls == []  # no LLM call to stay quiet


def test_nagging_continuation_is_replaced_by_skip_turn():
    client, _ = make_client(pieces=("Is there anything else you want to know?",))
    r = client.post("/v1/chat/completions", json={"stream": True, "messages": story_history(), "tools": [SKIP_TOOL]})
    assert sse_chunks(r.text)[-1]["choices"][0]["finish_reason"] == "tool_calls"


def test_history_ending_after_skip_turn_is_not_answered():
    client, completions = make_client()
    messages = history() + [
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "skip_turn", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "ok"},
    ]
    r = client.post("/v1/chat/completions", json={"stream": True, "messages": messages, "tools": [SKIP_TOOL]})
    assert sse_chunks(r.text)[-1]["choices"][0]["finish_reason"] == "tool_calls"
    assert completions.calls == []  # no unprompted continuation


def test_silence_without_skip_tool_says_nothing():
    client, _ = make_client()
    history = [{"role": "user", "content": "..."}]
    r = client.post("/v1/chat/completions", json={"stream": True, "messages": history})
    chunks = sse_chunks(r.text)
    assert "".join(c["choices"][0]["delta"].get("content") or "" for c in chunks) == ""
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"


def test_silence_non_streaming_skip():
    client, _ = make_client()
    r = client.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "…"}], "tools": [SKIP_TOOL]})
    choice = r.json()["choices"][0]
    assert choice["finish_reason"] == "tool_calls"
    assert choice["message"]["tool_calls"][0]["function"]["name"] == "skip_turn"


def test_reply_keeps_allowed_tags_and_drops_stage_directions():
    client, completions = make_client(pieces=("[sig", "hs] Well... *rubs chest* it's (looks", " away) [nervous] here."))
    history = story_history()[:3] + [{"role": "user", "content": "..."}, {"role": "user", "content": "Where exactly?"}]
    r = client.post("/v1/chat/completions", json={"stream": True, "messages": history})
    text = "".join(c["choices"][0]["delta"].get("content") or "" for c in sse_chunks(r.text))
    assert text == "[sighs] Well... it's here."
    sent = completions.calls[0]["messages"]
    assert "## Voice delivery" in sent[0]["content"] and "[sighs]" in sent[0]["content"]
    assert sent[-1]["content"] == "Where exactly?"
    assert "..." not in [m["content"] for m in sent]  # silence placeholders are not sent to the model


def test_tags_off_removes_all_tags(monkeypatch):
    monkeypatch.setenv("VOICE_AUDIO_TAGS", "off")
    client, completions = make_client(pieces=("[sighs] It hurts.",))
    r = client.post("/v1/chat/completions", json={"stream": True, "messages": history()})
    assert "".join(c["choices"][0]["delta"].get("content") or "" for c in sse_chunks(r.text)) == "It hurts."
    assert "Never write tags in square brackets" in completions.calls[0]["messages"][0]["content"]


@pytest.mark.parametrize("mode", ["system", "tail"])
def test_face_note_follows_the_face_and_the_prefix_stays_cacheable(monkeypatch, mode):
    monkeypatch.setenv("VOICE_FACE_NOTE", mode)
    client, completions = make_client()
    client.app.state.stage.emotion = {"type": "emotion", "emotion": "fear", "intensity": 0.9, "pain": 6}
    client.post("/v1/chat/completions", json={"stream": True, "messages": history()})
    client.app.state.stage.emotion = {"type": "emotion", "emotion": "happy", "intensity": 0.4}
    client.post("/v1/chat/completions", json={"stream": True, "messages": history()})
    first, second = (call["messages"] for call in completions.calls)
    note = first[-1]["content"] if mode == "tail" else first[0]["content"]
    assert "very afraid" in note and "pain at 6 out of ten" in note
    assert "happy" in (second[-1]["content"] if mode == "tail" else second[0]["content"])
    if mode == "tail":
        assert [m["role"] for m in first] == ["system", "user", "system"]
        assert first[:-1] == second[:-1]  # system prompt and history identical: all of it cacheable
    else:
        rules = client.app.state.session.client.system_prompt + "\n\n" + __import__("voice_turns").voice_addendum(True)
        assert first[0]["content"].startswith(rules) and second[0]["content"].startswith(rules)  # constant prefix


def test_case_returns_the_patients_voice(monkeypatch):
    client, _ = make_client()
    voice = client.post("/case", json={"case_id": "case-103"}).json()["voice"]
    assert voice["voice_id"] == "cgSgspJ2msm6clMCkdW9" and voice["source"] == "woman-03"
    monkeypatch.setenv("ELEVENLABS_VOICE_OVERRIDES", "off")
    assert client.post("/case", json={"case_id": "case-103"}).json()["voice"] is None


def test_request_log_records_silence_turns(monkeypatch, tmp_path):
    log_path = tmp_path / "voice.jsonl"
    monkeypatch.setenv("VOICE_REQUEST_LOG", str(log_path))
    client, _ = make_client()
    client.post(
        "/v1/chat/completions", json={"stream": True, "messages": [{"role": "user", "content": "..."}], "tools": [SKIP_TOOL],
                                      "elevenlabs_extra_body": {"a": 1}},
        headers={"Authorization": "Bearer secret-value"},
    )
    client.post("/v1/chat/completions", json={"stream": True, "messages": history()})
    records = [json.loads(line) for line in log_path.read_text().splitlines()]
    assert [r["type"] for r in records] == ["request", "request", "reply"]
    assert records[0]["turn"]["kind"] == "silence" and records[0]["turn"]["action"] == "skip"
    assert records[0]["headers"]["authorization"] == "<redacted>"
    assert "secret-value" not in log_path.read_text()
    assert records[0]["extra"]["elevenlabs_extra_body"] == {"a": 1}
    assert records[2]["spoken"] == "Well... it's my chest."


# ---- what Unreal receives in a scripted conversation (expression.py) ----

class ScriptedCompletions:
    """One reply per LLM call, streamed in small pieces."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        text = self.replies.pop(0)
        pieces = [text[i:i + 4] for i in range(0, len(text), 4)]
        return iter(SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=p))]) for p in pieces)


class ScriptedDirector:
    """The director's face per turn, answering a little later than the reply starts (as live)."""

    def __init__(self, faces, delay=0.15):
        self.faces, self.delay = list(faces), delay

    def direct(self, case, history):
        import time as _time
        _time.sleep(self.delay)
        emotion, intensity = self.faces.pop(0)
        return {"type": "emotion", "emotion": emotion, "intensity": intensity, "pain": 0.0, "discomfort": 0.4}


def scripted_client(case_id, replies, faces):
    completions = ScriptedCompletions(replies)
    fake = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    session = PatientSession(
        client_factory=lambda prompt: ChatActorClient(prompt, client=fake, model="test-model"),
        director=ScriptedDirector(faces),
    )
    session.load(ENGINE_DIR.parent / "cases" / f"{case_id}.json")
    # Used as a context manager: one event loop for all requests, as under uvicorn (otherwise each
    # request gets its own loop, and the director and cue tasks die with it)
    return TestClient(create_app(session, load_case=False))


def receive_until_sentinel(unreal):
    """Messages up to the case message that POST /case sends (nothing may hide behind it)."""
    out = []
    while True:
        message = json.loads(unreal.receive_text())
        if message["type"] == "case":
            unreal.receive_text()  # the case's starting emotion
            return out
        out.append(message)


def valid(message):
    from expression import valid_breathing
    return message["type"] != "emotion" or valid_breathing(message.get("breathing")) is not None


def test_unreal_sequence_in_a_scripted_conversation(monkeypatch):
    import expression
    monkeypatch.setattr(expression.TurnFace, "BREATH_HOLD", 0.3)
    client = scripted_client(
        "case-103",  # normal breathing, discomfort floor 0.4
        replies=["[sighs] I've just been so tired lately.", "[exhales] Thank you... that helps.",
                 "[gulps] A little, yes. [laughs] Silly, really."],
        faces=[("sad", 0.5), ("neutral", 0.4), ("fear", 0.8)],
    )
    turns = ["Hello, what brings you in today?", "That sounds hard. We will find out what is going on.",
             "Are you scared?", "..."]
    history = [{"role": "system", "content": "ignored"}]
    per_turn = []
    with client, client.websocket_connect("/ws/unreal") as unreal:
        unreal.receive_text()  # starting emotion
        for text in turns:
            history.append({"role": "user", "content": text})
            t0 = time.perf_counter()
            r = client.post("/v1/chat/completions", json={"stream": True, "messages": history, "tools": [SKIP_TOOL]})
            elapsed = time.perf_counter() - t0
            reply = "".join(c["choices"][0]["delta"].get("content") or "" for c in sse_chunks(r.text))
            if reply:
                history.append({"role": "assistant", "content": reply})
                assert elapsed < 0.15  # the text never waits for the director (0.15 s) or the cues
            time.sleep(0.5 if "exhales" in reply else 0.25)  # director, cues and the breathing restore arrive
            client.post("/case", json={"case_id": "case-103"})  # sentinel: everything before it belongs to this turn
            per_turn.append(receive_until_sentinel(unreal))

    def summary(messages):
        return [(m["type"], m.get("state") or m.get("emotion"), m.get("intensity"), m.get("breathing"), m.get("cue"))
                for m in messages]

    assert summary(per_turn[0]) == [
        ("state", "thinking", None, None, None),
        ("emotion", "sad", 0.5, "normal", None),  # the director's face for the turn
        ("emotion", "sad", 0.5, "normal", "sighs"),  # the sigh keeps the sad face
    ]
    assert summary(per_turn[1]) == [
        ("state", "thinking", None, None, None),
        ("emotion", "neutral", 0.4, "normal", None),
        ("emotion", "neutral", 0.3, "slow_deep", "exhales"),  # relief: slow, deep breaths
        ("emotion", "neutral", 0.3, "normal", None),  # ... then back to the case's breathing
    ]
    assert summary(per_turn[2]) == [
        ("state", "thinking", None, None, None),
        ("emotion", "fear", 0.8, "fast_shallow", None),  # fear 0.8: fast, shallow breathing
        ("emotion", "fear", 0.8, "fast_shallow", "gulps"),
        ("emotion", "happy", 0.4, "fast_shallow", "laughs"),  # a thin laugh over felt fear
    ]
    assert per_turn[3] == []  # a silence turn after a short answer: skip_turn, nothing for Unreal
    for messages in per_turn:
        assert all(valid(m) for m in messages)
        assert all(m.get("discomfort", 0.4) >= 0.4 for m in messages if m["type"] == "emotion")  # case floor


def test_laboured_patient_keeps_laboured_breathing():
    client = scripted_client("case-102", replies=["[exhales] That is better."], faces=[("neutral", 0.3)])
    with client, client.websocket_connect("/ws/unreal") as unreal:
        unreal.receive_text()
        client.post("/v1/chat/completions", json={"stream": True, "messages": history()})
        time.sleep(0.3)
        client.post("/case", json={"case_id": "case-102"})
        messages = receive_until_sentinel(unreal)
    breathing = [m["breathing"] for m in messages if m["type"] == "emotion"]
    assert breathing == ["laboured", "laboured"]  # director face, exhale cue; no restore needed


def test_case_emotion_carries_the_case_breathing():
    client, _ = make_client()
    with client.websocket_connect("/ws/unreal") as unreal:
        unreal.receive_text()
        client.post("/case", json={"case_id": "case-102"})
        assert json.loads(unreal.receive_text())["type"] == "case"
        assert json.loads(unreal.receive_text())["breathing"] == "laboured"
