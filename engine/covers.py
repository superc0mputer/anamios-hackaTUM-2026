"""Cover versions for locked secrets.

A locked secret must not be invisible to the actor: if the patient knows nothing
about the topic it denies it flatly ("No, no blood") and contradicts itself once
the secret is unlocked. So per locked secret the actor gets a short *topic label*
(never the content) and a *cover*: how to stay evasive, vague or downplaying about
that topic without denying it.

Covers are generated once per case with one JSON call and cached in memory and on
disk (``engine/.cache/covers``). If the call fails, a keyword fallback picks a
generic topic label and a generic evasive cover.

Every topic and cover goes through ``check_cover`` before it reaches the prompt:
one that uses a significant word of its secret that the patient's other facts
and life story never mention (e.g. "your father's death" when only the secret
mentions the father) is replaced by the fallback.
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
from tokens import significant_tokens

log = logging.getLogger("covers")

CACHE_DIR = Path(__file__).resolve().parent / ".cache" / "covers"
COVERS_VERSION = 3  # bump when INSTRUCTIONS change: older cached covers are ignored
GENERATE_TIMEOUT_S = 20.0
PRIVATE_MATTER = "a private matter"
GENERIC_COVER = "be vague and a little evasive, play it down or change the subject"

# Keyword -> topic label for the fallback. Labels name the broad area, never the content.
_FALLBACK_TOPICS: tuple[tuple[str, str], ...] = (
    (r"screening|test kit|check-up|checkup", "check-ups and tests"),
    (r"(father|mother|brother|sister|parent).{0,40}(died|death|heart attack|cancer)", "your family"),
    (r"blood|bleed|stool|bowel|toilet|urine|pee", "going to the toilet"),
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
- "topic": a 2-4 word label for the broad AREA the secret belongs to, in everyday words, e.g. "your family",
  "your bowels", "smoking", "your tablets", "your worries". Never use a person, event, number, feeling or any
  other word or detail that appears only in the secret.
- "cover": one short instruction (max 25 words) for how the patient answers while the secret is locked when the
  student touches this topic: a vague, downplaying way of answering that leaves room for a gentle follow-up
  question (e.g. play it down, stay vague, change the subject). Describe HOW to answer; never write a line for the
  patient to say and never use quotes (the patient would repeat it word for word). It must NOT deny the fact (so
  it never contradicts the truth later), must NOT refuse flatly, and must NOT contain any word or detail of the
  secret.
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


def _stems(text: str) -> set[str]:
    return {t[:-1] if t.endswith("s") and len(t) > 4 else t for t in significant_tokens(text)}


def known_words(config: PatientConfig) -> set[str]:
    """Words the actor may use freely: level 1-3 facts, the complaint and the patient's demographics/life story."""
    tiers, demo = config.information_tiers, config.demographics
    texts = [*tiers.spontaneous, *tiers.on_specific_query, *tiers.unknowns, config.chief_complaint,
             demo.full_name, demo.occupation, demo.living_situation or ""]
    return set().union(*(_stems(t) for t in texts))


def leaked_words(text: str, secret: str, known: set[str]) -> set[str]:
    """Words of ``text`` that only the secret contains."""
    return _stems(text) & (_stems(secret) - known)


# A quoted example line inside a cover ("...: “Probably just indigestion.”"): the actor would repeat it verbatim
_QUOTED_LINE_RE = re.compile(r"\s*[:,(]?\s*(?:e\.g\.\s*|such as\s*|like\s*)?[“\"„][^”\"“]*[”\"]\s*\)?\s*")


def without_quoted_lines(text: str) -> str:
    """A cover instruction without example lines in quotes (old cached covers have them)."""
    cleaned = _QUOTED_LINE_RE.sub(" ", text).strip(" ,;:-")
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned or GENERIC_COVER


def check_cover(cover: SecretCover, known: set[str]) -> SecretCover:
    """The cover, with a leaking topic or cover text replaced by the fallback (never a secret word)."""
    topic, text = cover.topic, without_quoted_lines(cover.cover)
    if leaked_words(topic, cover.text, known):
        log.debug("cover topic %r for %s leaks %s; using the fallback", topic, cover.id,
                    sorted(leaked_words(topic, cover.text, known)))
        topic = fallback_topic(cover.text)
        if leaked_words(topic, cover.text, known):
            topic = PRIVATE_MATTER
    if leaked_words(text, cover.text, known):
        log.debug("cover for %s leaks %s; using the generic cover", cover.id,
                    sorted(leaked_words(text, cover.text, known)))
        text = GENERIC_COVER
    return SecretCover(id=cover.id, text=cover.text, topic=topic, cover=text)


def check_covers(covers: list[SecretCover], config: PatientConfig) -> list[SecretCover]:
    known = known_words(config)
    return [check_cover(c, known) for c in covers]


def fallback_covers(config: PatientConfig) -> list[SecretCover]:
    return check_covers([
        SecretCover(id=secret_id(i), text=text, topic=fallback_topic(text), cover=GENERIC_COVER)
        for i, text in enumerate(config.information_tiers.gated_secrets)
    ], config)


def _cache_key(config: PatientConfig) -> str:
    raw = json.dumps([COVERS_VERSION, config.case_id, config.information_tiers.gated_secrets], ensure_ascii=False)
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
    checked = check_covers(result, config)
    replaced = [c.id for c, ok in zip(result, checked) if (c.topic, c.cover) != (ok.topic, ok.cover)]
    if replaced:
        log.warning("covers that used secret words were replaced by the fallback: %s", replaced)
    return checked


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
            covers = check_covers(
                [SecretCover(**item) for item in json.loads(path.read_text(encoding="utf-8"))], config,
            )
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
        api = client.with_options(timeout=GENERATE_TIMEOUT_S, max_retries=1) if hasattr(client, "with_options") else client
        response = api.chat.completions.create(**request)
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
