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
import voice_turns  # noqa: E402


def turns(*pairs):
    return [{"role": role, "content": text} for role, text in pairs]


# ---- silence detection and policy ----

@pytest.mark.parametrize("text", ["...", "…", " . . . ", "", "  ", "......"])
def test_silence_turn_detected(text):
    assert vt.is_silence_turn(turns(("user", "Hello"), ("assistant", "Hi."), ("user", text)))


def test_history_ending_with_the_patient_is_a_silence_turn():
    # e.g. after skip_turn: the assistant's tool call and its result, no new student words
    assert vt.is_silence_turn(turns(("user", "..."), ("assistant", "Hi.")))
    history = turns(("user", "Hello"), ("assistant", "Hi."))
    history += [{"role": "assistant", "content": None, "tool_calls": [{"function": {"name": "skip_turn"}}]},
                {"role": "tool", "content": "ok", "tool_call_id": "c1"}]
    assert vt.is_silence_turn(history)


@pytest.mark.parametrize("history", [
    turns(("user", "Hello")),
    turns(("assistant", "Hi."), ("user", "So... what happened?")),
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


def test_continuation_starting_with_skip_word_is_kept():
    assert vt.clean_continuation("Skipping breakfast made it worse.") == "Skipping breakfast made it worse."


def test_continuation_keeps_ellipsis_inside_the_sentence():
    assert vt.clean_continuation("Well... it started at work. Then more.") == "Well... it started at work."


def test_first_sentence_stops_the_stream():
    read = []

    def pieces():
        for p in ["It started ", "at work. ", "And then ", "a lot more ", "words."]:
            read.append(p)
            yield p
    assert vt.first_sentence(pieces()) == "It started at work."
    assert read == ["It started ", "at work. "]  # nothing after the first sentence was read
    assert vt.first_sentence(iter(["SK", "IP"])) == "SKIP"
    assert vt.first_sentence(iter(["Well... I ", "mean it."])) == "Well... I mean it."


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


def test_filter_long_spans_never_leak_or_eat_the_line():
    cases = {
        "*shifts uncomfortably in the chair and looks away from you* Well, it's fine.": "Well, it's fine.",
        "[points to the lower right side of the belly, wincing] It hurts here.": "It hurts here.",
        "(looks down at her hands for a long moment, clearly uncomfortable) I drink a bit.": "I drink a bit.",
        "[points to the lower right side of the belly, wincing. It hurts here.": "It hurts here.",  # unclosed
        "She said *this is a much longer aside that goes on and on* and left.":
            "She said this is a much longer aside that goes on and on and left.",
    }
    for text, expected in cases.items():
        assert vt.filter_text(text) == expected, text
        for cut in range(len(text) + 1):  # the same across every chunk boundary
            f = vt.SpokenTextFilter()
            assert f.feed(text[:cut]) + f.feed(text[cut:]) + f.flush() == expected, (text, cut)


def test_filter_holds_at_most_max_hold():
    f = vt.SpokenTextFilter()
    assert f.feed("I am (" + "x" * 30) == "I am"
    assert f.feed("y" * 20) == ""  # a long direction is dropped, not held
    assert f.feed(") fine") == " fine"


def test_emphasis_keeps_its_words():
    assert vt.filter_text("I did *not* take them.") == "I did not take them."
    assert vt.filter_text("It was **really** bad.") == "It was really bad."
    assert vt.filter_text("I did *not") == "I did not"  # cut short at the end
    assert vt.filter_text("*sighs* Okay. *She looks away* Fine.") == "Okay. Fine."
    assert vt.filter_text("I am *laughing nervously* fine.") == "I am fine."


def test_emoticons_are_text():
    assert vt.filter_text("It's fine :) mostly.") == "It's fine :) mostly."
    assert vt.filter_text("Oh :( that is bad.") == "Oh :( that is bad."


def test_filter_drops_unclosed_span_at_end_and_extra_tags():
    assert vt.filter_text("It hurts [sighs") == "It hurts"
    assert vt.filter_text("It goes away (pauses). Then *sighs* , yes") == "It goes away. Then, yes"
    assert vt.filter_text("[sighs] a [exhales] b [laughs] c") == "[sighs] a [exhales] b c"
    assert vt.filter_text("[sighs] It hurts.", allow_tags=False) == "It hurts."


def test_every_allowed_tag_survives():
    for tag in vt.AUDIO_TAGS:
        assert vt.filter_text(f"[{tag}] yes") == f"[{tag}] yes"


# ---- voice addendum ----

def test_addendum_is_constant_and_the_face_note_follows_the_face():
    rules = vt.voice_addendum(True)
    assert "[sighs]" in rules and "[crying]" in rules and "number as words" in rules and "markdown" in rules
    assert "[" not in vt.voice_addendum(False).replace("square brackets", "")
    now = vt.voice_now({"emotion": "sad", "intensity": 1.2, "pain": 0, "discomfort": 0.7}, True)
    assert "very sad" in now and "uneasy" in now and "[crying]" in now
    calm = vt.voice_now({"emotion": "sad", "intensity": 0.4}, True)
    assert "Tags that fit now: [sighs], [exhales], [whispers]." in calm  # no crying at low intensity
    assert "[" not in vt.voice_now({"emotion": "fear"}, False)


@pytest.mark.parametrize("face, expected", [
    ({"emotion": "neutral", "intensity": 0.9}, "calm"),  # never "clearly calm"
    ({"emotion": "sad", "intensity": 0.0}, "a little sad"),  # 0 is not "missing"
    ({"emotion": "fear", "intensity": 0.5}, "afraid"),
    ({"emotion": "anger", "intensity": 1.1}, "very angry"),
    ({}, "calm"),
])
def test_feeling_words(face, expected):
    assert vt.feeling(face) == expected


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


def test_request_log_is_safe_across_threads(tmp_path):
    import threading
    log = vt.RequestLog(tmp_path / "r.jsonl", max_bytes=2000)
    body = {"messages": [{"role": "user", "content": "y" * 200}]}

    def writer(n):
        for i in range(20):
            log.request(f"{n}-{i}", body, {}, {"kind": "reply"})
    threads = [threading.Thread(target=writer, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    lines = [line for f in tmp_path.glob("r.jsonl*") for line in f.read_text().splitlines()]
    assert all(json.loads(line)["type"] == "request" for line in lines)  # no torn lines


# ---- the actor's face marker (<<emotion intensity discomfort>>) ----

def marker_stream(pieces):
    seen, missing = [], []
    marker = voice_turns.FaceMarker(on_face=seen.append, on_missing=lambda: missing.append(True))
    text = "".join(voice_turns.strip_marker(iter(pieces), marker))
    return text, marker, seen, missing


@pytest.mark.parametrize("pieces", [
    ["<<anger 0.8 0.6>> How dare you."],
    ["<", "<ang", "er 0.", "8 0.6", ">", "> How dare you."],  # split anywhere
    ["  <<Anger, 0.8, discomfort=0.6>>How dare you."],
    ["<<angry 0.8 0.6> How dare you."],  # one closing bracket, an alias
])
def test_marker_is_parsed_and_stripped(pieces):
    text, marker, seen, missing = marker_stream(pieces)
    assert text.strip() == "How dare you."
    assert seen == [{"emotion": "anger", "intensity": 0.8, "discomfort": 0.6}] and missing == []
    assert "<" not in text and ">" not in text


def test_marker_missing_or_broken_falls_back():
    text, marker, seen, missing = marker_stream(["Well... ", "it's my chest."])
    assert text == "Well... it's my chest." and seen == [] and missing == [True] and marker.face is None
    text, _, seen, missing = marker_stream(["<<furious 3>> No."])  # not one of the 12 emotions
    assert text.strip() == "No." and seen == [] and missing == [True]
    # never closed: the marker-shaped start is the marker, the rest is spoken
    text, _, seen, missing = marker_stream(["<<sad 0.4 It hurts so much today, ", "I can barely think straight."])
    assert text == "It hurts so much today, I can barely think straight."
    assert seen == [{"emotion": "sad", "intensity": 0.4}] and missing == []
    text, _, seen, missing = marker_stream(["<<sad 0.4"])  # cut off at the end
    assert text == "" and seen == [{"emotion": "sad", "intensity": 0.4}]
    text, _, seen, missing = marker_stream(["<<", "um, well I do not know, really, it is hard to say what it is."])
    assert "really, it is hard to say" in text and seen == [] and missing == [True]


def test_marker_values_are_clamped_and_later_markers_dropped():
    text, marker, seen, _ = marker_stream(["<<fear 9>> Oh no. <<sad 0.5>> Not that."])
    assert seen == [{"emotion": "fear", "intensity": 1.5}]  # no discomfort given: the director's is used
    assert text == "Oh no.  Not that." and "<<" not in text
    assert voice_turns.parse_marker("happy") == {"emotion": "happy", "intensity": 0.4}
    assert voice_turns.parse_marker("a b c d") is None


def test_less_than_sign_in_text_is_kept():
    text, _, seen, missing = marker_stream(["Under 5 <", " no, less than that."])
    assert text == "Under 5 < no, less than that." and missing == [True]


def test_inserted_tag_counts_once_and_drops_a_second_tag_in_the_first_sentence():
    cues = []
    f = voice_turns.SpokenTextFilter(on_tag=cues.append)
    out = f.insert_tag("sighs") + f.feed("Well [sighs] I... don't know. [exhales] Fine.") + f.flush()
    assert out == "[sighs] Well I... don't know. [exhales] Fine."
    assert cues == ["exhales"]  # the inserted tag sends no cue (the marker's face shows it)
    f = voice_turns.SpokenTextFilter()
    f.feed("Hello.")
    assert f.insert_tag("sighs") == ""  # only before the reply


def test_voice_rules_ask_for_the_marker_and_emotional_tags(monkeypatch):
    rules = voice_turns.voice_addendum(True, marker=True)
    assert "<<emotion intensity discomfort>>" in rules and "anger" in rules
    assert "clearly emotional turn" in rules
    assert "<<" not in voice_turns.voice_addendum(True, marker=False)
    monkeypatch.setenv("VOICE_FACE_MARKER", "off")
    assert "<<" not in voice_turns.voice_addendum(True)
