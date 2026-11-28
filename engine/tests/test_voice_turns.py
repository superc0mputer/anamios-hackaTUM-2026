"""Tests for voice_turns.py: silence turns, skip_turn, the tag filter, the voice addendum, the request log."""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import pytest

ENGINE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_DIR))

import voice_turns as vt  # noqa: E402


def turns(*pairs):
    return [{"role": role, "content": text} for role, text in pairs]


# ---- silence detection and policy ----

@pytest.mark.parametrize("text", ["...", "…", " . . . ", "", "  ", "......"])
def test_silence_turn_detected(text):
    assert vt.is_silence_turn(turns(("user", "Hello"), ("assistant", "Hi."), ("user", text)))


@pytest.mark.parametrize("history", [
    turns(("user", "Hello")),
    turns(("user", "..."), ("assistant", "Hi.")),
    turns(("user", "So... what happened?")),
    [],
])
def test_not_a_silence_turn(history):
    assert not vt.is_silence_turn(history)


def test_story_answer_gets_one_continuation():
    history = turns(
        ("system", "x"), ("user", "Tell me what has been going on."),
        ("assistant", "[sighs] I've been so tired lately, I can barely get up in the morning."), ("user", "..."),
    )
    assert vt.silence_decision(history)[0] == "continue"


def test_long_answer_to_any_question_counts_as_story():
    history = turns(
        ("user", "Okay."),
        ("assistant", "It started on Monday at work, I was lifting boxes and then the pain came, right here in my back."),
        ("user", "..."),
    )
    assert vt.silence_decision(history)[0] == "continue"


@pytest.mark.parametrize("history, reason", [
    (turns(("user", "...")), "has not spoken"),
    (turns(("user", "What brings you in?"), ("user", "...")), "no patient reply"),
    (turns(("user", "How long?"), ("assistant", "Three days."), ("user", "...")), "short or closed"),
    (turns(("user", "Tell me more."), ("assistant", "Do you think it is serious, doctor?"), ("user", "...")), "asked"),
    (turns(
        ("user", "What happened?"), ("assistant", "I fell down the stairs last night at home."), ("user", "..."),
        ("assistant", "It was dark."), ("user", "..."),
    ), "already continued"),
])
def test_silence_skips(history, reason):
    action, why = vt.silence_decision(history)
    assert action == "skip" and reason in why


def test_skip_turn_tool_message_does_not_count_as_a_reply():
    history = turns(("user", "What happened?"), ("assistant", "I fell down the stairs last night at home."), ("user", "..."))
    history.append({"role": "assistant", "content": None, "tool_calls": [{"function": {"name": "skip_turn"}}]})
    history.append({"role": "user", "content": "..."})
    assert vt.silence_decision(history)[0] == "continue"  # one continuation is still available


@pytest.mark.parametrize("text", [
    "SKIP", "skip.", "", "Is that all?", "You could ask me about my medication.", "Are you still there?",
    "Anything else you want to know.", "*looks around*",
])
def test_continuation_rejected(text):
    assert vt.clean_continuation(text) is None


def test_continuation_kept_to_one_short_sentence():
    assert vt.clean_continuation("It started at work. Then it got worse.") == "It started at work."
    long = " ".join(["word"] * 40) + "."
    assert len(vt.clean_continuation(long).split()) == vt.CONTINUATION_MAX_WORDS
    assert vt.clean_continuation("[sighs] It never really goes away (pauses).") == "[sighs] It never really goes away."


def test_continuation_history_replaces_placeholders():
    history = turns(("user", "Hi"), ("assistant", "Hello."), ("user", "..."))
    assert vt.continuation_history(history)[-1] == {"role": "user", "content": "(The student stays silent.)"}
    assert sum(1 for m in vt.continuation_history(history) if m["content"] == "...") == 0


def test_offers_skip_turn():
    tool = {"type": "function", "function": {"name": "skip_turn"}}
    assert vt.offers_skip_turn({"tools": [tool]})
    assert not vt.offers_skip_turn({"tools": [{"type": "function", "function": {"name": "end_call"}}]})
    assert not vt.offers_skip_turn({})


# ---- skip_turn SSE format ----

def test_skip_turn_sse_is_an_openai_streamed_tool_call():
    events = list(vt.skip_turn_sse("chatcmpl-1", 123, "vip-patient", "the student is thinking"))
    assert events[-1] == "data: [DONE]\n\n"
    assert all(e.startswith("data: ") and e.endswith("\n\n") for e in events)
    first, last = (json.loads(e[6:]) for e in events[:-1])
    assert first["object"] == "chat.completion.chunk" and first["id"] == "chatcmpl-1"
    delta = first["choices"][0]["delta"]
    assert delta["role"] == "assistant" and delta["content"] is None
    call = delta["tool_calls"][0]
    assert call["index"] == 0 and call["type"] == "function" and call["id"].startswith("call_")
    assert call["function"]["name"] == "skip_turn"
    assert json.loads(call["function"]["arguments"]) == {"reason": "the student is thinking"}
    assert first["choices"][0]["finish_reason"] is None
    assert last["choices"][0] == {"index": 0, "delta": {}, "finish_reason": "tool_calls"}


# ---- tag filter ----

SAMPLE = "Well... [sighs] it's my *rubs* chest (looks away) and [nervous laugh] it [Exhales Sharply] hurts. [laughs] Ok."
EXPECTED = "Well... [sighs] it's my chest and it [exhales sharply] hurts. Ok."


def test_filter_whole_text():
    assert vt.filter_text(SAMPLE) == EXPECTED


def test_filter_every_two_chunk_split():
    for cut in range(len(SAMPLE) + 1):
        f = vt.SpokenTextFilter()
        assert f.feed(SAMPLE[:cut]) + f.feed(SAMPLE[cut:]) + f.flush() == EXPECTED, cut


def test_filter_random_chunks_and_single_characters():
    rng = random.Random(7)
    for _ in range(200):
        pieces, i = [], 0
        while i < len(SAMPLE):
            n = rng.randint(1, 6)
            pieces.append(SAMPLE[i:i + n])
            i += n
        assert "".join(vt.SpokenTextFilter().filter_stream(pieces)) == EXPECTED
    assert "".join(vt.SpokenTextFilter().filter_stream(list(SAMPLE))) == EXPECTED


def test_filter_streams_without_holding_plain_text():
    f = vt.SpokenTextFilter()
    assert f.feed("I have") == "I have"
    assert f.feed(" pain [si") == " pain"  # only the open span (and the space before it) waits
    assert f.feed("ghs] here") == " [sighs] here"


def test_filter_releases_long_open_spans():
    f = vt.SpokenTextFilter()
    words = "this is not a direction but a long aside that goes on"
    out = f.feed("(" + words)
    assert out == words[: len(out)] and len(out) > 0  # released once the hold exceeds MAX_HOLD
    assert len(words) - len(out) <= vt.SpokenTextFilter.MAX_HOLD


def test_filter_drops_unclosed_span_at_end_and_extra_tags():
    assert vt.filter_text("It hurts [sighs") == "It hurts"
    assert vt.filter_text("It goes away (pauses). Then *sighs* , yes") == "It goes away. Then, yes"
    assert vt.filter_text("[sighs] a [exhales] b [laughs] c") == "[sighs] a [exhales] b c"
    assert vt.filter_text("[sighs] It hurts.", allow_tags=False) == "It hurts."


def test_every_allowed_tag_survives():
    for tag in vt.AUDIO_TAGS:
        assert vt.filter_text(f"[{tag}] yes") == f"[{tag}] yes"


# ---- voice addendum ----

def test_addendum_lists_tags_and_face():
    text = vt.voice_addendum({"emotion": "sad", "intensity": 1.2, "pain": 0, "discomfort": 0.7}, allow_tags=True)
    assert "[sighs]" in text and "[crying]" in text and "strongly sad" in text and "uneasy" in text
    assert "numbers" in text.lower() or "number as words" in text
    calm = vt.voice_addendum({"emotion": "sad", "intensity": 0.4}, allow_tags=True)
    assert "Tags that fit now: [sighs], [exhales], [whispers]." in calm  # no crying at low intensity
    assert "[" not in vt.voice_addendum({}, allow_tags=False).replace("square brackets", "")


def test_addendum_pain_tags():
    assert vt.suggested_tags({"emotion": "happy", "pain": 7}) == list(vt.PAIN_TAGS)


# ---- request log ----

def test_request_log_redacts_and_rotates(tmp_path):
    log = vt.RequestLog(tmp_path / "logs" / "r.jsonl", max_bytes=300)
    body = {"messages": [{"role": "user", "content": "x" * 1000}], "tools": [], "temperature": 0}
    for i in range(3):
        log.request(f"id{i}", body, {"Authorization": "Bearer k", "cf-ray": "1"}, {"kind": "reply"})
    assert (tmp_path / "logs" / "r.jsonl.1").exists()
    record = json.loads((tmp_path / "logs" / "r.jsonl").read_text().splitlines()[-1])
    assert record["headers"] == {"Authorization": "<redacted>", "cf-ray": "1"}
    assert record["extra"] == {"temperature": 0} and record["roles"] == "u"
    assert record["messages_tail"][0]["content"].endswith("(1000 chars)")


def test_request_log_off(tmp_path):
    log = vt.RequestLog("off")
    log.request("id", {"messages": []}, {}, {})
    assert not log.enabled
