"""Cover versions for locked secrets.

A locked secret must not be invisible to the actor: if the patient knows nothing
about the topic it denies it flatly ("No, no blood") and contradicts itself once
the secret is unlocked. So per locked secret the actor gets a short *topic label*
(never the content) and a *cover*: how to stay evasive, vague or downplaying about
that topic without denying it.

Covers are generated once per case with one JSON call and cached in memory and on
disk (``engine/.cache/covers``). If the call fails, a keyword fallback picks a
generic topic label and a generic evasive cover.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from llm_client import DEFAULT_MODEL, _supports_reasoning_effort
from models import PatientConfig

log = logging.getLogger("covers")

CACHE_DIR = Path(__file__).resolve().parent / ".cache" / "covers"
GENERIC_COVER = "be vague and a little evasive, play it down or change the subject"

# Keyword -> topic label for the fallback. Labels name the area, never the content.
_FALLBACK_TOPICS: tuple[tuple[str, str], ...] = (
    (r"screening|test kit|check-up|checkup", "check-ups and tests"),
    (r"(father|mother|brother|sister|parent).{0,40}(died|death|heart attack|cancer)", "illness in your family"),
    (r"blood|bleed|stool|bowel|toilet|urine|pee", "what happens on the toilet"),
    (r"smok|cigarette|tobacco|vape", "smoking"),
    (r"drink|alcohol|beer|wine|vodka|spirits|bottle", "drinking"),
    (r"drug|cannabis|cocaine|weed", "drug use"),
    (r"dose|tablet|pill|inhaler|medic|statin|ramipril|stopped taking|ran out", "how you take your medicines"),
    (r"suicid|not wake up|end it|kill", "how low your mood really gets"),
    (r"sex|partner|affair|condom", "your private life"),
    (r"work|job|sick|boss|money|debt", "work and money worries"),
    (r"afraid|fear|terrified|frighten|worr|scared", "what you are most worried about"),
    (r"father|mother|brother|sister|wife|husband|son|daughter|family", "your family"),
)

INSTRUCTIONS = """You prepare a simulated patient for a medical history-taking exercise.
The patient has SECRETS they are not ready to share yet. For each secret write:
- "topic": a 2-5 word label for the AREA the secret is about, in everyday words, that does NOT give away the
  content (e.g. "what happens on the toilet", "smoking", "how you take your tablets", "your brother's illness").
- "cover": one short instruction (max 25 words) for how the patient answers while the secret is locked when the
  student touches this topic: a vague, downplaying hint that leaves room for a gentle follow-up question (e.g.
  play it down, "it's been a bit... different", change the subject), with one example phrase in quotes. It must
  NOT deny the fact (so it never contradicts the truth later), must NOT refuse flatly, and must NOT contain the
  secret's details.
Return only JSON: {"covers": [{"id": "...", "topic": "...", "cover": "..."}]} with the ids given."""


@dataclass(frozen=True)
class SecretCover:
    id: str
    text: str
    topic: str
    cover: str


def secret_id(index: int) -> str:
    """Same ids as evaluation_fact_ids in teacher cases (secrets-001, ...)."""
    return f"secrets-{index + 1:03d}"


def secret_ids(config: PatientConfig) -> list[str]:
    return [secret_id(i) for i in range(len(config.information_tiers.gated_secrets))]


def fallback_topic(text: str) -> str:
    lowered = text.lower()
    for pattern, topic in _FALLBACK_TOPICS:
        if re.search(pattern, lowered):
            return topic
    return "a private matter"


def fallback_covers(config: PatientConfig) -> list[SecretCover]:
    return [
        SecretCover(id=secret_id(i), text=text, topic=fallback_topic(text), cover=GENERIC_COVER)
        for i, text in enumerate(config.information_tiers.gated_secrets)
    ]


def _cache_key(config: PatientConfig) -> str:
    raw = json.dumps([config.case_id, config.information_tiers.gated_secrets], ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def parse_covers(text: str, config: PatientConfig) -> list[SecretCover] | None:
    """Merge the model's covers with the fallback; None if the output is unusable."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    items = data.get("covers") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return None
    by_id = {str(item.get("id")): item for item in items if isinstance(item, dict)}
    result = []
    for fallback in fallback_covers(config):
        item = by_id.get(fallback.id) or {}
        topic = str(item.get("topic") or "").strip()[:60] or fallback.topic
        cover = str(item.get("cover") or "").strip()[:240] or fallback.cover
        result.append(SecretCover(id=fallback.id, text=fallback.text, topic=topic, cover=cover))
    return result


_MEMORY: dict[str, list[SecretCover]] = {}


def generate_covers(
    config: PatientConfig, client: Any, *, model: str | None = None, cache_dir: Path | None = CACHE_DIR,
) -> list[SecretCover]:
    """Covers for the case's secrets: memory cache, disk cache, one LLM call, or the fallback."""
    secrets = config.information_tiers.gated_secrets
    if not secrets:
        return []
    key = _cache_key(config)
    if key in _MEMORY:
        return _MEMORY[key]
    path = cache_dir / f"{key}.json" if cache_dir else None
    if path and path.exists():
        try:
            covers = [SecretCover(**item) for item in json.loads(path.read_text(encoding="utf-8"))]
            if [c.text for c in covers] == list(secrets):
                _MEMORY[key] = covers
                return covers
        except (OSError, ValueError, TypeError):
            pass
    if client is None:
        return fallback_covers(config)
    resolved = (model or os.getenv("DIRECTOR_MODEL") or os.getenv("OPENAI_MODEL") or DEFAULT_MODEL).strip()
    listing = "\n".join(f"{sid}: {text}" for sid, text in zip(secret_ids(config), secrets))
    request: dict[str, Any] = {
        "model": resolved,
        "messages": [
            {"role": "system", "content": INSTRUCTIONS},
            {"role": "user", "content": (
                f"Patient: {config.demographics.full_name}, {config.demographics.age}. "
                f"Style: {config.affect_profile.communication_style}\n\nSECRETS\n{listing}"
            )},
        ],
        "response_format": {"type": "json_object"},
        "max_completion_tokens": 600,
    }
    if _supports_reasoning_effort(resolved):
        request["reasoning_effort"] = "none"
    try:
        response = client.chat.completions.create(**request)
        covers = parse_covers(response.choices[0].message.content, config)
    except Exception as exc:  # network, key, model errors: fall back, never break loading
        log.warning("cover generation failed: %s", exc)
        covers = None
    if covers is None:
        return fallback_covers(config)
    _MEMORY[key] = covers
    if path:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps([asdict(c) for c in covers], ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
    return covers
