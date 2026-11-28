"""Tests for configure_agent.py: the ElevenLabs agent settings as code (no network)."""

from __future__ import annotations

import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_DIR))

import configure_agent  # noqa: E402
import voice_turns as vt  # noqa: E402


def test_configure_payload():
    payload = configure_agent.agent_payload("https://example.test/v1", "sec123")
    config = payload["conversation_config"]
    assert payload["name"] == "VIP patient v2"
    tts, turn, prompt = config["tts"], config["turn"], config["agent"]["prompt"]
    assert tts["model_id"] == "eleven_v4_turbo" and tts["expressive_mode"] is True
    assert 0.4 <= tts["stability"] <= 0.5 and tts["text_normalisation_type"] == "elevenlabs"
    assert tts["agent_output_audio_format"] == "pcm_16000"
    assert turn["turn_timeout"] == 15 and turn["turn_eagerness"] == "normal" and turn["speculative_turn"] is True
    assert {"mhm", "uh-huh", "okay", "yeah", "right", "I see"} <= set(turn["interruption_ignore_terms"])
    soft = turn["soft_timeout_config"]
    assert soft["timeout_seconds"] == 2.0 and soft["randomize_fillers"] and not soft["use_llm_generated_message"]
    assert all(len(m) <= 15 for m in [soft["message"], *soft["additional_soft_timeout_messages"]])
    assert config["agent"]["first_message"] == ""
    assert prompt["llm"] == "custom-llm" and prompt["backup_llm_config"] == {"preference": "disabled"}
    assert prompt["custom_llm"] == {
        "url": "https://example.test/v1", "model_id": "vip-patient", "api_key": {"secret_id": "sec123"},
    }
    assert prompt["built_in_tools"]["skip_turn"]["params"] == {"system_tool_type": "skip_turn"}
    assert payload["platform_settings"]["overrides"]["conversation_config_override"]["tts"] == {
        "voice_id": True, "stability": True,
    }
    tags = [t["tag"] for t in tts["suggested_audio_tags"]]
    assert tags == list(vt.AUDIO_TAGS)


def test_configure_summary_reads_back_the_settings():
    payload = configure_agent.agent_payload("https://example.test/v1", "s")
    summary = configure_agent.summary({"agent_id": "a1", **payload})
    assert summary["tts"]["model_id"] == "eleven_v4_turbo" and summary["skip_turn"] is True
    assert summary["custom_llm_url"] == "https://example.test/v1" and summary["turn"]["turn_timeout"] == 15
