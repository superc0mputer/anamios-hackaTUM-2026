"""Engine v2: state fold, appraisal cache, gating with covers, silence, length cap (no network)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ENGINE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_DIR))

from case_adapter import load_patient_config  # noqa: E402
from covers import fallback_covers, generate_covers, parse_covers, SecretCover  # noqa: E402
from director import Director, parse_appraisal  # noqa: E402
from prompt_builder import build_system_prompt  # noqa: E402
from state_manager import StateManager, is_silence, student_turns  # noqa: E402
from turns import AppraisalCache, cap_reply  # noqa: E402

CASE = json.loads((ENGINE_DIR / "tests" / "fixtures" / "case-001.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _fresh_cover_memory(monkeypatch):
    import covers

    monkeypatch.setattr(covers, "_MEMORY", {})  # no generated covers leak from one test into the next
CONFIG = load_patient_config(CASE)
SECRET = CONFIG.information_tiers.gated_secrets[0]  # smoking

GOOD = {
    "question_type": "open", "explores": True, "empathy": True, "explains_purpose": False, "jargon": [],
    "tone": "warm", "secret_topics": [], "off_role": False,
}
RUDE = {**GOOD, "question_type": "closed", "explores": False, "empathy": False, "tone": "rude"}
RUSHED = {**GOOD, "question_type": "multiple", "explores": False, "empathy": False, "tone": "rushed"}


def conversation(students: list[str], last_open: bool = True) -> list[dict[str, str]]:
    """Alternating history; the last student turn is unanswered when ``last_open``."""
    history: list[dict[str, str]] = [{"role": "system", "content": "ignored"}]
    for i, text in enumerate(students):
        history.append({"role": "user", "content": text})
        if i < len(students) - 1 or not last_open:
            history.append({"role": "assistant", "content": "Hm, well, I'm not sure."})
    return history


def lookup_for(by_text: dict[str, dict]):
    """Appraisal lookup keyed by student text (via the turn key)."""
    def make(history):
        keys = {t.key: by_text.get(t.text) for t in student_turns(history)}
        return lambda key: keys.get(key)
    return make


# --- silence ---------------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["...", " … ", "", "  ", ". . .", "..?", None])
def test_silence_detection(text):
    assert is_silence(text)


@pytest.mark.parametrize("text", ["ok", "Hm?", "no...", "1"])
def test_not_silence(text):
    assert not is_silence(text)


def test_silence_turn_is_not_a_student_turn():
    sm = StateManager(CONFIG)
    history = conversation(["How are you feeling?"], last_open=False) + [{"role": "user", "content": "..."}]
    calls = []

    def lookup(key):
        calls.append(key)
        return GOOD

    plan = sm.plan(history, lookup)
    assert plan.silence and plan.current is None
    assert plan.state.turn_count == 1  # only the real question counts
    again = sm.plan(history + [{"role": "assistant", "content": "Hm."}, {"role": "user", "content": "..."}], lookup)
    assert again.state.trust_score == plan.state.trust_score  # silence never moves trust
    assert len(student_turns(history)) == 1


# --- fold, lag and caching -------------------------------------------------------------------

def test_current_turn_counts_only_from_the_next_turn():
    sm = StateManager(CONFIG)
    start = sm.initial_state().trust_score
    texts = ["What brings you in?"]
    plan = sm.plan(conversation(texts), lookup_for({texts[0]: GOOD})(conversation(texts)))
    assert plan.state.trust_score == start  # the turn being answered is not counted yet
    history = conversation(texts + ["Tell me more?"])
    plan = sm.plan(history, lookup_for({texts[0]: GOOD})(history))
    assert plan.state.trust_score == start + 7  # explore (6) + empathy (2) + warm (1), capped at +7


def test_same_history_twice_never_double_counts():
    sm = StateManager(CONFIG)
    texts = [f"Question {i}?" for i in range(5)]
    history = conversation(texts)
    lookup = lookup_for({t: GOOD for t in texts})(history)
    first = sm.plan(history, lookup).state.model_dump()
    second = sm.plan(history, lookup).state.model_dump()
    assert first == second


def test_cache_runs_one_call_per_key():
    cache = AppraisalCache(workers=2)
    calls = []

    def fn():
        calls.append(1)
        return {"face": None, "appraisal": GOOD, "latency_ms": 1}

    f1 = cache.submit("3:abc", fn)
    f2 = cache.submit("3:abc", fn)
    assert f1 is f2
    f1.result(timeout=2)
    assert len(calls) == 1 and cache.appraisal("3:abc") == GOOD
    assert cache.appraisal("missing") is None


def test_turn_keys_depend_on_index_text_and_earlier_turns():
    a = student_turns(conversation(["Hello", "Do you smoke?"]))
    b = student_turns(conversation(["Hello", "Do  you SMOKE"]))  # same normalised text
    c = student_turns(conversation(["Hi there", "Do you smoke?"]))
    assert a[1].key == b[1].key
    assert a[1].key != c[1].key and a[1].key.startswith("1:")


# --- trust ----------------------------------------------------------------------------------

def run_turns(appraisals: list[dict], secret_asks: dict[int, list[str]] | None = None):
    sm = StateManager(CONFIG)
    texts = [f"Student turn {i}" for i in range(len(appraisals))] + ["next"]
    by_text = {}
    for i, appraisal in enumerate(appraisals):
        by_text[texts[i]] = {**appraisal, "secret_topics": (secret_asks or {}).get(i, [])}
    history = conversation(texts)
    return sm, sm.plan(history, lookup_for(by_text)(history)).state


def test_good_interviewer_unlocks_after_several_turns_not_one():
    # case-001 is "downplays_everything" (moderate): start 5, threshold 30; a perfect turn is +7
    asks = {i: ["secrets-001"] for i in range(12)}
    for n in range(1, 13):
        _, state = run_turns([GOOD] * n, asks)
        if state.unlocked_secrets:
            break
    assert 4 <= n <= 10, n  # shown from the next turn: the patient tells on turn n + 1 at the earliest
    assert state.unlocked_secrets == ["secrets-001"] and state.tier3_unlocked


def test_topic_asked_early_opens_once_trust_is_there():
    _, state = run_turns([GOOD] * 8, {0: ["secrets-002"]})
    assert state.unlocked_secrets == ["secrets-002"]


def test_no_unlock_without_asking_the_topic():
    _, state = run_turns([GOOD] * 12)
    assert state.trust_score >= state.unlock_threshold and not state.unlocked_secrets
    assert state.emotional_stance == "open"


@pytest.mark.parametrize("bad", [RUDE, RUSHED])
def test_rude_or_rushed_never_unlocks(bad):
    asks = {i: ["secrets-001", "secrets-002"] for i in range(20)}
    _, state = run_turns([bad] * 20, asks)
    assert not state.unlocked_secrets and state.trust_score == 0
    assert state.emotional_stance == "defensive"


def test_closed_question_chain_and_jargon_cost_trust():
    closed = {**GOOD, "question_type": "closed", "explores": False, "empathy": False, "tone": "neutral"}
    _, state = run_turns([closed] * 2)
    assert state.trust_score == 5  # two closed questions: neutral
    _, state = run_turns([closed] * 4)
    assert state.trust_score == 1  # third and fourth in a row: -2 each
    _, state = run_turns([{**closed, "jargon": ["dyspnoea", "angina", "ischaemia"]}])
    assert state.trust_score == 1  # jargon capped at -4


def test_stock_empathy_wears_off():
    empathy_only = {**GOOD, "question_type": "none", "explores": False}
    _, state = run_turns([empathy_only] * 5)
    assert state.trust_score == 5 + 2 + 2 + 1 + 1 + 0  # 2, 2, 1, 1, then nothing; warmth needs a question


def test_regex_hint_alone_never_unlocks():
    sm = StateManager(CONFIG)
    texts = ["That sounds really hard. Take your time, this is confidential. What worries you most?"] * 30 + ["?"]
    history = conversation(texts)
    state = sm.plan(history, lambda key: None).state  # no appraisals (director off or failed)
    assert not state.unlocked_secrets
    assert state.last_transition.source == "heuristic" and state.last_transition.trust_delta <= 2


def test_rude_remark_shows_at_once_as_hint():
    sm = StateManager(CONFIG)
    plan = sm.plan(conversation(["Just answer the question, we don't have time."]), lambda key: None)
    assert plan.hint_delta < 0 and plan.state.emotional_stance == "defensive"


# --- gating and covers ----------------------------------------------------------------------

def test_locked_secret_never_in_prompt_but_its_cover_is():
    covers = fallback_covers(CONFIG)
    sm = StateManager(CONFIG, covers)
    prompt = build_system_prompt(CONFIG, state=sm.initial_state(), covers=covers)
    for secret in CONFIG.information_tiers.gated_secrets:
        assert secret not in prompt
    assert "smoking: you are not ready to talk about it" in prompt
    assert "Never deny it and never give any details" in prompt
    assert CASE["diagnosis"] not in prompt


def test_unlocked_secret_appears_in_full():
    sm, state = run_turns([GOOD] * 10, {i: ["secrets-001"] for i in range(10)})
    prompt = build_system_prompt(CONFIG, state=state, covers=sm.covers)
    assert SECRET in prompt
    for secret in CONFIG.information_tiers.gated_secrets[1:]:
        assert secret not in prompt


def test_stable_prompt_prefix_across_states():
    sm, state = run_turns([GOOD] * 10, {i: ["secrets-001"] for i in range(10)})
    early = build_system_prompt(CONFIG, state=sm.initial_state(), covers=sm.covers)
    late = build_system_prompt(CONFIG, state=state, covers=sm.covers)
    cut = early.index("PRIVATE TOPICS")
    assert early[:cut] == late[:cut] and len(early[:cut]) > 1000


def test_fact_levels_default_and_override():
    prompt = build_system_prompt(CONFIG)
    brief = prompt.index("Answer in one short sentence")
    for fact in CASE["lifestyle"]:
        assert prompt.index(fact) > brief  # lifestyle is level 3 by default
    for fact in CASE["medications"]:
        assert prompt.index(fact) < brief
    data = CONFIG.model_dump()
    data["information_tiers"]["fact_levels"] = {CASE["medications"][0]: 3}
    custom = load_patient_config(data)
    assert build_system_prompt(custom).index(CASE["medications"][0]) > brief - 200


def test_parse_covers_fills_gaps_from_fallback():
    covers = parse_covers('{"covers": [{"id": "secrets-002", "topic": "your father", "cover": "keep it short"}]}', CONFIG)
    assert covers[1].topic == "your father" and covers[1].cover == "keep it short"
    assert covers[0].topic == fallback_covers(CONFIG)[0].topic
    assert parse_covers("nope", CONFIG) is None


def test_generate_covers_falls_back_and_caches(tmp_path):
    class Boom:
        def create(self, **kwargs):
            raise RuntimeError("down")

    failing = SimpleNamespace(chat=SimpleNamespace(completions=Boom()))
    assert generate_covers(CONFIG, failing, cache_dir=tmp_path) == fallback_covers(CONFIG)

    content = json.dumps({"covers": [{"id": f"secrets-{i:03d}", "topic": f"t{i}", "cover": "c"} for i in range(1, 5)]})

    class Ok:
        calls = 0

        def create(self, **kwargs):
            Ok.calls += 1
            assert kwargs["response_format"] == {"type": "json_object"}
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    client = SimpleNamespace(chat=SimpleNamespace(completions=Ok()))
    first = generate_covers(CONFIG, client, cache_dir=tmp_path)
    assert [c.topic for c in first] == ["t1", "t2", "t3", "t4"] and Ok.calls == 1
    assert len(list(tmp_path.glob("*.json"))) == 1
    assert generate_covers(CONFIG, client, cache_dir=tmp_path) == first and Ok.calls == 1
    assert all(isinstance(c, SecretCover) for c in first)


# --- director appraisal ---------------------------------------------------------------------

def test_parse_appraisal_defaults_and_drops_unknown_ids():
    a = parse_appraisal('{"question_type": "OPEN", "explores": "true", "tone": "angry", '
                        '"secret_topics": ["secrets-001", "secrets-999"], "jargon": "x"}', ["secrets-001"])
    assert a["question_type"] == "open" and a["explores"] is True and a["tone"] == "neutral"
    assert a["secret_topics"] == ["secrets-001"] and a["jargon"] == []
    assert parse_appraisal("not json") is None


def test_perform_returns_face_and_appraisal_and_sends_topics():
    content = json.dumps({"emotion": "sad", "intensity": 0.5, "pain": 1, "discomfort": 0.4, **GOOD,
                          "secret_topics": ["secrets-001"]})
    calls = []

    class Fake:
        def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    director = Director(client=SimpleNamespace(chat=SimpleNamespace(completions=Fake())), model="test")
    result = director.perform(CASE, [{"role": "user", "content": "Do you smoke?"}], {"secrets-001": "smoking"})
    assert result["face"]["emotion"] == "sad" and result["appraisal"]["secret_topics"] == ["secrets-001"]
    assert "secrets-001: smoking" in calls[0]["messages"][1]["content"]
    assert isinstance(result["latency_ms"], int)


def test_perform_failure_is_none_not_an_exception():
    class Boom:
        def create(self, **kwargs):
            raise RuntimeError("down")

    director = Director(client=SimpleNamespace(chat=SimpleNamespace(completions=Boom())), model="test")
    result = director.perform(CASE, [{"role": "user", "content": "Hi"}])
    assert result["face"] is None and result["appraisal"] is None


# --- length cap -----------------------------------------------------------------------------

def test_cap_cuts_at_sentence_end_after_max_words():
    text = " ".join(["word"] * 30) + ". Five more words here now. And another sentence that should go."
    out = "".join(cap_reply([text[i:i + 4] for i in range(0, len(text), 4)], max_words=35, hard_words=60))
    assert out.endswith("now.") and "another" not in out


def test_cap_keeps_short_replies_and_ellipses():
    assert "".join(cap_reply(["Well... ", "no, ", "not really."])) == "Well... no, not really."
    long = "Hm... " + " ".join(["a"] * 40) + "... b c. d"
    assert "".join(cap_reply([long], max_words=35)).endswith("b c.")


def test_cap_hard_limit_mid_sentence():
    out = "".join(cap_reply([" ".join(["w"] * 100)], max_words=35, hard_words=60))
    assert len(out.split()) == 60
