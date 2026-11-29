"""Voice server: lets ElevenLabs Agents use this engine as its "custom LLM".

ElevenLabs does speech-to-text, turn-taking and text-to-speech. On every patient
turn it calls ``POST /v1/chat/completions`` (OpenAI format, streamed) with the
full conversation so far. We ignore its system message, put our patient system
prompt (built from the case by ``prompt_builder``, gated by ``turns``) in front, ask
the OpenAI model through ``ChatActorClient.stream_reply`` and stream the reply back.

Per request (``chat_completions``):

1. raw request log (``voice_turns.RequestLog``, written in a worker thread);
2. silence turn ("..." or a history that ends with the patient or a tool result)?
   Continue once with one short sentence, under the engine's gated prompt for that
   history, or return ElevenLabs' ``skip_turn``. No turn log, appraisal or trust change;
3. otherwise ``TurnPipeline.prepare`` (state from the confirmed turns, no LLM call),
   ``thinking`` to Unreal, the director/appraisal call next to the reply, and the actor
   stream: length cap (``turns.cap_reply``), then the spoken-text filter that drops stage
   directions and sends a face cue per audio tag (``voice_turns``, ``expression``);
4. ``TurnPipeline.finish`` (per-turn log) and the reply in the raw request log.

The system prompt is laid out for OpenAI's prefix cache: case prompt and voice rules
(constant per case), then the engine's per-turn state note, then the voice's face note.

Run (from engine/):
    uvicorn voice_server:app --host 127.0.0.1 --port 8787
ElevenLabs needs a public HTTPS URL, e.g. ``cloudflared tunnel --url http://127.0.0.1:8787``;
set the agent's custom LLM URL to ``https://<tunnel-host>/v1``.

Environment (engine/.env):
    OPENAI_API_KEY, OPENAI_MODEL, OPENAI_REASONING_EFFORT  - as for main.py
    PATIENT_CASE_PATH   case JSON (default: data/mock_gerhard_mueller.json)
    ENGINE_API_KEY      optional; if set, /v1/* requires "Authorization: Bearer <key>"
                        (store the same value as the agent's custom-LLM API key secret)
    DIRECTOR, DIRECTOR_MODEL  per-turn face + appraisal call, see director.py (off: no trust gain, secrets stay locked)
    ACTOR_MAX_TOKENS    cap for the patient's reply (default 90); REPLY_MAX_WORDS cuts at a sentence end (default 35)
    SECRET_COVERS       "off" skips generating cover topics at case load (keyword fallback instead)
    TURN_LOG            "off" disables the per-turn log in engine/logs/<session>.jsonl
    ENGINE_STATE_NOTE   "tail" sends the per-turn state as a system message after the history (see turns.py)
    VOICE_AUDIO_TAGS, VOICE_FACE_NOTE, VOICE_REQUEST_LOG  audio tags, face note place and raw request log,
                        see voice_turns.py
    ELEVENLABS_VOICE_OVERRIDES  "off": POST /case returns no per-patient voice (for agents
                        that do not allow the tts.voice_id override)
    PUBLIC_ACCESS_CODE  optional; if set, the teacher page (forwarded from TEACHER_UI_URL) and
                        the live patient video are reachable through the tunnel for anyone
                        who enters this code. Without it the tunnel serves ElevenLabs only.
    VIP_APP=1           the packaged app: the judge's own keys from the local key store; the agent
                        calls OpenAI directly with the case prompt (POST /case pushes it)

Silence turns, the voice prompt addendum and the tag filter live in voice_turns.py.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from urllib.parse import parse_qs
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response, StreamingResponse
from openai import OpenAI

import eleven_agent
import key_check
import keystore
from case_adapter import load_patient_config
from covers import fallback_covers, generate_covers
from debrief import PARTS as DEBRIEF_PARTS, DebriefError, grade_conversation, grade_part
from director import EMOTIONS, MAX_INTENSITY, Director
from expression import TurnFace, baseline_marker, carried_feeling, case_breathing, marker_tag, valid_breathing
from llm_client import DEFAULT_MODEL, ChatActorClient, LLMClientError
from models import PatientConfig
from state_manager import _SENTENCE_END
from turns import LOG_DIR, PreparedTurn, TurnPipeline
from voices import voice_for_case
import voice_turns

load_dotenv()
# The packaged app (VIP_APP=1) keeps the judge's own keys in the local key store.
APP_MODE = os.getenv("VIP_APP") == "1"
if APP_MODE:
    keystore.apply_to_environ()
log = logging.getLogger("voice_server")
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")

ENGINE_DATA_DIR = Path(__file__).resolve().parent / "data"
TEACHER_CASES_DIR = Path(__file__).resolve().parents[1] / "cases"
DEFAULT_CASE_PATH = ENGINE_DATA_DIR / "mock_gerhard_mueller.json"
FALLBACK_REPLY = "Sorry... could you say that again?"
# Requests that come through a Cloudflare tunnel carry these headers.
TUNNEL_HEADERS = ("cf-connecting-ip", "cf-ray")
# What the patient is doing in the conversation (Unreal's SetAttention, #37).
ATTENTION_STATES = {"listening", "thinking", "idle"}
# Routes ElevenLabs uses through the public tunnel (/v1/* also needs ENGINE_API_KEY).
PUBLIC_PATHS = {"/v1/chat/completions", "/v1/models", "/health"}
# Never through the tunnel, not even with the access code: the prompt and the state hold the case's secrets.
PRIVATE_PATHS = {"/prompt", "/cases", "/case", "/director", "/turn", "/state", "/state/reset", "/debrief"}
# Teacher routes of the forwarded page: they hold the diagnoses (the answer key), so testers who come
# through the tunnel get the student side only. (method, path); "*" matches every method.
TEACHER_ONLY_ROUTES = {
    ("*", "/api/cases"), ("*", "/api/case"), ("GET", "/api/practice-results"), ("*", "/api/grade"),
}
# The teacher page, forwarded for testers who come through the tunnel with the access code.
TEACHER_UI_URL = os.getenv("TEACHER_UI_URL", "http://127.0.0.1:8765").rstrip("/")
ACCESS_COOKIE = "vip_access"


def access_code() -> str:
    return (os.getenv("PUBLIC_ACCESS_CODE") or "").strip()


def access_token(code: str) -> str:
    """Cookie value for testers who entered the code (the code itself never goes in a cookie)."""
    return hmac.new(code.encode(), b"vip-access", hashlib.sha256).hexdigest()


def has_access(cookies: dict[str, str]) -> bool:
    code = access_code()
    return bool(code) and hmac.compare_digest(cookies.get(ACCESS_COOKIE, ""), access_token(code))


ACCESS_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>VIP · Access</title>
<style>body{{font:15px system-ui,sans-serif;background:#f5f8fa;color:#17252f;display:grid;place-items:center;min-height:100vh;margin:0}}
form{{background:#fff;padding:28px;border-radius:12px;box-shadow:0 2px 12px #0001;width:min(340px,90vw)}}
h1{{font-size:18px;margin:0 0 6px}}p{{color:#5b6b76;margin:0 0 16px}}input{{width:100%;box-sizing:border-box;padding:10px;border:1px solid #c9d4dc;border-radius:8px;font:inherit}}
button{{margin-top:12px;width:100%;padding:11px;border:0;border-radius:8px;background:#164e78;color:#fff;font:inherit;font-weight:600;cursor:pointer}}.err{{color:#b3261e}}</style></head>
<body><form method="post" action="/access"><h1>VIP · Virtual Interview Patient</h1><p>Enter the access code you were given.</p>
{error}<input name="code" type="password" autocomplete="current-password" autofocus aria-label="Access code"><button>Open</button></form></body></html>"""


class VideoViewer:
    """One browser watching the patient video. Keeps only the newest frame: a slow viewer skips frames."""

    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws
        self.frame: bytes | None = None
        self.ready = asyncio.Event()

    def offer(self, frame: bytes) -> None:
        self.frame = frame
        self.ready.set()

    async def send_forever(self) -> None:
        while True:
            await self.ready.wait()
            self.ready.clear()
            if self.frame is not None:
                await self.ws.send_bytes(self.frame)


class StageHub:
    """Relays the patient's voice and emotion from the browser to Unreal (the MetaHuman).

    * ``/ws/unreal``: Unreal connects here and receives JSON messages
      ``{"type": "case", "case": {...}}`` (who the patient is and how they look, see ``case_look``),
      ``{"type": "emotion", "emotion": ..., "intensity": 0-2, "pain": 0-10, "discomfort": 0-1,
      "breathing": "normal|fast_shallow|laboured|slow_deep" or breaths per minute, "cue": tag,
      "crying": 0-1, "signs": {"sweaty": 0-1, "pale": 0-1, "flushed": 0-1}}`` (all but emotion and intensity
      optional; ``cue`` names the audio tag that caused it, see expression.py; crying and signs come from the
      director), ``{"type": "audio", "sample_rate": 16000, "pcm_b64": ...}``
      (mono 16-bit PCM; ``audible`` false: lips only), ``{"type": "state", "state": "listening|thinking|idle"}``,
      ``{"type": "interrupt"}``, ``{"type": "viewers", "count": n}``, ``{"type": "camera", "yaw": deg,
      "pitch": deg}`` (the student looks around) and ``{"type": "debug", "step": "sad@1.2"}`` (the debug
      panel; same steps as Unreal's -VIPMoods flag). Unreal sends back binary JPEG frames of the patient
      while ``count`` > 0; they go to every browser on ``/ws/video``. It also sends text
      ``{"type": "face", ...}`` reports of what the patient shows, which go on to every ``/ws/stage`` page.
    * ``/ws/stage``: the teacher page connects here while a conversation runs and sends
      the patient's audio chunks from the ElevenLabs SDK. It is told how many Unreal
      clients listen, so it can mute its own playback while the MetaHuman speaks.
    """

    def __init__(self) -> None:
        self.unreal: set[WebSocket] = set()
        self.stages: set[WebSocket] = set()
        self.emotion: dict[str, Any] = {"type": "emotion", "emotion": "neutral", "intensity": 0.6}
        self.case: dict[str, Any] | None = None  # last case message, replayed when Unreal (re)connects
        self.viewers: set[VideoViewer] = set()
        self.frame: bytes | None = None  # newest JPEG of the patient from Unreal
        # Counts chat requests (patient turns); the director's face and the tag cues of an older
        # request are dropped (a speculative request replaced by the final one, a silence turn)
        self.turn = 0

    async def to_unreal(self, message: dict[str, Any]) -> None:
        text = json.dumps(message)
        for ws in list(self.unreal):
            try:
                await ws.send_text(text)
            except Exception:  # closed socket: forget it
                self.unreal.discard(ws)

    async def to_stages(self, text: str) -> None:
        for ws in list(self.stages):
            try:
                await ws.send_text(text)
            except Exception:
                self.stages.discard(ws)

    async def status(self) -> None:
        text = json.dumps({"type": "status", "unreal": len(self.unreal)})
        for ws in list(self.stages):
            try:
                await ws.send_text(text)
            except Exception:
                self.stages.discard(ws)

    def push_frame(self, frame: bytes) -> None:
        self.frame = frame
        for viewer in self.viewers:
            viewer.offer(frame)

    async def viewers_changed(self) -> None:
        # Unreal only captures video while somebody watches
        await self.to_unreal({"type": "viewers", "count": len(self.viewers)})

    async def set_case(self, look: dict[str, Any] | None) -> None:
        self.case = {"type": "case", "case": look} if look else None
        self.frame = None  # the old patient's picture must not be shown for the new case
        if self.case:
            await self.to_unreal(self.case)

    async def set_state(self, state: str) -> None:
        if state in ATTENTION_STATES:
            await self.to_unreal({"type": "state", "state": state})

    async def set_emotion(
        self, emotion: str, intensity: float = 0.6, *, pain: float | None = None, discomfort: float | None = None,
        breathing: str | float | None = None, crying: float | None = None, signs: dict[str, float] | None = None,
    ) -> dict[str, Any]:
        return await self.send_emotion({
            "emotion": emotion, "intensity": intensity, "pain": pain, "discomfort": discomfort, "breathing": breathing,
            "crying": crying, "signs": signs,
        })

    async def send_emotion(self, fields: dict[str, Any]) -> dict[str, Any]:
        """Clamp and send one emotion message; returns it as stored in ``self.emotion``."""
        emotion = fields.get("emotion")
        message: dict[str, Any] = {
            "type": "emotion", "emotion": emotion if emotion in EMOTIONS else "neutral",
            "intensity": max(0.0, min(MAX_INTENSITY, float(fields.get("intensity", 0.6)))),
        }
        if fields.get("pain") is not None:
            message["pain"] = max(0.0, min(10.0, float(fields["pain"])))
        if fields.get("discomfort") is not None:
            message["discomfort"] = max(0.0, min(1.0, float(fields["discomfort"])))
        breathing = valid_breathing(fields.get("breathing"))
        if breathing is not None:
            message["breathing"] = breathing
        if fields.get("crying") is not None:
            message["crying"] = max(0.0, min(1.0, float(fields["crying"])))
        if isinstance(fields.get("signs"), dict) and fields["signs"]:
            message["signs"] = {str(k): max(0.0, min(1.0, float(v))) for k, v in fields["signs"].items()}
        if isinstance(fields.get("cue"), str):
            message["cue"] = fields["cue"]
        self.emotion = message
        await self.to_unreal(message)
        return message


def _actor_max_tokens() -> int:
    try:
        return int(os.getenv("ACTOR_MAX_TOKENS") or 90)
    except ValueError:
        return 90


class PatientSession:
    """The loaded case, the turn pipeline (state, gating, appraisal, log) and the OpenAI client."""

    def __init__(
        self, client_factory: Callable[[str], ChatActorClient] | None = None, director: Director | None = None,
        *, log_folder: Path | None = LOG_DIR,
    ) -> None:
        self._client_factory = client_factory or (lambda prompt: ChatActorClient(prompt, max_tokens=_actor_max_tokens()))
        self.case_path: Path | None = None
        self.source: Path | dict[str, Any] | None = None
        self.config: PatientConfig | None = None
        self.client: ChatActorClient | None = None
        self.pipeline: TurnPipeline | None = None
        self.log_folder = log_folder if (os.getenv("TURN_LOG") or "on").lower() not in ("off", "0", "false") else None
        self.mood = "neutral"
        self.case_data: dict[str, Any] | None = None  # the full case, server side only (the director reads it)
        self.look: dict[str, Any] | None = None  # what Unreal needs to show this patient
        self.voice: dict[str, Any] | None = None  # ElevenLabs voice for this patient (voices.py)
        self.director = director if director is not None else (Director() if Director.enabled() else None)

    @property
    def state_manager(self):
        return self.pipeline.state_manager if self.pipeline is not None else None

    def current_system_prompt(self) -> str:
        """The system prompt for the last state seen (the next request rebuilds it from its history).

        Case prompt, voice rules, state note; the per-turn face note follows it in a request.
        """
        if self.pipeline is None:
            raise RuntimeError("No case loaded.")
        return self.pipeline.prompt_for(
            self.pipeline.state, prompt_suffix=voice_turns.voice_addendum(voice_turns.tags_enabled()),
        )

    def load(self, source: Path | dict[str, Any]) -> None:
        """Load a case (engine format or teacher-UI format) from a path or a dict."""
        self.source = source
        data = source if isinstance(source, dict) else json.loads(Path(source).read_text(encoding="utf-8"))
        config = load_patient_config(data)
        self.mood = str((data.get("personality") or {}).get("mood") or "neutral")
        self.case_data = data
        self.look = case_look(data)
        self.voice = voice_for_case(data)
        pipeline = TurnPipeline(
            config, data, director=self.director, covers=fallback_covers(config), log_folder=self.log_folder,
        )
        # The client's own prompt is the constant case prompt; every request passes the gated one
        self.client = self._client_factory(pipeline.system_prompt)
        self.pipeline = pipeline
        self._generate_covers(pipeline)
        self.config = config
        self.case_path = source if isinstance(source, Path) else None
        log.info("loaded case %s (%s) with model %s", config.case_id, config.demographics.full_name, self.client.model)

    def agent_prompt(self) -> str:
        """The prompt for an ElevenLabs agent that calls OpenAI directly (the app): the gated prompt for the
        start of the conversation, without the voice route's marker and tag rules (nothing would strip them)."""
        if self.pipeline is None:
            raise RuntimeError("No case loaded.")
        return self.pipeline.prompt_for(self.pipeline.state_manager.initial_state())

    def _generate_covers(self, pipeline: TurnPipeline) -> None:
        """Cover topics for the secrets: one cached LLM call in the background; the fallback serves until then."""
        raw = self.client.raw_client if self.client is not None else None
        if not pipeline.config.information_tiers.gated_secrets or not isinstance(raw, OpenAI):
            return
        if (os.getenv("SECRET_COVERS") or "on").strip().lower() in ("off", "0", "false", "no"):
            return

        def run() -> None:
            covers = generate_covers(pipeline.config, raw)
            pipeline.set_covers(covers)
            log.info("covers ready for %s: %s", pipeline.config.case_id, [c.topic for c in covers])

        threading.Thread(target=run, name="covers", daemon=True).start()


def case_look(data: dict[str, Any]) -> dict[str, Any] | None:
    """The part of a teacher case that Unreal uses to show the patient (VIPCase.cpp).

    Only appearance and behaviour: the diagnosis, the facts and the secrets stay here.
    Engine-format cases have no look, so Unreal keeps its default patient.
    """
    if "schema_version" not in data:
        return None
    patient = data.get("patient") or {}
    look: dict[str, Any] = {
        "case_id": data.get("case_id"),
        "character_id": data.get("character_id"),
        "patient": {k: patient[k] for k in ("name", "age", "gender") if k in patient},
        "personality": {k: v for k, v in (data.get("personality") or {}).items() if k in ("type", "mood")},
    }
    if isinstance(data.get("presentation"), dict):
        look["presentation"] = data["presentation"]
    return look


def list_cases() -> list[dict[str, Any]]:
    """Cases from the teacher UI (cases/) and the engine's mock data (engine/data/)."""
    found = []
    for folder in (TEACHER_CASES_DIR, ENGINE_DATA_DIR):
        for path in sorted(folder.glob("*.json")):
            if path.name.endswith(".schema.json"):
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                config = load_patient_config(data)
            except Exception as exc:  # invalid or unrelated JSON: list it with the error
                found.append({"case_id": path.stem, "file": path.name, "error": str(exc)[:200]})
                continue
            demo = config.demographics
            found.append({"case_id": config.case_id, "file": path.name, "name": demo.full_name, "age": demo.age})
    return found


def find_case_file(case_id: str) -> Path | None:
    for folder in (TEACHER_CASES_DIR, ENGINE_DATA_DIR):
        for path in folder.glob("*.json"):
            if path.stem == case_id:
                return path
            try:
                if json.loads(path.read_text(encoding="utf-8")).get("case_id") == case_id:
                    return path
            except (OSError, ValueError, AttributeError):
                continue
    return None


def talk_url() -> str | None:
    agent = (os.getenv("ELEVENLABS_AGENT_ID") or "").strip()
    return f"https://elevenlabs.io/app/talk-to?agent_id={agent}" if agent else None


def _case_path_from_env() -> Path:
    raw = (os.getenv("PATIENT_CASE_PATH") or "").strip()
    return Path(raw) if raw else DEFAULT_CASE_PATH


def actor_prompt(prompt: str, tail: str, face_note: str) -> dict[str, Any]:
    """``stream_reply`` keywords: the engine's prompt (case prompt, voice rules, state note), then the face note.

    The face note goes at the very end of the system prompt, or with ``VOICE_FACE_NOTE=tail``
    after the engine's tail (``ENGINE_STATE_NOTE=tail``) in one system message after the history.
    """
    if voice_turns.face_note_in_tail():
        joined = "\n\n".join(part for part in (tail, face_note) if part and part.strip())
        return {"system_prompt": prompt, "tail_system": joined or None}
    return {"system_prompt": prompt, "system_suffix": face_note, "tail_system": tail or None}


async def direct_face(face: TurnFace, future) -> None:
    """Wait for this turn's director call (running next to the reply) and send the face to Unreal.

    The turn's ``TurnFace`` adds the breathing, sends the voice's tag cues after it and drops the
    face once a later request has started (e.g. the final transcript after a speculative one).
    """
    t0 = time.perf_counter()
    direction = None
    try:
        result = await asyncio.wrap_future(future)
        direction = (result or {}).get("face")
    except Exception as exc:  # the director never raises, but never break the turn
        log.warning("director task failed: %s", exc)
    finally:
        await face.director(direction)
    if direction is None:
        return
    log.info(
        "face: %s %.2f pain=%.1f discomfort=%.2f crying=%.2f signs=%s (%.0fms)", direction["emotion"], direction["intensity"],
        direction["pain"], direction["discomfort"], direction.get("crying", 0), direction.get("signs"),
        (time.perf_counter() - t0) * 1000,
    )


def create_app(session: PatientSession | None = None, *, load_case: bool = True) -> FastAPI:
    app = FastAPI(title="VIP voice server")
    app.state.session = session or PatientSession()
    app.state.stage = StageHub()
    app.state.director_tasks = set()  # keeps running director calls referenced
    app.state.request_log = voice_turns.RequestLog()
    app.state.reply_faces = voice_turns.ReplyFaces()  # earlier replies get their face marker back in the history
    app.state.debrief_client = None  # tests inject a fake OpenAI client
    if load_case:
        try:
            app.state.session.load(_case_path_from_env())
        except LLMClientError as exc:
            if not APP_MODE:
                raise
            # First start of the app: no keys yet, the key screen asks for them
            app.state.session.source = _case_path_from_env()
            log.info("waiting for API keys: %s", exc)

    def _is_local(request: Request) -> bool:
        return request.client is not None and request.client.host in ("127.0.0.1", "::1", "testclient")

    @app.post("/director")
    async def director_route(request: Request) -> dict[str, Any]:
        """The page reports a finished student turn: {"messages": [...]}. Local only.

        Used when ElevenLabs talks to OpenAI directly (the desktop app), so /v1/chat/completions
        never runs: the patient still thinks, the turn is appraised (trust) and the face follows the
        conversation. There is no marker from our actor here, so the director's face is used.
        """
        if not _is_local(request):
            raise HTTPException(403, "local only")
        s: PatientSession = app.state.session
        body = await request.json()
        history = [m for m in body.get("messages", []) if isinstance(m, dict)]
        await app.state.stage.set_state("thinking")
        if s.pipeline is not None and s.director is not None:
            turn = s.pipeline.prepare(history, session_hint=_session_hint(body, request))
            future = s.pipeline.start_appraisal(turn)
            if future is not None:
                face = new_turn_face(s, director_pending=True, actor_pending=False)
                task = asyncio.create_task(direct_face(face, future))
                app.state.director_tasks.add(task)
                task.add_done_callback(app.state.director_tasks.discard)
        return {"ok": True, "director": s.director is not None}

    @app.post("/turn")
    async def typed_turn(request: Request) -> dict[str, Any]:
        """A typed student turn (no voice available): {"messages": [...]} -> {"reply": ...}. Local only.

        The same engine flow as a voice turn (gating, face marker, length cap, turn log), not streamed.
        """
        if not _is_local(request):
            raise HTTPException(403, "local only")
        body = await request.json()
        history = [
            {"role": m["role"], "content": m["content"]} for m in body.get("messages", [])
            if isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)
        ]
        result = await complete({"messages": history}, request)
        message = (result.get("choices") or [{}])[0].get("message") or {}
        await app.state.stage.set_state("listening")
        return {"reply": voice_turns.strip_tags(message.get("content") or "").strip() or FALLBACK_REPLY}

    def _key_status() -> dict[str, Any]:
        s: PatientSession = app.state.session
        return {
            "app": APP_MODE,
            "openai": bool(os.getenv("OPENAI_API_KEY")),
            "elevenlabs": bool(os.getenv("ELEVENLABS_API_KEY")),
            "agent": bool(os.getenv("ELEVENLABS_AGENT_ID")),
            "model": os.getenv("OPENAI_MODEL") or DEFAULT_MODEL,
            "ready": s.client is not None,
        }

    def _push_prompt() -> str | None:
        """Write the loaded case's prompt into the judge's ElevenLabs agent. Returns an error or None."""
        s: PatientSession = app.state.session
        key, agent = os.getenv("ELEVENLABS_API_KEY"), os.getenv("ELEVENLABS_AGENT_ID")
        if not (key and agent and s.client and s.pipeline):
            return None
        try:
            eleven_agent.set_prompt(key, agent, s.agent_prompt(), voice=s.voice)
        except eleven_agent.ElevenLabsError as exc:
            log.error("could not update the agent prompt: %s", exc)
            return str(exc)
        return None

    @app.get("/keys")
    def keys_status(request: Request) -> dict[str, Any]:
        """Which keys the app has (never the values). Local only."""
        if not _is_local(request):
            raise HTTPException(403, "local only")
        return _key_status()

    @app.post("/keys")
    async def keys_save(request: Request) -> dict[str, Any]:
        """Check and store the judge's keys: {"openai_key": ..., "elevenlabs_key": ...}. Local only.

        Keys left empty keep their stored value. Nothing is stored if a given key fails its check.
        """
        if not _is_local(request):
            raise HTTPException(403, "local only")
        body = await request.json()
        openai_key = str(body.get("openai_key") or "").strip()
        eleven_key = str(body.get("elevenlabs_key") or "").strip()
        model = os.getenv("OPENAI_MODEL") or DEFAULT_MODEL
        checks: dict[str, Any] = {}
        if openai_key:
            checks["openai"] = key_check.check_openai(openai_key, model)
        if eleven_key:
            checks["elevenlabs"] = key_check.check_elevenlabs(eleven_key)
        failed = {name: c["error"] for name, c in checks.items() if not c["ok"]}
        if failed:
            raise HTTPException(422, {"errors": failed})

        changes = {}
        if openai_key:
            changes["OPENAI_API_KEY"] = openai_key
        if eleven_key:
            changes["ELEVENLABS_API_KEY"] = eleven_key
        if changes:
            if APP_MODE:
                keystore.save(changes)
            os.environ.update(changes)

        result: dict[str, Any] = {"checks": checks}
        el_key, oa_key = os.getenv("ELEVENLABS_API_KEY"), os.getenv("OPENAI_API_KEY")
        if el_key and oa_key and (changes or not os.getenv("ELEVENLABS_AGENT_ID")):
            # A new OpenAI key needs a new secret, so set the agent up again then
            reuse = None if openai_key else os.getenv("ELEVENLABS_AGENT_ID")
            try:
                agent_id = eleven_agent.ensure_agent(el_key, oa_key, model, reuse)
                os.environ["ELEVENLABS_AGENT_ID"] = agent_id
                if APP_MODE:
                    keystore.save({"ELEVENLABS_AGENT_ID": agent_id})
            except eleven_agent.ElevenLabsError as exc:
                log.error("ElevenLabs agent setup failed: %s", exc)
                result["voice_error"] = str(exc)

        s: PatientSession = app.state.session
        if oa_key and s.source is not None:
            try:
                s.load(s.source)
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(422, f"keys saved, but the case could not be loaded: {exc}") from exc
            error = _push_prompt()
            if error:
                result.setdefault("voice_error", error)
        result.update(_key_status())
        return result

    @app.delete("/keys")
    def keys_forget(request: Request) -> dict[str, Any]:
        """Forget the stored keys on this computer. Local only."""
        if not _is_local(request):
            raise HTTPException(403, "local only")
        if APP_MODE:
            keystore.clear()
        for name in keystore.KEY_NAMES:
            os.environ.pop(name, None)
        app.state.session.client = None
        return _key_status()

    @app.get("/signed-url")
    def get_signed_url(request: Request) -> dict[str, Any]:
        """A fresh conversation link for the judge's ElevenLabs agent. Local only."""
        if not _is_local(request):
            raise HTTPException(403, "local only")
        key, agent = os.getenv("ELEVENLABS_API_KEY"), os.getenv("ELEVENLABS_AGENT_ID")
        if not (key and agent):
            raise HTTPException(409, "add an ElevenLabs key first")
        try:
            return {"signed_url": eleven_agent.signed_url(key, agent)}
        except eleven_agent.ElevenLabsError as exc:
            raise HTTPException(502, str(exc)) from exc

    @app.middleware("http")
    async def tunnel_guard(request: Request, call_next):
        via_tunnel = any(h in request.headers for h in TUNNEL_HEADERS)
        path = request.url.path
        if via_tunnel and path not in PUBLIC_PATHS:
            # Testers: the teacher page, after entering PUBLIC_ACCESS_CODE. Never the private routes.
            teacher_only = ("*", path) in TEACHER_ONLY_ROUTES or (request.method, path) in TEACHER_ONLY_ROUTES
            if path in PRIVATE_PATHS or teacher_only or not access_code():
                return JSONResponse({"error": "not available through the public tunnel"}, status_code=403)
            if path != "/access" and not has_access(request.cookies):
                if request.method == "GET":
                    return RedirectResponse("/access", status_code=303)
                return JSONResponse({"error": "enter the access code first"}, status_code=401)
        key = (os.getenv("ENGINE_API_KEY") or "").strip()
        if key and request.url.path.startswith("/v1/"):
            if request.headers.get("authorization", "") != f"Bearer {key}":
                return JSONResponse({"error": "unauthorized"}, status_code=401)
        return await call_next(request)

    @app.get("/health")
    def health() -> dict[str, Any]:
        s: PatientSession = app.state.session
        return {
            "ok": s.client is not None,
            "case_id": s.config.case_id if s.config else None,
            "model": s.client.model if s.client else None,
        }

    @app.get("/cases")
    def cases() -> dict[str, Any]:
        s: PatientSession = app.state.session
        return {"loaded": s.config.case_id if s.config else None, "cases": list_cases()}

    @app.post("/debrief")
    async def debrief_route(request: Request) -> dict[str, Any]:
        """Feedback on a finished interview: {"case": {...}} or {"case_id"}, "transcript", "self_assessment",
        and "part" (diagnosis, history, talk or coach) for one part only; without it, all four.

        Local/tailnet only: the result names the diagnosis and every fact of the case. The website
        asks for it through its own /api/debrief after the student has submitted their findings.
        """
        body = await request.json()
        s: PatientSession = app.state.session
        if isinstance(body.get("case"), dict):
            data = body["case"]
        elif body.get("case_id"):
            path = find_case_file(str(body["case_id"]))
            if path is None:
                raise HTTPException(404, f"case {body['case_id']!r} not found")
            data = json.loads(path.read_text(encoding="utf-8"))
        elif s.case_data is not None:
            data = s.case_data
        else:
            raise HTTPException(400, 'send {"case": {...}} or {"case_id": ...}')
        self_assessment = body.get("self_assessment") if isinstance(body.get("self_assessment"), dict) else {}
        part = body.get("part")
        if part is not None and part not in DEBRIEF_PARTS:
            raise HTTPException(400, f"part must be one of {', '.join(DEBRIEF_PARTS)}")
        try:
            if part:
                return await asyncio.to_thread(
                    grade_part, part, data, body.get("transcript"), self_assessment, client=app.state.debrief_client)
            return await asyncio.to_thread(
                grade_conversation, data, body.get("transcript"), self_assessment, client=app.state.debrief_client)
        except DebriefError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/case")
    async def load_case_route(request: Request) -> dict[str, Any]:
        """Load the case to interview next: {"case_id": "case-003"} or {"case": {...}}.

        Local/tailnet only (blocked through the tunnel). ElevenLabs' next turn uses it.
        """
        body = await request.json()
        s: PatientSession = app.state.session
        try:
            if isinstance(body.get("case"), dict):
                s.load(body["case"])
            elif body.get("case_id"):
                path = find_case_file(str(body["case_id"]))
                if path is None:
                    raise HTTPException(404, f"case {body['case_id']!r} not found")
                s.load(path)
            else:
                raise HTTPException(400, 'send {"case_id": ...} or {"case": {...}}')
        except HTTPException:
            raise
        except Exception as exc:  # validation errors, bad JSON, LLM client setup
            raise HTTPException(422, f"could not load case: {exc}") from exc
        demo = s.config.demographics
        # The MetaHuman switches to this patient's face and look, then starts with the case's mood
        await app.state.stage.set_case(s.look)
        await app.state.stage.set_emotion(s.mood, breathing=case_breathing(s.case_data))
        overrides = (os.getenv("ELEVENLABS_VOICE_OVERRIDES") or "on").strip().lower() not in ("off", "0", "false")
        result = {
            "case_id": s.config.case_id, "name": demo.full_name, "age": demo.age, "mood": s.mood,
            "agent_id": (os.getenv("ELEVENLABS_AGENT_ID") or "").strip() or None, "talk_url": talk_url(),
            # the teacher page passes this as the conversation's TTS override (voiceId, stability)
            "voice": s.voice if overrides else None,
        }
        if APP_MODE:
            # The app's agent lives in the judge's account and calls OpenAI directly: give it this case and voice
            error = _push_prompt()
            result["signed"] = True
            result["talk_url"] = None
            result["voice"] = None
            if error:
                result["voice_error"] = error
        return result

    def _via_tunnel(ws: WebSocket) -> bool:
        return any(h in ws.headers for h in TUNNEL_HEADERS)

    @app.websocket("/ws/unreal")
    async def unreal_socket(ws: WebSocket) -> None:
        """Unreal (MetaHuman) receives the patient's emotion and voice here. Local/tailnet only."""
        hub: StageHub = app.state.stage
        if _via_tunnel(ws):
            await ws.close(code=1008)
            return
        await ws.accept()
        hub.unreal.add(ws)
        log.info("unreal connected (%d)", len(hub.unreal))
        if hub.case:
            await ws.send_text(json.dumps(hub.case))
        await ws.send_text(json.dumps(hub.emotion))
        await ws.send_text(json.dumps({"type": "viewers", "count": len(hub.viewers)}))
        await hub.status()
        try:
            while True:
                message = await ws.receive()
                if message["type"] == "websocket.disconnect":
                    break
                if message.get("bytes"):  # a JPEG frame of the patient
                    hub.push_frame(message["bytes"])
                elif message.get("text"):  # a report of what the face shows, for the debug panel
                    try:
                        report = json.loads(message["text"])
                    except json.JSONDecodeError:
                        continue
                    if isinstance(report, dict) and report.get("type") == "face":
                        await hub.to_stages(json.dumps(report))
        except WebSocketDisconnect:
            pass
        finally:
            hub.unreal.discard(ws)
            log.info("unreal disconnected (%d)", len(hub.unreal))
            await hub.status()

    @app.websocket("/ws/stage")
    async def stage_socket(ws: WebSocket) -> None:
        """The teacher page sends the patient's audio here during a conversation."""
        hub: StageHub = app.state.stage
        if _via_tunnel(ws) and not has_access(ws.cookies):
            await ws.close(code=1008)
            return
        await ws.accept()
        hub.stages.add(ws)
        await ws.send_text(json.dumps({"type": "status", "unreal": len(hub.unreal)}))
        try:
            while True:
                message = json.loads(await ws.receive_text())
                kind = message.get("type")
                if kind == "audio" and isinstance(message.get("pcm_b64"), str):
                    await hub.to_unreal({
                        "type": "audio",
                        "sample_rate": int(message.get("sample_rate") or 16000),
                        "pcm_b64": message["pcm_b64"],
                        # false: lips only; the voice plays in the browser (echo cancellation needs that,
                        # and a tester elsewhere hears it there, not on the demo computer)
                        "audible": bool(message.get("audible", True)),
                    })
                elif kind == "emotion":
                    await hub.set_emotion(str(message.get("emotion", "neutral")), float(message.get("intensity", 0.6)))
                elif kind == "interrupt":
                    await hub.to_unreal({"type": "interrupt"})
                elif kind == "state":
                    await hub.set_state(str(message.get("state", "")))
                elif kind == "camera":
                    await hub.to_unreal({
                        "type": "camera",
                        "yaw": max(-90.0, min(90.0, float(message.get("yaw", 0)))),
                        "pitch": max(-45.0, min(45.0, float(message.get("pitch", 0)))),
                    })
                elif kind == "debug" and isinstance(message.get("step"), str):
                    step = message["step"].strip()[:200]
                    if step:
                        await hub.to_unreal({"type": "debug", "step": step})
        except (WebSocketDisconnect, ValueError, json.JSONDecodeError):
            pass
        finally:
            hub.stages.discard(ws)

    @app.websocket("/ws/video")
    async def video_socket(ws: WebSocket) -> None:
        """Browsers watch the patient here: binary JPEG frames from Unreal, newest first."""
        hub: StageHub = app.state.stage
        if _via_tunnel(ws) and not has_access(ws.cookies):
            await ws.close(code=1008)
            return
        await ws.accept()
        viewer = VideoViewer(ws)
        hub.viewers.add(viewer)
        await hub.viewers_changed()
        if hub.frame:
            viewer.offer(hub.frame)
        sender = asyncio.create_task(viewer.send_forever())
        try:
            while True:
                await ws.receive_text()  # nothing expected; notices when the viewer leaves
        except WebSocketDisconnect:
            pass
        finally:
            sender.cancel()
            hub.viewers.discard(viewer)
            await hub.viewers_changed()

    @app.get("/access", response_class=HTMLResponse)
    def access_form() -> str:
        return ACCESS_PAGE.format(error="")

    @app.post("/access")
    async def access_check(request: Request):
        code = (parse_qs((await request.body()).decode("utf-8", "replace")).get("code") or [""])[0].strip()
        expected = access_code()
        if not expected or not hmac.compare_digest(code.encode(), expected.encode()):
            return HTMLResponse(ACCESS_PAGE.format(error='<p class="err">That code is not right.</p>'), status_code=401)
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(ACCESS_COOKIE, access_token(expected), max_age=7 * 24 * 3600,
                            httponly=True, secure=True, samesite="lax")
        return response

    @app.get("/v1/models")
    def models() -> dict[str, Any]:
        return {"object": "list", "data": [{"id": "vip-patient", "object": "model", "owned_by": "vip"}]}

    @app.get("/prompt", response_class=PlainTextResponse)
    def prompt() -> str:
        s: PatientSession = app.state.session
        if s.client is None or s.config is None:
            raise HTTPException(503, "no case loaded")
        return s.current_system_prompt()

    @app.get("/state")
    def get_state() -> dict[str, Any]:
        """The state the last request was answered with (local/tailnet only)."""
        s: PatientSession = app.state.session
        if s.client is None or s.config is None or s.state_manager is None:
            raise HTTPException(503, "no case loaded")
        return {
            "case_id": s.config.case_id,
            "tier3_secret_count": len(s.config.information_tiers.gated_secrets),
            "covers": [{"id": c.id, "topic": c.topic} for c in s.state_manager.covers],
            **s.state_manager.state.model_dump(),
        }

    @app.post("/state/reset")
    def reset_state() -> dict[str, Any]:
        s: PatientSession = app.state.session
        if s.client is None or s.config is None or s.state_manager is None:
            raise HTTPException(503, "no case loaded")
        s.state_manager.reset()
        return {
            "case_id": s.config.case_id,
            "tier3_secret_count": len(s.config.information_tiers.gated_secrets),
            **s.state_manager.state.model_dump(),
        }

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request):
        t_request = time.perf_counter()
        return await complete(await request.json(), request, t_request=t_request)

    async def complete(body: dict[str, Any], request: Request, *, t_request: float | None = None):
        """One patient turn for an OpenAI-format request body (streamed or not)."""
        s: PatientSession = app.state.session
        # One case for the whole request, even if POST /case loads another one meanwhile
        client, pipeline = s.client, s.pipeline
        if client is None or pipeline is None:
            raise HTTPException(503, "no case loaded")
        t_request = t_request if t_request is not None else time.perf_counter()
        history = [m for m in body.get("messages", []) if isinstance(m, dict)]
        stream = bool(body.get("stream"))
        completion_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"
        created = int(time.time())
        model_name = body.get("model") or "vip-patient"
        request_log: voice_turns.RequestLog = app.state.request_log
        if voice_turns.is_silence_turn(history):
            # Turn timeout: the student said nothing. Continue once or stay quiet, never nag.
            return await silence_turn(s, client, pipeline, body, history, request, completion_id, created, model_name, stream)
        headers = dict(request.headers)
        allow_tags = voice_turns.tags_enabled()
        # Gate: state from the confirmed turns and their cached appraisals, no LLM call here. The
        # constant voice rules go right after the case prompt, before the per-turn state note
        turn: PreparedTurn = pipeline.prepare(
            history, session_hint=_session_hint(body, request), prompt_suffix=voice_turns.voice_addendum(allow_tags),
        )
        # Placeholders from earlier silence turns are not student words; the patient's earlier replies
        # show their face marker again, so the model keeps writing one
        reply_faces: voice_turns.ReplyFaces = app.state.reply_faces
        use_marker = voice_turns.marker_enabled()
        actor_history = voice_turns.without_silence(history)
        # The feeling the patient brings into this turn: the faces of their last replies, faded per turn
        # (anger fastest, sadness slowest), or the case's mood once it has worn off
        replies = [m["content"] for m in actor_history
                   if m.get("role") == "assistant" and isinstance(m.get("content"), str) and m["content"].strip()]
        past_faces = [reply_faces.face_for(text) for text in replies[-4:]] if use_marker else []
        carried = carried_feeling(past_faces, s.case_data) if any(past_faces) else None
        note_face = {**app.state.stage.emotion, **carried} if carried else app.state.stage.emotion
        previous_tags = tuple(voice_turns.spoken_tags(replies[-1])) if replies else ()
        # Then a short note with that feeling (voice and face agree)
        actor_kwargs = actor_prompt(turn.prompt, turn.tail, voice_turns.voice_now(note_face, allow_tags))
        if use_marker:
            actor_history = reply_faces.marked(actor_history)
        # The student has finished a turn: the patient thinks until the voice arrives,
        # and the director decides the face and appraises the turn (next to the reply, never delaying it)
        await app.state.stage.set_state("thinking")
        future = pipeline.start_appraisal(turn)
        # The face comes from the reply's own marker (same call as the words); the director's is the fallback
        face = new_turn_face(s, director_pending=future is not None, actor_pending=use_marker)
        if future is not None:
            task = asyncio.create_task(direct_face(face, future))
            app.state.director_tasks.add(task)
            task.add_done_callback(app.state.director_tasks.discard)

        def reply_chunks() -> Iterator[str]:
            t0 = t_request
            first = None
            parts: list[str] = []
            raw: list[str] = []
            # each kept tag also moves the face (expression.py); this never waits
            spoken = voice_turns.SpokenTextFilter(allowed=None if allow_tags else (), on_tag=face.tag)
            # <<emotion intensity discomfort>> at the start: the face goes to Unreal at once, never spoken
            marker = voice_turns.FaceMarker(on_face=face.actor, on_missing=face.actor_missing)
            upstream = _Tracked(client.stream_reply(actor_history, **actor_kwargs))
            inserted = None
            done = failed = False
            try:
                # the marker comes off before the length cap and the spoken-text filter
                for piece in pipeline.stream(turn, voice_turns.strip_marker(upstream, marker)):  # the length cap
                    raw.append(piece)
                    if not parts and inserted is None and piece.strip():
                        # a clearly emotional turn that does not start with a tag gets one (expression.py)
                        inserted = ""
                        # only for a new reaction, never the previous reply's tag again
                        tag = marker_tag(
                            marker.face, carried, previous_tags, past_faces[-1] if past_faces else None,
                        ) if allow_tags else None
                        if tag and not piece.lstrip().startswith("["):
                            inserted = tag
                            piece = spoken.insert_tag(tag) + spoken.feed(piece.lstrip())
                        else:
                            piece = spoken.feed(piece)
                    else:
                        piece = spoken.feed(piece)  # drops stage directions and unknown tags
                    if not piece:
                        continue
                    if first is None:
                        first = time.perf_counter()
                    parts.append(piece)
                    yield piece
                rest = spoken.flush()  # e.g. the words of an unclosed *emphasis*
                text = "".join(parts) + rest
                if text.strip() and not text.rstrip().endswith(_SENTENCE_END):
                    rest += "…"  # a cut direction took the cap's "…": the next turn must not look interrupted
                if rest:
                    if first is None:
                        first = time.perf_counter()
                    parts.append(rest)
                    yield rest
                done = True
            except LLMClientError as exc:
                log.error("LLM error: %s", exc)
                if not parts:
                    parts.append(FALLBACK_REPLY)
                    yield FALLBACK_REPLY
                done = failed = True
            finally:
                upstream.close()
                if not marker.decided:
                    face.actor_missing()  # stream failed or was cut before the first word
                end = time.perf_counter()
                ttft = (first - t0) * 1000 if first else None
                face_ms = round((marker.t_decided - t0) * 1000) if marker.face and marker.t_decided else None
                reply_text = "".join(parts)
                face_record = {
                    "marker": marker.face, "marker_ms": face_ms, "tag_inserted": inserted or None,
                    "source": "marker" if marker.face else "baseline" if use_marker else "director",
                }
                if use_marker and reply_text and not failed:
                    reply_faces.remember(reply_text, marker.face or baseline_marker(s.case_data))
                pipeline.finish(
                    turn, reply_text, ttft_ms=ttft, total_ms=(end - t0) * 1000, aborted=not done,
                    cut=done and not failed and not upstream.exhausted, face=face_record,
                )
                st = turn.plan.state
                log.info(
                    "turn: ttft=%s total=%.0fms | trust=%s/%s unlocked=%s stance=%s%s | face=%s%s | student: %.60s"
                    " | patient: %.80s",
                    f"{ttft:.0f}ms" if ttft is not None else "-", (end - t0) * 1000, st.trust_score,
                    st.unlock_threshold, st.unlocked_secrets, st.emotional_stance,
                    " (silence)" if turn.silence else "",
                    (f"{marker.face['emotion']} {marker.face['intensity']:.2f}" + (
                        f" d={marker.face['discomfort']:.2f}" if "discomfort" in marker.face else "")
                     + f" @{face_ms}ms") if marker.face else f"{face_record['source']} (no marker)",
                    f" +[{inserted}]" if inserted else "",
                    turn.plan.current.text if turn.plan.current else "...", reply_text,
                )
                # written here, in the threadpool, never on the event loop
                request_log.request(completion_id, body, headers, {
                    "kind": "reply", "session": turn.session, "turn_key": turn.key, "request": turn.request_id,
                })
                request_log.reply(
                    completion_id, "".join(raw), reply_text,
                    ttft_ms=round(ttft) if ttft is not None else None, total_ms=round((end - t0) * 1000),
                    face=face_record,
                )

        if not stream:
            text = "".join(reply_chunks())
            return {
                "id": completion_id, "object": "chat.completion", "created": created, "model": model_name,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            }

        def sse() -> Iterator[str]:
            def chunk(delta: dict[str, Any], finish: str | None = None) -> str:
                payload = {
                    "id": completion_id, "object": "chat.completion.chunk", "created": created, "model": model_name,
                    "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
                }
                return f"data: {json.dumps(payload)}\n\n"

            yield chunk({"role": "assistant"})
            for piece in reply_chunks():
                yield chunk({"content": piece})
            yield chunk({}, "stop")
            yield "data: [DONE]\n\n"

        return StreamingResponse(sse(), media_type="text/event-stream")

    def new_turn_face(
        s: PatientSession, *, director_pending: bool, advance: bool = True, actor_pending: bool = False,
    ) -> TurnFace:
        """A new request: its face messages go out in order, older requests' are dropped.

        ``StageHub.turn`` is the only request counter (director faces and tag cues both use it).
        A silence turn does not advance it (``advance=False``): the student said nothing, so the
        director's face for the last real turn, which may still be on its way, stays valid.
        """
        hub: StageHub = app.state.stage
        if advance:
            hub.turn += 1
        turn = hub.turn
        return TurnFace(
            hub.send_emotion, lambda: hub.emotion, s.case_data,
            is_current=lambda: hub.turn == turn, director_pending=director_pending, actor_pending=actor_pending,
        )

    async def silence_turn(
        s: PatientSession, client: ChatActorClient, pipeline: TurnPipeline, body: dict[str, Any],
        history: list[dict[str, Any]], request: Request, completion_id: str, created: int, model_name: str,
        stream: bool,
    ):
        """Continue the story with one short sentence, or call skip_turn (see voice_turns).

        Not a student turn: no ``prepare``/``finish`` (no turn log), no director call (no appraisal,
        no trust change). A continuation still uses the engine's gated prompt for this history, so a
        locked secret stays a cover.
        """
        request_log: voice_turns.RequestLog = app.state.request_log
        t0 = time.perf_counter()
        face = new_turn_face(s, director_pending=False, advance=False, actor_pending=voice_turns.marker_enabled())
        action, reason = voice_turns.silence_decision(history)
        text = None
        marker = voice_turns.FaceMarker()  # its face is sent only if the sentence is spoken
        if action == "continue":
            allow_tags = voice_turns.tags_enabled()
            face_note = voice_turns.voice_now(app.state.stage.emotion, allow_tags)

            def continuation() -> str:
                prompt, tail = pipeline.silence_prompt(history, prompt_suffix=voice_turns.voice_addendum(allow_tags))
                kwargs = actor_prompt(prompt, tail, face_note + "\n\n" + voice_turns.CONTINUATION_INSTRUCTIONS)
                # stops reading at the end of the first sentence
                messages = voice_turns.continuation_history(history)
                if voice_turns.marker_enabled():
                    messages = app.state.reply_faces.marked(messages)
                return voice_turns.first_sentence(voice_turns.strip_marker(
                    client.stream_reply(messages, **kwargs), marker,
                ))

            try:
                raw = await asyncio.to_thread(continuation)
            except LLMClientError as exc:
                log.error("LLM error on a silence turn: %s", exc)
                raw = ""
            text = voice_turns.clean_continuation(raw, allow_tags)
            if text is None:
                action, reason = "skip", f"no fitting continuation ({raw[:60]!r})"
            elif marker.face:
                face.actor(marker.face)
            else:
                face.actor_missing()  # spoken without a marker: the case's mood, calm
            if text and voice_turns.marker_enabled():
                app.state.reply_faces.remember(text, marker.face or baseline_marker(s.case_data))
            for tag in voice_turns.spoken_tags(text or ""):
                face.tag(tag)
        # nothing spoken (skip): the face stays as it is
        can_skip = voice_turns.offers_skip_turn(body)
        await asyncio.to_thread(request_log.request, completion_id, body, dict(request.headers), {
            "kind": "silence", "action": action, "reason": reason, "text": text, "skip_turn_offered": can_skip,
            "face": marker.face,
            "ms": round((time.perf_counter() - t0) * 1000),
        })
        log.info("silence turn: %s (%s)%s", action, reason, f" | patient: {text}" if text else "")
        if action == "skip" and not can_skip:
            text = ""  # the agent has no skip_turn tool: an empty reply says nothing
        if not stream:
            choice = (
                voice_turns.skip_turn_message(reason) if text is None
                else {"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}
            )
            return {"id": completion_id, "object": "chat.completion", "created": created, "model": model_name,
                    "choices": [choice]}
        if text is None:
            events = voice_turns.skip_turn_sse(completion_id, created, model_name, reason)
        else:
            events = voice_turns.text_sse(completion_id, created, model_name, [text])
        return StreamingResponse(events, media_type="text/event-stream")

    @app.api_route("/{path:path}", methods=["GET", "HEAD", "POST"], include_in_schema=False)
    async def teacher_page(path: str, request: Request) -> Response:
        """Everything else is the teacher page (for testers coming through the tunnel)."""
        transport = getattr(app.state, "teacher_transport", None)  # tests inject a fake
        async with httpx.AsyncClient(transport=transport, timeout=180) as client:  # the debrief takes a while
            try:
                upstream = await client.request(
                    request.method, f"{TEACHER_UI_URL}/{path}", params=request.query_params,
                    content=await request.body(), headers={"content-type": request.headers.get("content-type", "")},
                )
            except httpx.HTTPError:
                return JSONResponse({"error": "the teacher page is not running"}, status_code=502)
        keep = {"content-type", "cache-control", "last-modified"}
        return Response(upstream.content, status_code=upstream.status_code,
                        headers={k: v for k, v in upstream.headers.items() if k.lower() in keep})

    return app


class _Tracked:
    """Wraps the actor stream to tell whether the length cap stopped it early."""

    def __init__(self, pieces: Iterator[str]) -> None:
        self._pieces = iter(pieces)
        self.exhausted = False

    def __iter__(self) -> "_Tracked":
        return self

    def __next__(self) -> str:
        try:
            return next(self._pieces)
        except StopIteration:
            self.exhausted = True
            raise

    def close(self) -> None:
        close = getattr(self._pieces, "close", None)
        if close:
            close()


def _session_hint(body: dict[str, Any], request: Request) -> str | None:
    """A conversation id if ElevenLabs (or a test client) sends one; otherwise derived from the history."""
    extra = body.get("elevenlabs_extra_body") if isinstance(body.get("elevenlabs_extra_body"), dict) else {}
    for value in (
        request.headers.get("x-conversation-id"), extra.get("conversation_id"), extra.get("session_id"),
        body.get("conversation_id"), body.get("user_id"), body.get("user"),
    ):
        if isinstance(value, str) and value.strip():
            return value.strip()[:80]
    return None


app = create_app() if os.getenv("VOICE_SERVER_NO_AUTOLOAD") != "1" else None
