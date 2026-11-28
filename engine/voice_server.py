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
    DIRECTOR, DIRECTOR_MODEL  per-turn face direction, see director.py
    VOICE_AUDIO_TAGS, VOICE_REQUEST_LOG  audio tags and raw request log, see voice_turns.py
    ELEVENLABS_VOICE_OVERRIDES  "off": POST /case returns no per-patient voice (for agents
                        that do not allow the tts.voice_id override)

Silence turns, the voice prompt addendum and the tag filter live in voice_turns.py.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse

from case_adapter import load_patient_config
from director import EMOTIONS, MAX_INTENSITY, Director
from expression import TurnFace, case_breathing, valid_breathing
from llm_client import ChatActorClient, LLMClientError
from models import PatientConfig
from prompt_builder import build_system_prompt
from voices import voice_for_case
import voice_turns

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
      "breathing": "normal|fast_shallow|laboured|slow_deep" or breaths per minute, "cue": tag}``
      (all but emotion and intensity optional; ``cue`` names the audio tag that caused it, see
      expression.py), ``{"type": "audio", "sample_rate": 16000, "pcm_b64": ...}``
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
        self.turn = 0  # counts patient turns; face messages of an older turn are dropped (expression.py)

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
        breathing: str | float | None = None,
    ) -> dict[str, Any]:
        return await self.send_emotion({
            "emotion": emotion, "intensity": intensity, "pain": pain, "discomfort": discomfort, "breathing": breathing,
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
        if isinstance(fields.get("cue"), str):
            message["cue"] = fields["cue"]
        self.emotion = message
        await self.to_unreal(message)
        return message


class PatientSession:
    """The loaded case, its system prompt and the OpenAI client."""

    def __init__(
        self, client_factory: Callable[[str], ChatActorClient] | None = None, director: Director | None = None,
    ) -> None:
        self._client_factory = client_factory or (lambda prompt: ChatActorClient(prompt))
        self.case_path: Path | None = None
        self.config: PatientConfig | None = None
        self.client: ChatActorClient | None = None
        self.mood = "neutral"
        self.case_data: dict[str, Any] | None = None  # the full case, server side only (the director reads it)
        self.look: dict[str, Any] | None = None  # what Unreal needs to show this patient
        self.voice: dict[str, Any] | None = None  # ElevenLabs voice for this patient (voices.py)
        self.director = director if director is not None else (Director() if Director.enabled() else None)

    def load(self, source: Path | dict[str, Any]) -> None:
        """Load a case (engine format or teacher-UI format) from a path or a dict."""
        data = source if isinstance(source, dict) else json.loads(Path(source).read_text(encoding="utf-8"))
        config = load_patient_config(data)
        self.mood = str((data.get("personality") or {}).get("mood") or "neutral")
        self.case_data = data
        self.look = case_look(data)
        self.voice = voice_for_case(data)
        prompt = build_system_prompt(config)
        self.client = self._client_factory(prompt)
        self.config = config
        self.case_path = source if isinstance(source, Path) else None
        log.info("loaded case %s (%s) with model %s", config.case_id, config.demographics.full_name, self.client.model)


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


async def direct_face(session: PatientSession, face: TurnFace, history: list[dict[str, Any]]) -> None:
    """Ask the director how the face reacts to this turn and send it to Unreal (through the turn's
    TurnFace, which adds the breathing and sends the voice's tag cues after it)."""
    if session.director is None:
        return
    t0 = time.perf_counter()
    direction = None
    try:
        direction = await asyncio.to_thread(session.director.direct, session.case_data, history)
    finally:
        await face.director(direction)
    if direction is None:
        return
    log.info(
        "face: %s %.2f pain=%.1f discomfort=%.2f (%.0fms)", direction["emotion"], direction["intensity"],
        direction["pain"], direction["discomfort"], (time.perf_counter() - t0) * 1000,
    )


def create_app(session: PatientSession | None = None, *, load_case: bool = True) -> FastAPI:
    app = FastAPI(title="VIP voice server")
    app.state.session = session or PatientSession()
    app.state.stage = StageHub()
    app.state.director_tasks = set()  # keeps running director calls referenced
    app.state.request_log = voice_turns.RequestLog()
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
        await app.state.stage.set_emotion(s.mood, breathing=case_breathing(s.case_data))
        overrides = (os.getenv("ELEVENLABS_VOICE_OVERRIDES") or "on").strip().lower() not in ("off", "0", "false")
        return {
            "case_id": s.config.case_id, "name": demo.full_name, "age": demo.age, "mood": s.mood,
            "agent_id": (os.getenv("ELEVENLABS_AGENT_ID") or "").strip() or None, "talk_url": talk_url(),
            # the teacher page passes this as the conversation's TTS override (voiceId, stability)
            "voice": s.voice if overrides else None,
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
        if s.client is None:
            raise HTTPException(503, "no case loaded")
        return s.client.system_prompt

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request):
        s: PatientSession = app.state.session
        if s.client is None:
            raise HTTPException(503, "no case loaded")
        body = await request.json()
        history = [m for m in body.get("messages", []) if isinstance(m, dict)]
        stream = bool(body.get("stream"))
        completion_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"
        created = int(time.time())
        model_name = body.get("model") or "vip-patient"
        request_log: voice_turns.RequestLog = app.state.request_log
        if voice_turns.is_silence_turn(history):
            # Turn timeout: the student said nothing. Continue once or stay quiet, never nag.
            return await silence_turn(s, body, history, request, completion_id, created, model_name, stream)
        headers = dict(request.headers)
        # Placeholders from earlier silence turns are not student words
        history = voice_turns.without_silence(history)
        allow_tags = voice_turns.tags_enabled()
        # Constant voice rules after the system prompt, then a short note with the face the director
        # chose last turn (voice and face agree); the constant part stays a cached prefix
        suffix, tail = voice_turns.prompt_parts(
            voice_turns.voice_addendum(allow_tags), voice_turns.voice_now(app.state.stage.emotion, allow_tags),
        )
        # The student has finished a turn: the patient thinks until the voice arrives,
        # and the director decides the face for the answer (next to the reply, never delaying it)
        await app.state.stage.set_state("thinking")
        face = new_turn_face(s, director_pending=s.director is not None)
        if s.director is not None:
            task = asyncio.create_task(direct_face(s, face, history))
            app.state.director_tasks.add(task)
            task.add_done_callback(app.state.director_tasks.discard)

        def reply_chunks() -> Iterator[str]:
            t0 = time.perf_counter()
            first = None
            parts: list[str] = []
            raw: list[str] = []
            # each kept tag also moves the face (expression.py); this never waits
            spoken = voice_turns.SpokenTextFilter(allowed=None if allow_tags else (), on_tag=face.tag)
            try:
                for piece in s.client.stream_reply(history, system_suffix=suffix, tail_system=tail):
                    raw.append(piece)
                    piece = spoken.feed(piece)  # drops stage directions and unknown tags
                    if not piece:
                        continue
                    if first is None:
                        first = time.perf_counter()
                    parts.append(piece)
                    yield piece
                rest = spoken.flush()  # e.g. the words of an unclosed *emphasis*
                if rest:
                    parts.append(rest)
                    yield rest
            except LLMClientError as exc:
                log.error("LLM error: %s", exc)
                if not parts:
                    parts.append(FALLBACK_REPLY)
                    yield FALLBACK_REPLY
            finally:
                end = time.perf_counter()
                ttft = (first - t0) * 1000 if first else None
                student = next((m.get("content") for m in reversed(history) if m.get("role") == "user"), "")
                log.info(
                    "turn: ttft=%s total=%.0fms | student: %.60s | patient: %.80s",
                    f"{ttft:.0f}ms" if ttft is not None else "-", (end - t0) * 1000, student, "".join(parts),
                )
                # written here, in the threadpool, never on the event loop
                request_log.request(completion_id, body, headers, {"kind": "reply"})
                request_log.reply(
                    completion_id, "".join(raw), "".join(parts),
                    ttft_ms=round(ttft) if ttft is not None else None, total_ms=round((end - t0) * 1000),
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

    def new_turn_face(s: PatientSession, *, director_pending: bool) -> TurnFace:
        """A new patient turn: its face messages go out in order, older turns' are dropped."""
        hub: StageHub = app.state.stage
        hub.turn += 1
        turn = hub.turn
        return TurnFace(
            hub.send_emotion, lambda: hub.emotion, s.case_data,
            is_current=lambda: hub.turn == turn, director_pending=director_pending,
        )

    async def silence_turn(
        s: PatientSession, body: dict[str, Any], history: list[dict[str, Any]], request: Request,
        completion_id: str, created: int, model_name: str, stream: bool,
    ):
        """Continue the story with one short sentence, or call skip_turn (see voice_turns)."""
        request_log: voice_turns.RequestLog = app.state.request_log
        t0 = time.perf_counter()
        face = new_turn_face(s, director_pending=False)
        action, reason = voice_turns.silence_decision(history)
        text = None
        if action == "continue":
            allow_tags = voice_turns.tags_enabled()
            suffix, tail = voice_turns.prompt_parts(
                voice_turns.voice_addendum(allow_tags),
                voice_turns.voice_now(app.state.stage.emotion, allow_tags) + "\n\n" + voice_turns.CONTINUATION_INSTRUCTIONS,
            )
            try:
                # stops reading at the end of the first sentence
                raw = await asyncio.to_thread(lambda: voice_turns.first_sentence(s.client.stream_reply(
                    voice_turns.continuation_history(history), system_suffix=suffix, tail_system=tail,
                )))
            except LLMClientError as exc:
                log.error("LLM error on a silence turn: %s", exc)
                raw = ""
            text = voice_turns.clean_continuation(raw, allow_tags)
            if text is None:
                action, reason = "skip", f"no fitting continuation ({raw[:60]!r})"
            for tag in voice_turns.spoken_tags(text or ""):
                face.tag(tag)
        can_skip = voice_turns.offers_skip_turn(body)
        await asyncio.to_thread(request_log.request, completion_id, body, dict(request.headers), {
            "kind": "silence", "action": action, "reason": reason, "text": text, "skip_turn_offered": can_skip,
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

    return app


app = create_app() if os.getenv("VOICE_SERVER_NO_AUTOLOAD") != "1" else None
