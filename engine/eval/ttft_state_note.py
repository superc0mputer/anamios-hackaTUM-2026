"""TTFT and cached prompt tokens for the two places of the per-turn state note (ENGINE_STATE_NOTE).

Replays a recorded interview (default: the empathic/shy transcript in eval/out/new.json, padded to
15 turns) through the actor with the engine's real prompt parts, both layouts per turn in
alternating order:

    system: the note at the end of the system prompt (default)
    tail:   a constant system prompt + the note as a system message after the history

    python eval/ttft_state_note.py --case ../cases/case-100.json

Two LLM calls per turn (30 for 15 turns).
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
from llm_client import _supports_reasoning_effort  # noqa: E402
from prompt_builder import build_static_prompt, build_turn_context  # noqa: E402
from state_manager import StateManager  # noqa: E402

PADDING = [
    ("Is there anything else you'd like to tell me?", "Hm... not really, I think that's it."),
    ("How are you feeling about all of this?", "Worried, I suppose. I don't like doctors much."),
    ("Thank you. Is there anything you're hoping we can do today?", "Just find out what's going on, really."),
]


def measure(client: OpenAI, model: str, messages: list[dict]) -> tuple[float, int, int]:
    request = {"model": model, "messages": messages, "max_completion_tokens": 90, "stream": True,
               "stream_options": {"include_usage": True}}
    if _supports_reasoning_effort(model):
        request["reasoning_effort"] = "none"
    t0 = time.perf_counter()
    first = None
    usage = None
    for chunk in client.chat.completions.create(**request):
        if chunk.choices and chunk.choices[0].delta.content and first is None:
            first = time.perf_counter()
        if chunk.usage:
            usage = chunk.usage
    cached = getattr(getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0) or 0
    return ((first or time.perf_counter()) - t0) * 1000, usage.prompt_tokens if usage else 0, cached


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", required=True)
    parser.add_argument("--transcript", default=str(Path(__file__).parent / "out" / "new.json"))
    parser.add_argument("--turns", type=int, default=15)
    args = parser.parse_args()
    load_dotenv(ENGINE_DIR / ".env")
    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
    model = os.getenv("OPENAI_MODEL") or "gpt-6-luna"
    config = load_patient_config(json.loads(Path(args.case).read_text(encoding="utf-8")))
    sm = StateManager(config, generate_covers(config, client))
    run = json.loads(Path(args.transcript).read_text(encoding="utf-8"))["runs"][0]
    pairs = [(t["student"], t["patient"]) for t in run["turns"]] + PADDING
    pairs = pairs[: args.turns]
    static = build_static_prompt(config)
    rows = []
    history: list[dict] = []
    for n, (student, patient) in enumerate(pairs, start=1):
        history.append({"role": "user", "content": student})
        state = sm.plan(history, lambda key: None).state
        note = build_turn_context(config, state=state, covers=sm.covers)
        layouts = {
            "system": [{"role": "system", "content": f"{static}\n\n{note}"}, *history],
            "tail": [{"role": "system", "content": static}, *history, {"role": "system", "content": note}],
        }
        order = ["system", "tail"] if n % 2 else ["tail", "system"]
        row = {"turn": n}
        for name in order:
            ttft, prompt_tokens, cached = measure(client, model, layouts[name])
            row[name] = (round(ttft), prompt_tokens, cached)
        rows.append(row)
        print(f"turn {n:2d}: system {row['system']}  tail {row['tail']}   (ttft ms, prompt tokens, cached)", flush=True)
        history.append({"role": "assistant", "content": patient})
    late = [r for r in rows if r["turn"] >= 6]
    for name in ("system", "tail"):
        values = [r[name][0] for r in late]
        print(f"== {name}: median TTFT turns 6-{len(rows)}: {statistics.median(values):.0f} ms "
              f"(all turns {statistics.median(r[name][0] for r in rows):.0f} ms), "
              f"median cached share {statistics.median(r[name][2] / max(1, r[name][1]) for r in late):.0%}")


if __name__ == "__main__":
    main()
