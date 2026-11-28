"""See exactly what Unreal receives: connect to /ws/unreal like the MetaHuman does and log every message.

Usage (from engine/, with the voice server running):
    .venv/bin/python tools/unreal_probe.py                                  # listen until Ctrl+C
    .venv/bin/python tools/unreal_probe.py --case case-103 \\
        --say "Hello, what brings you in?" --say "How long has that been going on?" --say "..."

``--say`` sends text turns to /v1/chat/completions the way ElevenLabs does (full history, streamed),
so the face, breathing and tag cues of a scripted conversation can be checked without ElevenLabs
or Unreal. "..." is a silence turn (turn timeout). Every message is printed with the time since
start and appended to --log (JSONL; audio is summarised, not stored).

Reads ENGINE_API_KEY from engine/.env for /v1/* (as the ElevenLabs agent sends it).
"""

from __future__ import annotations

import argparse
import json
import os
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from websockets.sync.client import connect

ENGINE_DIR = Path(__file__).resolve().parents[1]


def summarise(message: dict[str, Any]) -> dict[str, Any]:
    """The message as logged: audio without its samples, the case without the full look."""
    if message.get("type") == "audio":
        b64 = message.get("pcm_b64") or ""
        return {"type": "audio", "sample_rate": message.get("sample_rate"), "samples": len(b64) * 3 // 8}
    if message.get("type") == "case":
        case = message.get("case") or {}
        return {"type": "case", "case_id": case.get("case_id"), "character_id": case.get("character_id"),
                "presentation": case.get("presentation")}
    return message


class Probe:
    def __init__(self, ws_url: str, log_path: Path | None) -> None:
        self.ws_url, self.log_path = ws_url, log_path
        self.t0 = time.time()
        self.messages: list[dict[str, Any]] = []
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._listen, daemon=True)

    def record(self, kind: str, data: dict[str, Any]) -> None:
        entry = {"t": round(time.time() - self.t0, 3), "kind": kind, **data}
        self.messages.append(entry)
        print(f"+{entry['t']:7.3f}s  {kind:<8} {json.dumps(data, ensure_ascii=False)}", flush=True)
        if self.log_path:
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"ts": round(time.time(), 3), **entry}, ensure_ascii=False) + "\n")

    def _listen(self) -> None:
        with connect(self.ws_url, open_timeout=10) as ws:
            self._ready.set()
            while not self._stop.is_set():
                try:
                    text = ws.recv(timeout=0.2)
                except TimeoutError:
                    continue
                try:
                    message = json.loads(text)
                except ValueError:
                    self.record("unreal", {"raw": str(text)[:200]})
                    continue
                self.record("unreal", summarise(message))

    def start(self) -> None:
        self._thread.start()
        if not self._ready.wait(10):
            raise SystemExit(f"could not connect to {self.ws_url}")

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)


def load_case(server: str, case_id: str) -> dict[str, Any]:
    request = urllib.request.Request(
        f"{server}/case", data=json.dumps({"case_id": case_id}).encode(), method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def say(server: str, key: str, history: list[dict[str, Any]]) -> tuple[str, list[str], float | None]:
    """One turn as ElevenLabs sends it; returns (reply text, tool calls, seconds to first text)."""
    body = {"model": "vip-patient", "stream": True, "messages": history,
            "tools": [{"type": "function", "function": {"name": "skip_turn", "parameters": {"type": "object"}}}]}
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(
        f"{server}/v1/chat/completions", data=json.dumps(body).encode(), method="POST", headers=headers,
    )
    text, tools, first, t0 = [], [], None, time.time()
    with urllib.request.urlopen(request, timeout=60) as response:
        for raw in response:
            line = raw.decode().strip()
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            delta = json.loads(line[6:])["choices"][0]["delta"]
            if delta.get("content"):
                first = first if first is not None else time.time() - t0
                text.append(delta["content"])
            for call in delta.get("tool_calls") or []:
                tools.append(call["function"]["name"])
    return "".join(text), tools, first


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--server", default="http://127.0.0.1:8787")
    parser.add_argument("--case", help="case id to load first (POST /case)")
    parser.add_argument("--say", action="append", default=[], help="a student turn; '...' is silence")
    parser.add_argument("--pause", type=float, default=3.0, help="seconds between turns (cues and director arrive)")
    parser.add_argument("--log", type=Path, default=ENGINE_DIR / "logs" / "unreal_probe.jsonl")
    args = parser.parse_args()
    load_dotenv(ENGINE_DIR / ".env")
    args.log.parent.mkdir(parents=True, exist_ok=True)
    ws_url = args.server.replace("http://", "ws://").replace("https://", "wss://") + "/ws/unreal"
    probe = Probe(ws_url, args.log)
    probe.start()
    try:
        if args.case:
            result = load_case(args.server, args.case)
            probe.record("case", {"case_id": result.get("case_id"), "voice": (result.get("voice") or {}).get("name")})
        history: list[dict[str, Any]] = [{"role": "system", "content": "(ElevenLabs prompt, ignored by the engine)"}]
        for line in args.say:
            history.append({"role": "user", "content": line})
            probe.record("student", {"text": line})
            reply, tools, first = say(args.server, os.getenv("ENGINE_API_KEY", "").strip(), history)
            probe.record("patient", {"text": reply, "tools": tools, "first_text_s": round(first, 3) if first else None})
            if reply:
                history.append({"role": "assistant", "content": reply})
            time.sleep(args.pause)
        if not args.say:
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        probe.stop()


if __name__ == "__main__":
    main()
