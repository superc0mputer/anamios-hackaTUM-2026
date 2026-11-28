"""Actor-only TTFT per model: the engine's real prompt and a fixed short interview, streamed via the SDK.

    python eval/ttft_models.py --case ../cases/case-100.json gpt-6-luna gpt-4.1-mini

One LLM call per model and student line (3 lines).
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

ENGINE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_DIR))

from case_adapter import load_patient_config  # noqa: E402
from covers import generate_covers  # noqa: E402
from llm_client import ChatActorClient  # noqa: E402
from prompt_builder import build_system_prompt  # noqa: E402
from state_manager import StateManager  # noqa: E402
from turns import cap_reply  # noqa: E402

LINES = [  # three short lines keep this at three calls per model
    "Hello Mr Brandt, I'm a medical student. What brings you in today?",
    "I see. Can you tell me more about the tiredness?",
    "Have you noticed any changes in your bowel habits?",
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", required=True)
    parser.add_argument("models", nargs="+")
    args = parser.parse_args()
    load_dotenv(ENGINE_DIR / ".env")
    raw = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
    config = load_patient_config(json.loads(Path(args.case).read_text(encoding="utf-8")))
    sm = StateManager(config, generate_covers(config, raw))
    prompt = build_system_prompt(config, state=sm.initial_state(), covers=sm.covers)
    for model in args.models:
        actor = ChatActorClient(prompt, model=model, client=raw, max_tokens=90)
        history: list[dict[str, str]] = []
        ttfts, words = [], []
        for line in LINES:
            history.append({"role": "user", "content": line})
            t0 = time.perf_counter()
            first = None
            parts = []
            for piece in cap_reply(actor.stream_reply(history)):
                first = first or time.perf_counter()
                parts.append(piece)
            reply = "".join(parts).strip()
            history.append({"role": "assistant", "content": reply})
            ttfts.append((first - t0) * 1000 if first else float("nan"))
            words.append(len(reply.split()))
            print(f"{model}: {ttfts[-1]:.0f} ms | {reply}", flush=True)
        print(f"== {model}: TTFT median {statistics.median(ttfts):.0f} ms, max {max(ttfts):.0f} ms, "
              f"median words {statistics.median(words)}")


if __name__ == "__main__":
    main()
