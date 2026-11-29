"""The ElevenLabs agent settings as code: create or update the VIP patient agent.

Usage (from engine/):
    python configure_agent.py https://<tunnel-host>/v1                 # create a new agent, print its id
    python configure_agent.py https://<tunnel-host>/v1 --agent-id ID   # update that agent (all settings)
    python configure_agent.py https://<tunnel-host>/v1 --dry-run       # print the payload, change nothing

Reads ELEVENLABS_API_KEY and ENGINE_API_KEY from engine/.env. The custom LLM authenticates
with a workspace secret holding ENGINE_API_KEY (name: --secret-name); the script creates
it when it does not exist yet. To be safe, --agent-id only updates an agent whose name is
--name, so agents made by hand (e.g. a running demo's) are never overwritten by accident.

What the settings do (README, "Voice settings"):
* TTS eleven_v4_turbo with expressive mode: audio tags such as [sighs] and emotional delivery.
  The patient prompt teaches the tags (prompts/voice.j2) because our server replaces the
  ElevenLabs system prompt, which would carry ElevenLabs' own tag instructions.
* Turn-taking stays fast: eagerness normal, speculative turns, a 2 s in-character filler
  when a turn is slow, a 15 s turn timeout (silence) answered by voice_turns.py with
  skip_turn or one short sentence.
* Backchannels ("mhm", "okay") do not interrupt the patient.
* Background voices do not interrupt the patient: ElevenLabs' background voice detection
  (vad.background_voice_detection).
* No backup LLM: it would answer with ElevenLabs' prompt, not the patient's.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from expression import AUDIO_TAGS
from voices import CHARACTER_VOICES, DEFAULT_STABILITY

API = "https://api.elevenlabs.io/v1/convai"
AGENT_NAME = "VIP patient v2"
SECRET_NAME = "vip_engine_api_key_v2"
DEFAULT_VOICE_ID = CHARACTER_VOICES["man-01"][0]
TURN_TIMEOUT = 15.0
SOFT_TIMEOUT = 2.0
FILLERS = ["Hm...", "Uh...", "Well...", "Mm...", "Hmm, well...", "Uhm..."]
BACKCHANNELS = ["mhm", "mm-hmm", "uh-huh", "okay", "ok", "yeah", "right", "I see"]
CLIENT_EVENTS = [
    "audio", "interruption", "agent_response", "user_transcript", "agent_response_correction",
    "agent_tool_response",
]
# Never shown to the patient model: the voice server puts the case's prompt in front instead.
PLACEHOLDER_PROMPT = "You are a patient. (The VIP patient engine supplies the real prompt.)"


def agent_payload(llm_url: str, secret_id: str, *, name: str = AGENT_NAME, voice_id: str = DEFAULT_VOICE_ID) -> dict[str, Any]:
    """The full agent configuration (create and update use the same body)."""
    return {
        "name": name,
        "conversation_config": {
            "agent": {
                "first_message": "",  # the student opens the conversation
                "language": "en",
                "disable_first_message_interruptions": False,
                "prompt": {
                    "prompt": PLACEHOLDER_PROMPT,
                    "llm": "custom-llm",
                    "custom_llm": {"url": llm_url, "model_id": "vip-patient", "api_key": {"secret_id": secret_id}},
                    "ignore_default_personality": True,
                    "max_tokens": -1,
                    "backup_llm_config": {"preference": "disabled"},
                    "built_in_tools": {
                        "skip_turn": {
                            "type": "system",
                            "name": "skip_turn",
                            "description": "Stay silent and wait for the student to speak again.",
                            "params": {"system_tool_type": "skip_turn"},
                        },
                    },
                },
            },
            "tts": {
                "model_id": "eleven_v4_turbo",
                "expressive_mode": True,
                "suggested_audio_tags": [{"tag": tag, "description": entry.use} for tag, entry in AUDIO_TAGS.items()],
                "voice_id": voice_id,
                "stability": DEFAULT_STABILITY,
                "similarity_boost": 0.8,
                "agent_output_audio_format": "pcm_24000",  # teacher-ui relays this PCM to Unreal (PATIENT_AUDIO_RATE in app.js)
                "optimize_streaming_latency": 2,  # 3-4 trade voice quality for speed
                "text_normalisation_type": "elevenlabs",  # numbers to words after generation
            },
            "turn": {
                "turn_timeout": TURN_TIMEOUT,
                "turn_eagerness": "normal",
                "speculative_turn": True,
                "turn_model": "turn_v3",
                "interruption_ignore_terms": BACKCHANNELS,
                "soft_timeout_config": {
                    "timeout_seconds": SOFT_TIMEOUT,
                    "message": FILLERS[0],
                    "additional_soft_timeout_messages": FILLERS[1:],
                    "use_llm_generated_message": False,
                    "randomize_fillers": True,
                    "max_soft_timeouts_per_generation": 1,
                },
            },
            "vad": {"background_voice_detection": True},
            "asr": {"provider": "scribe_v3_live", "quality": "high", "user_input_audio_format": "pcm_16000"},
            "conversation": {"client_events": CLIENT_EVENTS, "max_duration_seconds": 600},
        },
        "platform_settings": {
            "auth": {"enable_auth": False},  # the teacher page starts sessions with the agent id
            "overrides": {
                "conversation_config_override": {
                    "tts": {"voice_id": True, "stability": True},
                    "conversation": {"text_only": True},
                },
            },
        },
    }


def _request(method: str, path: str, key: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        API + path, data=data, method=method, headers={"xi-api-key": key, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def ensure_secret(key: str, name: str, value: str) -> str:
    """The id of the workspace secret ``name`` holding ``value``: updated if it exists (a rotated
    ENGINE_API_KEY would otherwise give 401s), created if missing."""
    found = _request("GET", "/secrets?" + urllib.parse.urlencode({"search": name}), key).get("secrets", [])
    for secret in found:
        if secret.get("name") == name:
            _request("PATCH", f"/secrets/{secret['secret_id']}", key, {"type": "update", "name": name, "value": value})
            return secret["secret_id"]
    created = _request("POST", "/secrets", key, {"type": "new", "name": name, "value": value})
    print(f"created workspace secret {name!r} ({created['secret_id']})")
    return created["secret_id"]


def summary(agent: dict[str, Any]) -> dict[str, Any]:
    """The settings that matter, as ElevenLabs reports them."""
    config = agent.get("conversation_config") or {}
    tts, turn = config.get("tts") or {}, config.get("turn") or {}
    prompt = (config.get("agent") or {}).get("prompt") or {}
    soft = turn.get("soft_timeout_config") or {}
    overrides = ((agent.get("platform_settings") or {}).get("overrides") or {}).get("conversation_config_override") or {}
    return {
        "agent_id": agent.get("agent_id"),
        "name": agent.get("name"),
        "tts": {k: tts.get(k) for k in (
            "model_id", "expressive_mode", "voice_id", "stability", "similarity_boost", "text_normalisation_type",
            "agent_output_audio_format",
        )},
        "suggested_audio_tags": [t.get("tag") for t in tts.get("suggested_audio_tags") or []],
        "turn": {k: turn.get(k) for k in (
            "turn_timeout", "turn_eagerness", "speculative_turn", "turn_model", "interruption_ignore_terms",
        )},
        "soft_timeout": {k: soft.get(k) for k in (
            "timeout_seconds", "message", "additional_soft_timeout_messages", "randomize_fillers",
            "use_llm_generated_message",
        )},
        "vad": config.get("vad"),
        "first_message": (config.get("agent") or {}).get("first_message"),
        "llm": prompt.get("llm"),
        "custom_llm_url": (prompt.get("custom_llm") or {}).get("url"),
        "backup_llm": prompt.get("backup_llm_config"),
        "skip_turn": bool((prompt.get("built_in_tools") or {}).get("skip_turn")),
        "tts_overrides": overrides.get("tts"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("llm_url", help="https://<host>/v1 of the voice server")
    parser.add_argument("--agent-id", help="update this agent instead of creating one")
    parser.add_argument("--name", default=AGENT_NAME)
    parser.add_argument("--secret-name", default=SECRET_NAME)
    parser.add_argument("--dry-run", action="store_true", help="print the payload and stop")
    args = parser.parse_args()
    if not args.llm_url.startswith("https://"):
        raise SystemExit("the custom LLM URL must be https://<host>/v1")
    load_dotenv(Path(__file__).resolve().parent / ".env")
    key = (os.getenv("ELEVENLABS_API_KEY") or "").strip()
    engine_key = (os.getenv("ENGINE_API_KEY") or "").strip()
    if args.dry_run:
        print(json.dumps(agent_payload(args.llm_url, "<secret_id>", name=args.name), indent=2))
        return
    if not key or not engine_key:
        raise SystemExit("set ELEVENLABS_API_KEY and ENGINE_API_KEY in engine/.env")
    try:
        secret_id = ensure_secret(key, args.secret_name, engine_key)
        payload = agent_payload(args.llm_url, secret_id, name=args.name)
        if args.agent_id:
            current = _request("GET", f"/agents/{args.agent_id}", key)
            if current.get("name") != args.name:
                raise SystemExit(
                    f"agent {args.agent_id} is called {current.get('name')!r}, not {args.name!r}: not touching it"
                )
            agent_id = args.agent_id
            _request("PATCH", f"/agents/{agent_id}", key, payload)
        else:
            agent_id = _request("POST", "/agents/create", key, payload)["agent_id"]
            print(f"created agent {args.name!r}: {agent_id}")
        agent = _request("GET", f"/agents/{agent_id}", key)
    except urllib.error.HTTPError as error:
        raise SystemExit(f"ElevenLabs refused the request ({error.code}): {error.read()[:600]!r}")
    print(json.dumps(summary(agent), indent=2))
    print(f"\nSet ELEVENLABS_AGENT_ID={agent_id} in engine/.env to use it.", file=sys.stderr)


if __name__ == "__main__":
    main()
