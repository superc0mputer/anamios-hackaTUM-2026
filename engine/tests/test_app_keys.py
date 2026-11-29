"""The packaged app's key routes on the voice server (no network: checks and ElevenLabs are faked)."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ENGINE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_DIR))
os.environ["VOICE_SERVER_NO_AUTOLOAD"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

import voice_server  # noqa: E402
from llm_client import ChatActorClient  # noqa: E402

CASE = ENGINE_DIR / "data" / "mock_gerhard_mueller.json"


@pytest.fixture
def app_env(tmp_path, monkeypatch):
    monkeypatch.setenv("VIP_KEYSTORE_PATH", str(tmp_path / "keys.bin"))
    monkeypatch.setattr(voice_server, "APP_MODE", True)
    for name in ("OPENAI_API_KEY", "ELEVENLABS_API_KEY", "ELEVENLABS_AGENT_ID", "ENGINE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PATIENT_CASE_PATH", str(CASE))

    calls = {"ensure": [], "prompt": []}
    monkeypatch.setattr(voice_server.key_check, "check_openai", lambda k, m=None: {"ok": k.startswith("sk-")} | ({} if k.startswith("sk-") else {"error": "bad openai"}))
    monkeypatch.setattr(voice_server.key_check, "check_elevenlabs", lambda k: {"ok": True, "credits_left": 9000})

    def ensure(el, oa, model, agent_id=None):
        calls["ensure"].append((el, oa, agent_id))
        return agent_id or "agent_new"

    monkeypatch.setattr(voice_server.eleven_agent, "ensure_agent", ensure)
    monkeypatch.setattr(voice_server.eleven_agent, "set_prompt", lambda k, a, p, voice=None: calls["prompt"].append((a, p, voice)))
    monkeypatch.setattr(voice_server.eleven_agent, "signed_url", lambda k, a: f"wss://signed/{a}")

    fake = SimpleNamespace(chat=SimpleNamespace(completions=None))
    session = voice_server.PatientSession(client_factory=lambda prompt: ChatActorClient(prompt, client=fake, model="m"))
    # create_app tolerates the missing key in app mode only because the real client would fail;
    # here we start without a loaded case and let the key screen load it.
    app = voice_server.create_app(session, load_case=False)
    session.source = CASE
    return TestClient(app), calls


def test_first_start_reports_missing_keys(app_env):
    client, _ = app_env
    assert client.get("/keys").json() == {
        "app": True, "openai": False, "elevenlabs": False, "agent": False, "model": os.getenv("OPENAI_MODEL") or "gpt-6-luna",
        "ready": False,
    }


def test_saving_keys_sets_up_agent_and_loads_case(app_env):
    client, calls = app_env
    result = client.post("/keys", json={"openai_key": "sk-judge", "elevenlabs_key": "el-judge"}).json()
    assert result["ready"] and result["agent"] and result["elevenlabs"]
    assert calls["ensure"] == [("el-judge", "sk-judge", None)]
    assert calls["prompt"] and calls["prompt"][0][0] == "agent_new"
    assert "voice_error" not in result
    # stored for the next start, values never echoed back
    assert "sk-judge" not in str(result)
    assert voice_server.keystore.load()["ELEVENLABS_AGENT_ID"] == "agent_new"
    assert client.get("/signed-url").json() == {"signed_url": "wss://signed/agent_new"}


def test_bad_key_stores_nothing(app_env):
    client, calls = app_env
    response = client.post("/keys", json={"openai_key": "wrong", "elevenlabs_key": "el-judge"})
    assert response.status_code == 422
    assert response.json()["detail"]["errors"] == {"openai": "bad openai"}
    assert voice_server.keystore.load() == {} and calls["ensure"] == []


def test_forget_keys(app_env):
    client, _ = app_env
    client.post("/keys", json={"openai_key": "sk-judge", "elevenlabs_key": "el-judge"})
    assert client.delete("/keys").json()["ready"] is False
    assert voice_server.keystore.load() == {}
    assert client.get("/signed-url").status_code == 409


def test_case_load_pushes_prompt_to_agent(app_env):
    client, calls = app_env
    client.post("/keys", json={"openai_key": "sk-judge", "elevenlabs_key": "el-judge"})
    calls["prompt"].clear()
    result = client.post("/case", json={"case_id": CASE.stem}).json()
    assert result["signed"] is True and result["talk_url"] is None
    assert result["voice"] is None
    assert len(calls["prompt"]) == 1
    assert isinstance(calls["prompt"][0][2], dict) and "voice_id" in calls["prompt"][0][2]


def test_set_prompt_sets_voice_and_24k_pcm(monkeypatch):
    sent = []
    monkeypatch.setattr(voice_server.eleven_agent, "_request", lambda m, p, k, body=None: sent.append((m, p, k, body)) or {})
    voice_server.eleven_agent.set_prompt(
        "el-key", "agent_1", "sys prompt", voice={"voice_id": "v123", "stability": 0.3}
    )
    assert len(sent) == 1
    method, path, key, body = sent[0]
    assert (method, path, key) == ("PATCH", "/convai/agents/agent_1", "el-key")
    assert body["conversation_config"]["agent"]["prompt"]["prompt"] == "sys prompt"
    assert body["conversation_config"]["tts"] == {
        "agent_output_audio_format": "pcm_24000",
        "voice_id": "v123",
        "stability": 0.3,
    }
    assert body["platform_settings"]["overrides"]["conversation_config_override"]["tts"] == {
        "voice_id": True,
        "stability": True,
    }
