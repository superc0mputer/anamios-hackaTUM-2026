"""Voice server: lets ElevenLabs Agents use this engine as its "custom LLM".

ElevenLabs does speech-to-text, turn-taking and text-to-speech. On every patient
turn it calls ``POST /v1/chat/completions`` (OpenAI format, streamed) with the
full conversation so far. We ignore its system message, put our patient system
prompt (built from the case by ``prompt_builder``) in front, ask the OpenAI model
through ``ChatActorClient.stream_reply`` and stream the reply straight back.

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
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from openai import OpenAI

from case_adapter import load_patient_config
from covers import fallback_covers, generate_covers
from director import BREATHING, EMOTIONS, MAX_INTENSITY, Director
from llm_client import ChatActorClient, LLMClientError
from models import PatientConfig
from turns import LOG_DIR, PreparedTurn, TurnPipeline

load_dotenv()
log = logging.getLogger("voice_server")
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")

ENGINE_DATA_DIR = Path(__file__).resolve().parent / "data"
TEACHER_CASES_DIR = Path(__file__).resolve().parents[1] / "cases"
DEFAULT_CASE_PATH = ENGINE_DATA_DIR / "mock_gerhard_mueller.json"
FALLBACK_REPLY = "Sorry... could you say that again?"
# Requests that come through a Cloudflare tunnel carry these headers.
TUNNEL_HEADERS = ("cf-connecting-ip", "cf-ray")
# Routes reachable through the public tunnel (everything else is local/tailnet only).
PUBLIC_PATHS = {"/v1/chat/completions", "/v1/models", "/health"}
# What the patient is doing in the conversation (Unreal's SetAttention, #37).
ATTENTION_STATES = {"listening", "thinking", "idle"}


class StageHub:
    """Relays the patient's voice and emotion from the browser to Unreal (the MetaHuman).

    * ``/ws/unreal``: Unreal connects here and receives JSON messages
      ``{"type": "case", "case": {...}}`` (who the patient is and how they look, see ``case_look``),
      ``{"type": "emotion", "emotion": ..., "intensity": 0-2, "pain": 0-10, "discomfort": 0-1,
      "breathing": "normal|fast_shallow|laboured|slow_deep"}`` (pain, discomfort and breathing optional), ``{"type": "audio", "sample_rate": 16000, "pcm_b64": ...}``
      (mono 16-bit PCM), ``{"type": "state", "state": "listening|thinking|idle"}`` and
      ``{"type": "interrupt"}``.
    * ``/ws/stage``: the teacher page connects here while a conversation runs and sends
      the patient's audio chunks from the ElevenLabs SDK. It is told how many Unreal
      clients listen, so it can mute its own playback while the MetaHuman speaks.
    """

    def __init__(self) -> None:
        self.unreal: set[WebSocket] = set()
        self.stages: set[WebSocket] = set()
        self.emotion: dict[str, Any] = {"type": "emotion", "emotion": "neutral", "intensity": 0.6}
        self.case: dict[str, Any] | None = None  # last case message, replayed when Unreal (re)connects

    async def to_unreal(self, message: dict[str, Any]) -> None:
        text = json.dumps(message)
        for ws in list(self.unreal):
            try:
                await ws.send_text(text)
            except Exception:  # closed socket: forget it
                self.unreal.discard(ws)

    async def status(self) -> None:
        text = json.dumps({"type": "status", "unreal": len(self.unreal)})
        for ws in list(self.stages):
            try:
                await ws.send_text(text)
            except Exception:
                self.stages.discard(ws)

    async def set_case(self, look: dict[str, Any] | None) -> None:
        self.case = {"type": "case", "case": look} if look else None
        if self.case:
            await self.to_unreal(self.case)

    async def set_state(self, state: str) -> None:
        if state in ATTENTION_STATES:
            await self.to_unreal({"type": "state", "state": state})

    async def set_emotion(
        self, emotion: str, intensity: float = 0.6, *, pain: float | None = None, discomfort: float | None = None,
        breathing: str | None = None,
    ) -> None:
        emotion = emotion if emotion in EMOTIONS else "neutral"
        message: dict[str, Any] = {
            "type": "emotion", "emotion": emotion, "intensity": max(0.0, min(MAX_INTENSITY, intensity)),
        }
        if pain is not None:
            message["pain"] = max(0.0, min(10.0, pain))
        if discomfort is not None:
            message["discomfort"] = max(0.0, min(1.0, discomfort))
        if breathing in BREATHING:
            message["breathing"] = breathing
        self.emotion = message
        await self.to_unreal(message)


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
        self.config: PatientConfig | None = None
        self.client: ChatActorClient | None = None
        self.pipeline: TurnPipeline | None = None
        self.log_folder = log_folder if (os.getenv("TURN_LOG") or "on").lower() not in ("off", "0", "false") else None
        self.mood = "neutral"
        self.case_data: dict[str, Any] | None = None  # the full case, server side only (the director reads it)
        self.look: dict[str, Any] | None = None  # what Unreal needs to show this patient
        self.director = director if director is not None else (Director() if Director.enabled() else None)

    @property
    def state_manager(self):
        return self.pipeline.state_manager if self.pipeline is not None else None

    def current_system_prompt(self) -> str:
        """The system prompt for the last state seen (the next request rebuilds it from its history)."""
        if self.pipeline is None:
            raise RuntimeError("No case loaded.")
        return self.pipeline.prompt_for(self.pipeline.state)

    def load(self, source: Path | dict[str, Any]) -> None:
        """Load a case (engine format or teacher-UI format) from a path or a dict."""
        data = source if isinstance(source, dict) else json.loads(Path(source).read_text(encoding="utf-8"))
        config = load_patient_config(data)
        self.mood = str((data.get("personality") or {}).get("mood") or "neutral")
        self.case_data = data
        self.look = case_look(data)
        pipeline = TurnPipeline(
            config, data, director=self.director, covers=fallback_covers(config), log_folder=self.log_folder,
        )
        self.client = self._client_factory(pipeline.prompt_for(pipeline.state))
        self.pipeline = pipeline
        self._generate_covers(pipeline)
        self.config = config
        self.case_path = source if isinstance(source, Path) else None
        log.info("loaded case %s (%s) with model %s", config.case_id, config.demographics.full_name, self.client.model)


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


async def direct_face(hub: StageHub, future, is_newest: Callable[[], bool] = lambda: True) -> None:
    """Wait for this turn's director call (running next to the reply) and send the face to Unreal.

    ``is_newest`` is False once a later request arrived (e.g. the final transcript after a
    speculative partial one); a late face from an older request is then dropped.
    """
    t0 = time.perf_counter()
    try:
        result = await asyncio.wrap_future(future)
    except Exception as exc:  # the director never raises, but never break the turn
        log.warning("director task failed: %s", exc)
        return
    direction = (result or {}).get("face")
    if direction is None or not is_newest():
        return
    await hub.set_emotion(
        direction["emotion"], direction["intensity"], pain=direction["pain"], discomfort=direction["discomfort"],
        breathing=direction.get("breathing"),
    )
    log.info(
        "face: %s %.2f pain=%.1f discomfort=%.2f (%.0fms)", direction["emotion"], direction["intensity"],
        direction["pain"], direction["discomfort"], (time.perf_counter() - t0) * 1000,
    )


def create_app(session: PatientSession | None = None, *, load_case: bool = True) -> FastAPI:
    app = FastAPI(title="VIP voice server")
    app.state.session = session or PatientSession()
    app.state.stage = StageHub()
    app.state.director_tasks = set()  # keeps running director calls referenced
    app.state.face_request = 0  # number of the newest chat request; older requests' faces are dropped
    if load_case:
        app.state.session.load(_case_path_from_env())

    @app.middleware("http")
    async def tunnel_guard(request: Request, call_next):
        via_tunnel = any(h in request.headers for h in TUNNEL_HEADERS)
        if via_tunnel and request.url.path not in PUBLIC_PATHS:
            return JSONResponse({"error": "not available through the public tunnel"}, status_code=403)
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
        await app.state.stage.set_emotion(s.mood)
        return {
            "case_id": s.config.case_id, "name": demo.full_name, "age": demo.age, "mood": s.mood,
            "agent_id": (os.getenv("ELEVENLABS_AGENT_ID") or "").strip() or None, "talk_url": talk_url(),
        }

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
        await hub.status()
        try:
            while True:
                await ws.receive_text()  # nothing expected from Unreal; keeps the socket open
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
        if _via_tunnel(ws):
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
                    })
                elif kind == "emotion":
                    await hub.set_emotion(str(message.get("emotion", "neutral")), float(message.get("intensity", 0.6)))
                elif kind == "interrupt":
                    await hub.to_unreal({"type": "interrupt"})
                elif kind == "state":
                    await hub.set_state(str(message.get("state", "")))
        except (WebSocketDisconnect, ValueError, json.JSONDecodeError):
            pass
        finally:
            hub.stages.discard(ws)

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
        s: PatientSession = app.state.session
        # One case for the whole request, even if POST /case loads another one meanwhile
        client, pipeline = s.client, s.pipeline
        if client is None or pipeline is None:
            raise HTTPException(503, "no case loaded")
        t_request = time.perf_counter()
        body = await request.json()
        history = [m for m in body.get("messages", []) if isinstance(m, dict)]
        # Gate: state from the confirmed turns and their cached appraisals, no LLM call here
        turn: PreparedTurn = pipeline.prepare(history, session_hint=_session_hint(body, request))
        # The student has finished a turn: the patient thinks until the voice arrives,
        # and the director decides the face and appraises the turn (next to the reply, never delaying it)
        await app.state.stage.set_state("thinking")
        app.state.face_request += 1
        number = app.state.face_request
        future = pipeline.start_appraisal(turn)
        if future is not None:
            task = asyncio.create_task(
                direct_face(app.state.stage, future, lambda: app.state.face_request == number),
            )
            app.state.director_tasks.add(task)
            task.add_done_callback(app.state.director_tasks.discard)
        stream = bool(body.get("stream"))
        completion_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"
        created = int(time.time())
        model_name = body.get("model") or "vip-patient"

        def reply_chunks() -> Iterator[str]:
            t0 = t_request
            first = None
            parts: list[str] = []
            upstream = _Tracked(
                client.stream_reply(history, system_prompt=turn.prompt, tail_system=turn.tail or None),
            )
            done = failed = False
            try:
                for piece in pipeline.stream(turn, upstream):
                    if first is None:
                        first = time.perf_counter()
                    parts.append(piece)
                    yield piece
                done = True
            except LLMClientError as exc:
                log.error("LLM error: %s", exc)
                if not parts:
                    parts.append(FALLBACK_REPLY)
                    yield FALLBACK_REPLY
                done = failed = True
            finally:
                upstream.close()
                end = time.perf_counter()
                ttft = (first - t0) * 1000 if first else None
                reply_text = "".join(parts)
                pipeline.finish(
                    turn, reply_text, ttft_ms=ttft, total_ms=(end - t0) * 1000, aborted=not done,
                    cut=done and not failed and not upstream.exhausted,
                )
                st = turn.plan.state
                log.info(
                    "turn: ttft=%s total=%.0fms | trust=%s/%s unlocked=%s stance=%s%s | student: %.60s | patient: %.80s",
                    f"{ttft:.0f}ms" if ttft is not None else "-", (end - t0) * 1000, st.trust_score,
                    st.unlock_threshold, st.unlocked_secrets, st.emotional_stance,
                    " (silence)" if turn.silence else "", turn.plan.current.text if turn.plan.current else "...",
                    reply_text,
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
