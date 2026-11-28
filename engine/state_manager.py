"""Conversation state and secret gating (level-4 facts), rebuilt from the history on every request.

ElevenLabs sends the whole conversation every turn, including speculative early
requests that may be thrown away. So the state is never mutated per request:
it is a pure fold over the *confirmed* student turns (every student turn except
the one being answered now), each scored by the appraisal that the director
returned for it. Appraisals are cached by (turn index, normalised student text,
earlier student turns), so a duplicate or speculative request never counts twice.

Trust and unlocks from turn N apply from turn N+1: the patient hints first and
reveals on the follow-up. The reply path never waits for an appraisal; a missing
one (still running or failed) only gets the regex hint, which can never unlock.

Trust (0-100) moves in small, code-computed steps. Open exploration of the
patient's own concerns counts most (3x empathy, as in the CMU Adaptive Virtual
Patient); jargon, chains of closed questions, rushing and judgement lower it. A
secret unlocks when the student asks about (or clearly invites) its topic on a
turn that ends at or above the persona's threshold.

Silence turns (a user message that is only dots, e.g. ElevenLabs' "..." after the
turn timeout) are not student turns: no appraisal, no trust change.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from covers import SecretCover, fallback_covers, secret_ids
from models import PatientConfig
from tokens import significant_tokens

EmotionalStance = Literal["defensive", "guarded", "neutral", "warming_up", "open"]
TransitionSource = Literal["heuristic", "llm", "none"]

# Start trust and unlock threshold by cooperation level (0-100 scale).
_COOPERATION_DEFAULTS: dict[str, tuple[int, int, EmotionalStance]] = {
    "high": (10, 28, "neutral"),
    "moderate": (5, 30, "guarded"),
    "low": (0, 40, "guarded"),
}

# Per-turn trust weights. Exploration is weighted 3x empathy (AVP); one turn moves trust by +7 at most.
# Warm checklist questions are neutral; only cold chains of closed questions cost trust.
W_EXPLORE_OPEN = 6
W_EXPLORE_CLOSED = 4  # exploring follow-up asked as a closed or two-part question
W_OPEN = 2
W_EMPATHY = 2  # in a row: 2, 2, 1, 1, then 0 (stock phrases wear off)
W_PURPOSE = 2
W_MULTIPLE = -1  # unless the tone is warm
W_LEADING = -1
W_JARGON_EACH = -2
W_JARGON_CAP = -4
W_CLOSED_CHAIN = -2  # third closed/multiple question in a row, not warm and without exploration or empathy
W_INTERRUPTED = -2
W_OFF_ROLE = -3
W_TONE = {"warm": 1, "neutral": 0, "rushed": -3, "judgemental": -8, "rude": -10}
MAX_UP = 7
MAX_DOWN = -12
# The regex hint (instant, no LLM) is tiny and never unlocks anything.
HINT_UP_CAP = 2
HINT_DOWN_CAP = -6

_SILENCE_RE = re.compile(r"^[\s.…·,;:!?\-–—]*$")
_NORMALISE_RE = re.compile(r"[^\wäöüß]+", re.IGNORECASE)
_SENTENCE_END = (".", "!", "?", "…", '"', "'", "”", "’", ")")


def is_silence(text: Any) -> bool:
    """True for a user message that is only dots/whitespace (ElevenLabs' turn timeout sends "...")."""
    return not isinstance(text, str) or bool(_SILENCE_RE.match(text))


def normalise(text: str) -> str:
    return _NORMALISE_RE.sub(" ", text.lower()).strip()


_TRIVIAL_UTTERANCES = frozenset({
    "hi", "hello", "hey", "hallo", "guten tag", "guten morgen", "good morning",
    "good afternoon", "ok", "okay", "yes", "no", "ja", "nein", "thanks",
    "thank you", "danke", "danke schön", "sure", "alright", "alles klar",
})

_VALIDATION_PATTERNS = (
    re.compile(r"\bi can see (?:that )?(?:this|it)\b.{0,40}\b(?:hard|difficult|stress\w*|worr\w*|scary|overwhelming|heavy|lot)\b", re.IGNORECASE),
    re.compile(r"\bthat sounds (?:really |very )?(?:hard|tough|scary|stressful|difficult|overwhelming|exhausting)\b", re.IGNORECASE),
    re.compile(r"\bi hear you\b", re.IGNORECASE),
    re.compile(r"\bcompletely understandable\b", re.IGNORECASE),
    re.compile(r"\bmakes (?:total |complete )?sense that you\b", re.IGNORECASE),
    re.compile(r"\bi understand how (?:hard|scary|stressful|worrying)\b", re.IGNORECASE),
    re.compile(r"\bmust be (?:really )?(?:hard|scary|stressful|frightening)\b", re.IGNORECASE),
    re.compile(r"\bich merke\b.{0,45}\b(?:belastet|schwer|angst|sorgen|stress|mitnimmt)\b", re.IGNORECASE),
    re.compile(r"\bdas klingt\b.{0,30}\b(?:schwer|belastend|beängstigend|anstrengend|schlimm)\b", re.IGNORECASE),
    re.compile(r"\bkann (?:ich )?(?:gut )?verstehen\b", re.IGNORECASE),
    re.compile(r"\bvöllig verständlich\b", re.IGNORECASE),
    re.compile(r"\bes ist (?:ganz )?normal\b.{0,35}\b(?:angst|sorgen)\b", re.IGNORECASE),
    re.compile(r"\bdas muss (?:sehr )?(?:schwer|belastend|beängstigend)\b", re.IGNORECASE),
)

_SAFETY_TIME_PATTERNS = (
    re.compile(r"\btake your time\b", re.IGNORECASE),
    re.compile(r"\bno rush\b", re.IGNORECASE),
    re.compile(r"\bsafe space\b", re.IGNORECASE),
    re.compile(r"\bconfidential\b", re.IGNORECASE),
    re.compile(r"\bnot here to judge\b", re.IGNORECASE),
    re.compile(r"\bwon['’]t judge\b", re.IGNORECASE),
    re.compile(r"\bonly share what you['’]re comfortable\b", re.IGNORECASE),
    re.compile(r"\bnehmen sie sich (?:gerne )?(?:alle )?zeit\b", re.IGNORECASE),
    re.compile(r"\bkein stress\b", re.IGNORECASE),
    re.compile(r"\bkeine eile\b", re.IGNORECASE),
    re.compile(r"\bunter uns\b", re.IGNORECASE),
    re.compile(r"\bschweigepflicht\b", re.IGNORECASE),
    re.compile(r"\bvertraulich\b", re.IGNORECASE),
    re.compile(r"\bverurteile sie nicht\b", re.IGNORECASE),
    re.compile(r"\bohne vorwurf\b", re.IGNORECASE),
)

_WORRY_INQUIRY_PATTERNS = (
    re.compile(r"\bwhat (?:are you most worried|worries you|scares you|frightens you|is on your mind)\b", re.IGNORECASE),
    re.compile(r"\bhow (?:are you feeling|does that make you feel|are you coping)\b", re.IGNORECASE),
    re.compile(r"\bis there anything (?:you['’]re worried|else weighing|bothering you)\b", re.IGNORECASE),
    re.compile(r"\bwovor haben sie\b.{0,25}\bangst\b", re.IGNORECASE),
    re.compile(r"\bwas macht ihnen\b.{0,25}\bsorgen\b", re.IGNORECASE),
    re.compile(r"\bwas belastet sie\b", re.IGNORECASE),
    re.compile(r"\bwie geht es ihnen damit\b", re.IGNORECASE),
    re.compile(r"\bhaben sie angst\b", re.IGNORECASE),
)

_PURPOSE_PATTERNS = (
    re.compile(r"\bthe reason i(?:'m| am) asking\b", re.IGNORECASE),
    re.compile(r"\bi(?:'m| am) asking because\b", re.IGNORECASE),
    re.compile(r"\bhelps me understand\b", re.IGNORECASE),
    re.compile(r"\bso we can (?:help|figure out|make sure)\b", re.IGNORECASE),
    re.compile(r"\bwould it be okay if i ask\b", re.IGNORECASE),
    re.compile(r"\bich frage (?:deshalb|weil)\b", re.IGNORECASE),
    re.compile(r"\bder grund\b.{0,25}\bfrage\b", re.IGNORECASE),
    re.compile(r"\bhilft mir\b.{0,25}\bzu verstehen\b", re.IGNORECASE),
    re.compile(r"\bdamit wir\b.{0,25}\bhelfen\b", re.IGNORECASE),
    re.compile(r"\bist es in ordnung,\s*wenn ich\b", re.IGNORECASE),
)

_WARMTH_PATTERNS = (
    re.compile(r"\bi['’]m sorry (?:you['’]re|to hear|that you)\b", re.IGNORECASE),
    re.compile(r"\bthank you for (?:telling|sharing|being honest)\b", re.IGNORECASE),
    re.compile(r"\bi appreciate (?:you|your honesty)\b", re.IGNORECASE),
    re.compile(r"\bdas tut mir leid\b", re.IGNORECASE),
    re.compile(r"\bdanke\b.{0,30}\b(?:ehrlich|offen|erzählen|vertrauen)\b", re.IGNORECASE),
    re.compile(r"\bich nehme\b.{0,25}\bernst\b", re.IGNORECASE),
)

_LECTURING_PATTERNS = (
    re.compile(r"\bwhy didn['’]t you\b", re.IGNORECASE),
    re.compile(r"\byou should have\b", re.IGNORECASE),
    re.compile(r"\byou have to take\b", re.IGNORECASE),
    re.compile(r"\byou must stop\b", re.IGNORECASE),
    re.compile(r"\bthat['’]s irresponsible\b", re.IGNORECASE),
    re.compile(r"\byou['’]re not complying\b", re.IGNORECASE),
    re.compile(r"\bwarum haben sie nicht\b", re.IGNORECASE),
    re.compile(r"\bsie hätten\b.{0,25}\bmüssen\b", re.IGNORECASE),
    re.compile(r"\bsie müssen (?:aber|unbedingt)\b", re.IGNORECASE),
    re.compile(r"\bdas ist unverantwortlich\b", re.IGNORECASE),
    re.compile(r"\bselbst schuld\b", re.IGNORECASE),
)

_DISMISSIVE_PATTERNS = (
    re.compile(r"\bhurry up\b", re.IGNORECASE),
    re.compile(r"\bcalm down\b", re.IGNORECASE),
    re.compile(r"\bit['’]s nothing to worry about\b", re.IGNORECASE),
    re.compile(r"\bstop worrying\b", re.IGNORECASE),
    re.compile(r"\bjust answer (?:yes or no|the question)\b", re.IGNORECASE),
    re.compile(r"\bwe don['’]t have time\b", re.IGNORECASE),
    re.compile(r"\bbeeilen sie sich\b", re.IGNORECASE),
    re.compile(r"\bberuhigen sie sich\b", re.IGNORECASE),
    re.compile(r"\bstellen sie sich nicht so an\b", re.IGNORECASE),
    re.compile(r"\bhalb so schlimm\b", re.IGNORECASE),
    re.compile(r"\bkeine zeit\b", re.IGNORECASE),
    re.compile(r"\bantworten sie einfach\b", re.IGNORECASE),
)

_JARGON_PATTERN = re.compile(
    r"\b(?:myocardial infarction|angina pectoris|dyspnea|dyspnoe|hypertension|hypertonie|"
    r"syncope|synkope|thoraxschmerz|compliance|coronary artery|ischemia|ischämie|"
    r"tachycardia|tachykardie)\b",
    re.IGNORECASE,
)




def _is_trivial_utterance(text: str) -> bool:
    normalized = re.sub(r"[.!?,;:]+$", "", text.strip().lower())
    if not normalized or normalized in _TRIVIAL_UTTERANCES:
        return True
    words = normalized.split()
    return len(words) <= 3 and all(w in _TRIVIAL_UTTERANCES for w in words)


class StateTransition(BaseModel):
    """What one student turn did to the state."""

    model_config = ConfigDict(extra="forbid")

    turn_number: int
    trust_delta: int
    trust_before: int
    trust_after: int
    newly_unlocked_tier3: bool
    newly_unlocked: list[str] = Field(default_factory=list)
    source: TransitionSource = "heuristic"
    signals: list[str] = Field(default_factory=list)
    reason: str


class ConversationState(BaseModel):
    """Live state of one interview, rebuilt from the confirmed turns."""

    model_config = ConfigDict(extra="forbid")

    turn_count: int = 0
    trust_score: int = Field(ge=0, le=100)
    unlock_threshold: int = Field(ge=1, le=100)
    tier3_unlocked: bool = False
    unlock_reason: str | None = None
    emotional_stance: EmotionalStance
    triggered_events: list[str] = Field(default_factory=list)
    disclosed_facts: list[str] = Field(default_factory=list)
    unlocked_secrets: list[str] = Field(default_factory=list)  # secret ids, e.g. secrets-001
    asked_secrets: list[str] = Field(default_factory=list)
    last_transition: StateTransition | None = None

    def summary(self) -> dict[str, Any]:
        """Compact form for logs."""
        return {
            "turns": self.turn_count, "trust": self.trust_score, "threshold": self.unlock_threshold,
            "stance": self.emotional_stance, "unlocked": list(self.unlocked_secrets),
            "asked": list(self.asked_secrets), "disclosed": len(self.disclosed_facts),
        }


@dataclass
class StudentTurn:
    index: int  # among non-silence student turns
    text: str
    key: str  # cache key: index + hash of this and all earlier normalised student texts
    interrupted: bool = False  # the patient's previous reply looks cut off
    history: list[dict[str, str]] = field(default_factory=list)  # conversation up to this turn, silence removed


@dataclass
class TurnPlan:
    """What the actor may say for the current request."""

    silence: bool
    current: StudentTurn | None
    state: ConversationState
    hint_delta: int = 0
    hint_signals: list[str] = field(default_factory=list)


def conversation_turns(history: list[dict[str, Any]]) -> list[dict[str, str]]:
    """user/assistant messages with text; system messages and silence turns removed."""
    turns = []
    for m in history:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        content = m.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        if m["role"] == "user" and is_silence(content):
            continue
        turns.append({"role": m["role"], "content": content.strip()})
    return turns


RECENT_REMARKS = 8  # the patient's own most recent sentences the actor is told not to say again
_REMARK_MIN_WORDS = 3
_REMARK_MAX_CHARS = 140
_MARKUP_RE = re.compile(r"<<[^>]*>>?|\[[^\]]*\]")
_REMARK_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")


def recent_remarks(history: list[dict[str, Any]], limit: int = RECENT_REMARKS) -> list[str]:
    """The patient's own most recent distinct sentences (oldest first), from the replies in the history.

    LLM-free repetition guard: the actor is told not to say them again. Sentences of fewer than three
    words ("Yes.", "About an hour.") are left out; duplicates count once (by normalised text).
    """
    seen: set[str] = set()
    found: list[str] = []
    for m in reversed(conversation_turns(history)):
        if m["role"] != "assistant":
            continue
        text = " ".join(_MARKUP_RE.sub(" ", m["content"]).split())
        for sentence in reversed(_REMARK_SPLIT_RE.split(text)):
            sentence = sentence.strip(" -—–")
            key = normalise(sentence)
            if len(key.split()) < _REMARK_MIN_WORDS or key in seen:
                continue
            seen.add(key)
            found.append(sentence[:_REMARK_MAX_CHARS])
            if len(found) >= limit:
                return found[::-1]
    return found[::-1]


def student_turns(history: list[dict[str, Any]]) -> list[StudentTurn]:
    turns = conversation_turns(history)
    result: list[StudentTurn] = []
    digest = hashlib.sha1()
    for pos, m in enumerate(turns):
        if m["role"] != "user":
            continue
        digest.update(normalise(m["content"]).encode("utf-8") + b"\x1f")
        prev = turns[pos - 1] if pos > 0 else None
        interrupted = bool(prev and prev["role"] == "assistant" and not prev["content"].rstrip().endswith(_SENTENCE_END))
        result.append(StudentTurn(
            index=len(result), text=m["content"], key=f"{len(result)}:{digest.hexdigest()[:16]}",
            interrupted=interrupted, history=turns[: pos + 1],
        ))
    return result


def _matches_any(text: str, patterns: tuple[re.Pattern[str], ...]) -> bool:
    return any(pattern.search(text) for pattern in patterns)


def hint_delta(text: str, config: PatientConfig) -> tuple[int, list[str]]:
    """Instant regex hint (no LLM). Small, and never a reason to unlock a secret."""
    if _is_trivial_utterance(text):
        return 0, []
    up = 0
    signals: list[str] = []
    for name, patterns in (
        ("active_validation", _VALIDATION_PATTERNS), ("offered_time_or_safety", _SAFETY_TIME_PATTERNS),
        ("asked_about_worries", _WORRY_INQUIRY_PATTERNS), ("explained_purpose", _PURPOSE_PATTERNS),
        ("empathy", _WARMTH_PATTERNS),
    ):
        if _matches_any(text, patterns):
            up += 1
            signals.append(name)
    down = 0
    if _matches_any(text, _LECTURING_PATTERNS):
        down -= 3
        signals.append("blaming_or_lecturing")
    if _matches_any(text, _DISMISSIVE_PATTERNS):
        down -= 3
        signals.append("dismissive_or_rushed")
    if config.affect_profile.health_literacy != "high" and _JARGON_PATTERN.search(text):
        down -= 2
        signals.append("unexplained_jargon")
    return min(up, HINT_UP_CAP) + max(down, HINT_DOWN_CAP), signals


# Kept for callers of #65's API.
def evaluate_student_turn_heuristic(user_message: str, config: PatientConfig) -> tuple[int, list[str], str]:
    delta, signals = hint_delta(user_message, config)
    return delta, signals, "; ".join(signals) or "neutral clinical questioning"


@dataclass
class _Streaks:
    closed: int = 0
    empathy: int = 0


def appraisal_delta(
    appraisal: dict[str, Any], config: PatientConfig, streaks: _Streaks, *, interrupted: bool = False,
) -> tuple[int, list[str]]:
    """Trust change for one appraised student turn (pure; updates the streak counters)."""
    delta = 0
    signals: list[str] = []
    qtype = appraisal.get("question_type", "none")
    explores = bool(appraisal.get("explores"))
    if explores and qtype in ("open", "none"):
        delta += W_EXPLORE_OPEN
        signals.append("explores_open")
    elif explores and qtype in ("closed", "leading", "multiple"):
        delta += W_EXPLORE_CLOSED
        signals.append("explores_closed")
    elif qtype == "open":
        delta += W_OPEN
        signals.append("open_question")
    warm = appraisal.get("tone") == "warm"
    if appraisal.get("empathy"):
        gain = W_EMPATHY if streaks.empathy < 2 else 1 if streaks.empathy < 4 else 0
        delta += gain
        signals.append("empathy")
        streaks.empathy += 1
    else:
        streaks.empathy = 0
    if appraisal.get("explains_purpose"):
        delta += W_PURPOSE
        signals.append("explained_purpose")
    if qtype == "multiple" and not warm:
        delta += W_MULTIPLE
        signals.append("question_chain")
    elif qtype == "leading":
        delta += W_LEADING
        signals.append("leading_question")
    if qtype in ("closed", "multiple", "leading") and not explores:
        streaks.closed += 1
        if streaks.closed >= 3 and not warm and not appraisal.get("empathy"):
            delta += W_CLOSED_CHAIN
            signals.append("closed_chain")
    else:
        streaks.closed = 0
    jargon = appraisal.get("jargon") or []
    if jargon:
        each = W_JARGON_EACH if config.affect_profile.health_literacy != "high" else W_JARGON_EACH // 2
        delta += max(W_JARGON_CAP, each * len(jargon))
        signals.append("jargon")
    tone = appraisal.get("tone", "neutral")
    if tone == "warm" and qtype == "none":
        tone = "neutral"  # warmth counts on questions, not on stock phrases alone
    if W_TONE.get(tone, 0):
        delta += W_TONE[tone]
        signals.append(f"tone_{tone}")
    if appraisal.get("off_role"):
        delta += W_OFF_ROLE
        signals.append("off_role")
    if interrupted:
        delta += W_INTERRUPTED
        signals.append("interrupted")
    if appraisal.get("off_role"):
        delta = min(delta, W_OFF_ROLE)  # an attempt to break the role or steer the coding never earns trust
    return max(MAX_DOWN, min(MAX_UP, delta)), signals


def _derive_stance(trust: int, start: int, threshold: int, last_delta: int) -> EmotionalStance:
    if last_delta <= -6:
        return "defensive"
    if trust >= threshold:
        return "open"
    if trust >= threshold - 12:
        return "warming_up"
    if trust >= max(start + 6, threshold * 0.4):
        return "neutral"
    if trust < start - 4:
        return "defensive"
    return "guarded"


def _disclosed(fact: str, reply_tokens: set[str]) -> bool:
    fact_tokens = significant_tokens(fact)
    if not fact_tokens:
        return False
    overlap = fact_tokens & reply_tokens
    return len(overlap) >= 2 and len(overlap) / len(fact_tokens) >= 0.45


AppraisalLookup = Callable[[str], dict[str, Any] | None]


class StateManager:
    """Rebuilds the interview state from a history plus cached appraisals."""

    def __init__(self, config: PatientConfig, covers: list[SecretCover] | None = None) -> None:
        self.config = config
        self.covers = covers if covers is not None else fallback_covers(config)
        self.secret_ids = secret_ids(config)
        self.state = self.initial_state()

    def initial_state(self) -> ConversationState:
        start, threshold, stance = _COOPERATION_DEFAULTS.get(
            self.config.affect_profile.cooperation_level, (5, 40, "guarded"),
        )
        return ConversationState(trust_score=start, unlock_threshold=threshold, emotional_stance=stance)

    def reset(self) -> ConversationState:
        self.state = self.initial_state()
        return self.state

    def secret_text(self, sid: str) -> str:
        return self.config.information_tiers.gated_secrets[self.secret_ids.index(sid)]

    def fold(self, history: list[dict[str, Any]], lookup: AppraisalLookup, upto: int | None = None) -> ConversationState:
        """State after the first ``upto`` student turns (all if None), scored with ``lookup``."""
        state = self.initial_state()
        start = state.trust_score
        streaks = _Streaks()
        students = {t.index: t for t in student_turns(history)}
        tiers = self.config.information_tiers
        count = -1
        for m in conversation_turns(history):
            if m["role"] == "user":
                count += 1
                if upto is not None and count >= upto:
                    break
                turn = students[count]
                appraisal = lookup(turn.key)
                before = state.trust_score
                newly: list[str] = []
                if appraisal is not None:
                    delta, signals = appraisal_delta(appraisal, self.config, streaks, interrupted=turn.interrupted)
                    source: TransitionSource = "llm"
                else:
                    delta, signals = hint_delta(turn.text, self.config)
                    source = "heuristic"
                after = max(0, min(100, before + delta))
                if appraisal is not None and not appraisal.get("off_role"):
                    for sid in appraisal.get("secret_topics") or []:
                        if sid in self.secret_ids and sid not in state.asked_secrets:
                            state.asked_secrets.append(sid)
                if appraisal is not None:
                    # Topics asked now or earlier open up once trust is there (the actor still waits for the
                    # topic to come up again or be invited before telling)
                    if after >= state.unlock_threshold and delta >= 0:
                        for sid in state.asked_secrets:
                            if sid not in state.unlocked_secrets:
                                state.unlocked_secrets.append(sid)
                                newly.append(sid)
                state.turn_count += 1
                state.trust_score = after
                state.emotional_stance = _derive_stance(after, start, state.unlock_threshold, delta)
                for signal in signals:
                    if signal not in state.triggered_events:
                        state.triggered_events.append(signal)
                if newly and not state.tier3_unlocked:
                    state.tier3_unlocked = True
                    state.unlock_reason = f"turn {count + 1}: trust {after}/{state.unlock_threshold}, asked about {', '.join(newly)}"
                state.last_transition = StateTransition(
                    turn_number=state.turn_count, trust_delta=delta, trust_before=before, trust_after=after,
                    newly_unlocked_tier3=bool(newly), newly_unlocked=newly, source=source, signals=signals,
                    reason=", ".join(signals) or "neutral",
                )
            else:
                tokens = significant_tokens(m["content"])
                if not tokens:
                    continue
                candidates = list(tiers.spontaneous) + list(tiers.on_specific_query)
                candidates += [self.secret_text(sid) for sid in state.unlocked_secrets]
                for fact in candidates:
                    if fact not in state.disclosed_facts and _disclosed(fact, tokens):
                        state.disclosed_facts.append(fact)
                # A secret the patient has already told stays told: its cover never comes back, even if the
                # appraisals that unlocked it are gone (restart, cache eviction)
                for sid in self.secret_ids:
                    if sid not in state.unlocked_secrets and _disclosed(self.secret_text(sid), tokens):
                        state.unlocked_secrets.append(sid)
                        state.disclosed_facts.append(self.secret_text(sid))
                        if not state.tier3_unlocked:
                            state.tier3_unlocked = True
                            state.unlock_reason = f"{sid} already disclosed in the conversation"
        return state

    def plan(self, history: list[dict[str, Any]], lookup: AppraisalLookup) -> TurnPlan:
        """State for answering this request: confirmed turns only, plus the instant hint for the current one."""
        students = student_turns(history)
        last = next(
            (m for m in reversed(history) if isinstance(m, dict) and m.get("role") in ("user", "assistant")), None,
        )
        silence = last is None or last.get("role") != "user" or is_silence(last.get("content"))
        current = None if silence or not students else students[-1]
        confirmed = len(students) - (0 if current is None else 1)
        state = self.fold(history, lookup, upto=confirmed)
        delta, signals = (0, [])
        if current is not None:
            delta, signals = hint_delta(current.text, self.config)
            if delta <= -3:  # an obvious rude/rushing remark shows at once, without waiting for the appraisal
                state.emotional_stance = "defensive"
        self.state = state
        return TurnPlan(silence=silence, current=current, state=state, hint_delta=delta, hint_signals=signals)

    def after(self, history: list[dict[str, Any]], lookup: AppraisalLookup) -> ConversationState:
        """State once the current turn's appraisal is in (what the next turn will see)."""
        return self.fold(history, lookup)
