"""Builds the actor's system prompt from a validated PatientConfig via Jinja2.

Facts are grouped by willingness level (GMA/IMPP role script): 1 = opening
complaint, 2 = answered fully when asked, 3 = one short sentence when asked,
4 = secret. Locked secrets are never in the prompt: the actor only gets their
topic label and a cover instruction (see covers.py). Unlocked secrets appear in
full. The per-turn part (secrets, stance, already said) comes last so the long
stable prefix can be cached by the provider.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from covers import SecretCover, fallback_covers
from models import PatientConfig
from state_manager import ConversationState

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
DEFAULT_TEMPLATE_NAME = "system_prompt.j2"
TURN_TEMPLATE_NAME = "turn_state.j2"
_MULTI_BLANK_LINE_RE = re.compile(r"\n{3,}")


@lru_cache(maxsize=4)
def _build_environment(templates_dir: Path = PROMPTS_DIR) -> Environment:
    """Create a cached Jinja2 environment for plain-text prompt templates."""
    return Environment(
        loader=FileSystemLoader(templates_dir),
        autoescape=False,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def fact_levels(config: PatientConfig) -> dict[int, list[str]]:
    """Non-secret facts by willingness level (1-3); per-fact overrides from ``fact_levels``."""
    tiers = config.information_tiers
    levels: dict[int, list[str]] = {1: [], 2: [], 3: []}
    for default, facts in ((1, tiers.spontaneous), (2, tiers.on_specific_query)):
        for fact in facts:
            fact = fact.strip()
            if fact:
                levels[int(tiers.fact_levels.get(fact, default))].append(fact)
    if not levels[1]:
        levels[1].append(config.chief_complaint)
    return levels


def _visible_covers(covers: list[SecretCover], state: ConversationState | None) -> list[SecretCover]:
    """Unlocked secrets in full; locked ones once per (topic, cover), so repeats do not hint at several."""
    unlocked = set(state.unlocked_secrets) if state is not None else set()
    seen: set[tuple[str, str]] = set()
    visible = []
    for item in covers:
        if item.id not in unlocked:
            if (item.topic, item.cover) in seen:
                continue
            seen.add((item.topic, item.cover))
        visible.append(item)
    return visible


def build_static_prompt(
    config: PatientConfig, *, template_name: str = DEFAULT_TEMPLATE_NAME, templates_dir: Path | None = None,
) -> str:
    """Role, rules and case facts: constant for a case (no secrets, no state)."""
    env = _build_environment(templates_dir or PROMPTS_DIR)
    levels = fact_levels(config)
    rendered = env.get_template(template_name).render(
        config=config, demo=config.demographics, affect=config.affect_profile, tiers=config.information_tiers,
        level1=levels[1], level2=levels[2], level3=levels[3],
    )
    return _MULTI_BLANK_LINE_RE.sub("\n\n", rendered).strip()


def build_turn_context(
    config: PatientConfig,
    *,
    state: ConversationState | None = None,
    covers: list[SecretCover] | None = None,
    templates_dir: Path | None = None,
    inner: str | None = None,
) -> str:
    """The per-turn part: private topics (cover or, once unlocked, the secret), stance, already said.

    ``inner``: the patient's inner monologue from the last turn's director call (``TurnPipeline.inner_monologue``).
    """
    env = _build_environment(templates_dir or PROMPTS_DIR)
    rendered = env.get_template(TURN_TEMPLATE_NAME).render(
        state=state,
        inner=inner or "",
        covers=_visible_covers(covers if covers is not None else fallback_covers(config), state),
        unlocked=set(state.unlocked_secrets) if state is not None else set(),
    )
    return _MULTI_BLANK_LINE_RE.sub("\n\n", rendered).strip()


def build_system_prompt(
    config: PatientConfig,
    *,
    state: ConversationState | None = None,
    covers: list[SecretCover] | None = None,
    template_name: str = DEFAULT_TEMPLATE_NAME,
    templates_dir: Path | None = None,
) -> str:
    """The whole actor prompt: the stable part, then the per-turn part (locked secrets as covers only)."""
    static = build_static_prompt(config, template_name=template_name, templates_dir=templates_dir)
    tail = build_turn_context(config, state=state, covers=covers, templates_dir=templates_dir)
    return f"{static}\n\n{tail}" if tail else static
