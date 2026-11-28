"""Tests for expression.py: one vocabulary for voice and face, breathing rules, cue ordering (no network)."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

ENGINE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_DIR))

import expression as ex  # noqa: E402
from director import EMOTIONS  # noqa: E402

CASES = ENGINE_DIR.parent / "cases"


def case(name):
    # case-101/102 left the case library (main, #72); the tests keep them as fixtures
    path = CASES / f"{name}.json"
    if not path.exists():
        path = Path(__file__).resolve().parent / "fixtures" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


NORMAL = {"presentation": {"breathing": "normal"}}
LABOURED = {"presentation": {"breathing": "laboured", "pain": 0}}


# ---- the one table ----

def test_table_uses_only_known_emotions_and_breathing():
    for tag, entry in ex.AUDIO_TAGS.items():
        assert entry.use and entry.fits, tag
        assert set(entry.fits) <= set(EMOTIONS), tag
        if entry.face is not None:
            assert entry.face.emotion is None or entry.face.emotion in EMOTIONS, tag
            assert set(entry.face.keep_if) <= set(EMOTIONS), tag
            assert entry.face.breathing is None or ex.valid_breathing(entry.face.breathing), tag


def test_voice_and_face_agree():
    # A tag the addendum suggests for a face never moves the face to an emotion the tag does not fit
    for tag, entry in ex.AUDIO_TAGS.items():
        if entry.face is not None and entry.face.emotion is not None:
            assert entry.face.emotion in entry.fits, tag
            assert set(entry.face.keep_if) <= set(entry.fits), tag


@pytest.mark.parametrize("tag, now, expected", [
    ("sighs", {"emotion": "neutral", "intensity": 0.5}, ("sad", 0.4)),
    ("sighs", {"emotion": "anger", "intensity": 0.6}, ("anger", 0.6)),  # irritation: keep it
    ("exhales", {"emotion": "fear", "intensity": 0.6}, ("neutral", 0.3)),  # relief
    ("laughs", {"emotion": "neutral", "intensity": 0.5}, ("happy", 0.4)),
    ("chuckles", {"emotion": "sad", "intensity": 0.5}, ("happy", 0.3)),
    ("gulps", {"emotion": "neutral", "intensity": 0.5}, ("fear", 0.4)),
    ("gulps", {"emotion": "fear", "intensity": 0.9}, ("fear", 0.9)),
    ("whispers", {"emotion": "sad", "intensity": 0.6}, ("sad", 0.6)),
    ("crying", {"emotion": "sad", "intensity": 0.6}, ("sad", 1.0)),
    ("inhales deeply", {"emotion": "fear", "intensity": 0.5}, ("fear", 0.5)),
])
def test_face_cue_mapping(tag, now, expected):
    message = ex.face_cue(tag, now, NORMAL)
    assert (message["emotion"], message["intensity"]) == expected
    assert message["type"] == "emotion" and message["cue"] == tag


@pytest.mark.parametrize("tag", ["short pause", "clears throat", "exhales sharply", "not a tag"])
def test_tags_without_face_change(tag):
    assert ex.face_cue(tag, {"emotion": "sad", "intensity": 0.5}, NORMAL) is None


def test_cue_discomfort_and_case_floors():
    assert ex.face_cue("whispers", {"emotion": "sad", "discomfort": 0.1}, NORMAL)["discomfort"] == 0.7
    assert ex.face_cue("inhales deeply", {"emotion": "fear", "discomfort": 0.9}, NORMAL)["discomfort"] == 0.9
    chest_pain = case("case-101")  # pain 6, fast_shallow
    cue = ex.face_cue("laughs", {"emotion": "neutral", "pain": 0}, chest_pain)
    assert cue["pain"] == 6 and cue["breathing"] == "fast_shallow"


# ---- breathing ----

@pytest.mark.parametrize("value, expected", [
    ("normal", "normal"), ("Laboured", "laboured"), ("labored", "laboured"), (22, 22.0), (4, 4.0),
    (3, None), (61, None), (True, None), ("gasping", None), (None, None),
])
def test_valid_breathing(value, expected):
    assert ex.valid_breathing(value) == expected


@pytest.mark.parametrize("requested, baseline, expected", [
    ("slow_deep", "normal", "slow_deep"),
    ("fast_shallow", "normal", "fast_shallow"),
    ("slow_deep", "laboured", "laboured"),  # laboured stays laboured
    ("fast_shallow", "laboured", "laboured"),
    ("normal", "fast_shallow", "fast_shallow"),
    ("laboured", "fast_shallow", "laboured"),  # worse than the floor is allowed
    ("slow_deep", 26.0, 26.0),  # a fast rate is an illness floor too
    ("fast_shallow", 12.0, "fast_shallow"),
    ("nonsense", "normal", "normal"),
])
def test_breathing_floor(requested, baseline, expected):
    assert ex.breathing_with_floor(requested, baseline) == expected


def test_turn_breathing():
    assert ex.turn_breathing("fear", 0.7, NORMAL) == "fast_shallow"
    assert ex.turn_breathing("fear", 0.5, NORMAL) == "normal"
    assert ex.turn_breathing("sad", 1.2, None) == "normal"  # no presentation: normal
    assert ex.turn_breathing("fear", 0.9, LABOURED) == "laboured"
    assert ex.turn_breathing("neutral", 0.3, case("case-102")) == "laboured"


def test_every_repo_case_has_a_valid_baseline():
    for path in CASES.glob("case-*.json"):
        assert ex.valid_breathing(ex.case_breathing(json.loads(path.read_text(encoding="utf-8")))), path.name


def test_cue_breathing_respects_floor():
    assert ex.face_cue("exhales", {"emotion": "sad"}, NORMAL)["breathing"] == "slow_deep"
    assert ex.face_cue("exhales", {"emotion": "sad"}, LABOURED)["breathing"] == "laboured"
    assert ex.face_cue("laughs", {"emotion": "fear", "breathing": "fast_shallow"}, NORMAL)["breathing"] == "fast_shallow"


def test_fitting_tags():
    assert ex.fitting_tags({"emotion": "fear", "intensity": 0.5}) == ["inhales deeply", "short pause", "gulps"]
    assert "crying" in ex.fitting_tags({"emotion": "sad", "intensity": 1.2})
    assert "crying" not in ex.fitting_tags({"emotion": "sad", "intensity": 0.6})
    assert ex.fitting_tags({"emotion": "happy", "pain": 6}) == list(ex.PAIN_TAGS)


# ---- TurnFace: order and timing ----

class Hub:
    def __init__(self):
        self.emotion = {"type": "emotion", "emotion": "neutral", "intensity": 0.5}
        self.sent = []
        self.turn = 1

    async def send(self, message):
        stored = {"type": "emotion", **{k: v for k, v in message.items() if k != "type"}}
        self.emotion = stored
        self.sent.append(stored)
        return stored


def make_face(hub, case_data=NORMAL, director_pending=True, turn=1):
    return ex.TurnFace(hub.send, lambda: hub.emotion, case_data, is_current=lambda: hub.turn == turn,
                       director_pending=director_pending)


def run(coro):
    return asyncio.run(coro)


def test_cue_waits_for_the_director_then_follows_it():
    async def scenario():
        hub = Hub()
        face = make_face(hub)
        face.tag("sighs")  # the text stream reached the tag before the director answered
        await asyncio.sleep(0.05)
        assert hub.sent == []
        await face.director({"type": "emotion", "emotion": "anger", "intensity": 0.6, "pain": 0, "discomfort": 0.2})
        await face.drain()
        return hub.sent
    sent = run(scenario())
    assert [(m["emotion"], m.get("cue")) for m in sent] == [("anger", None), ("anger", "sighs")]
    assert sent[0]["breathing"] == "normal"


def test_cues_keep_text_order_and_never_block_the_caller():
    async def scenario():
        hub = Hub()
        face = make_face(hub, director_pending=False)
        for tag in ("gulps", "laughs", "short pause", "sighs"):
            face.tag(tag)  # returns at once
        await face.drain()
        return [m["cue"] for m in hub.sent]
    assert run(scenario()) == ["gulps", "laughs", "sighs"]


def test_director_failure_still_releases_cues():
    async def scenario():
        hub = Hub()
        face = make_face(hub)
        face.tag("laughs")
        await face.director(None)
        await face.drain()
        return hub.sent
    assert [m["cue"] for m in run(scenario())] == ["laughs"]


def test_slow_director_does_not_hold_cues_forever(monkeypatch):
    monkeypatch.setattr(ex.TurnFace, "DIRECTOR_WAIT", 0.05)

    async def scenario():
        hub = Hub()
        face = make_face(hub)
        face.tag("laughs")
        await face.drain()
        return hub.sent
    assert [m["cue"] for m in run(scenario())] == ["laughs"]


def test_older_turn_is_dropped():
    async def scenario():
        hub = Hub()
        face = make_face(hub, turn=1)
        face.tag("sighs")
        hub.turn = 2  # a newer request (e.g. the final version of a speculative turn) started
        await face.director({"type": "emotion", "emotion": "sad", "intensity": 0.5})
        await face.drain()
        return hub.sent
    assert run(scenario()) == []


def test_relief_breathing_returns_to_baseline(monkeypatch):
    monkeypatch.setattr(ex.TurnFace, "BREATH_HOLD", 0.05)

    async def scenario(newer):
        hub = Hub()
        face = make_face(hub, director_pending=False)
        face.tag("exhales")
        await face.drain()
        if newer:
            await hub.send({"emotion": "sad", "intensity": 0.5, "breathing": "normal"})
        await asyncio.sleep(0.15)
        return [(m.get("cue"), m["breathing"]) for m in hub.sent]
    assert run(scenario(False)) == [("exhales", "slow_deep"), (None, "normal")]
    assert run(scenario(True)) == [("exhales", "slow_deep"), (None, "normal")]  # no second restore


def test_tag_from_another_thread():
    async def scenario():
        hub = Hub()
        face = make_face(hub, director_pending=False)
        await asyncio.to_thread(face.tag, "laughs")
        await face.drain()
        return hub.sent
    assert [m["cue"] for m in run(scenario())] == ["laughs"]


# ---- the actor's face marker drives the turn's face ----

def test_marker_tag_mapping():
    assert ex.marker_tag({"emotion": "sad", "intensity": 0.7}) == "sighs"
    assert ex.marker_tag({"emotion": "fear", "intensity": 0.7}) == "inhales deeply"
    assert ex.marker_tag({"emotion": "fear", "intensity": 1.1}) == "gulps"
    assert ex.marker_tag({"emotion": "anger", "intensity": 0.9}) == "exhales sharply"
    assert ex.marker_tag({"emotion": "happy", "intensity": 0.6}) == "exhales"
    assert ex.marker_tag({"emotion": "surprise", "intensity": 1.0}) == "short pause"
    assert ex.marker_tag({"emotion": "sad", "intensity": 0.5}) is None  # calm turns stay plain
    assert ex.marker_tag({"emotion": "neutral", "intensity": 1.2}) is None
    assert ex.marker_tag(None) is None
    for steps in ex.MARKER_TAGS.values():
        assert all(tag in ex.AUDIO_TAGS for _, tag in steps)


def test_cue_of_the_same_emotion_does_not_lower_it():
    cue = ex.face_cue("chuckles", {"emotion": "happy", "intensity": 0.9}, NORMAL)
    assert cue["emotion"] == "happy" and cue["intensity"] == 0.9


def test_marker_face_first_director_only_adds_pain_and_breathing():
    async def run():
        hub = Hub()
        face = ex.TurnFace(hub.send, lambda: hub.emotion, LABOURED, is_current=lambda: True,
                           director_pending=True, actor_pending=True)
        face.actor({"emotion": "anger", "intensity": 0.9, "discomfort": 0.6})
        face.tag("sighs")
        await asyncio.sleep(0.01)
        await face.director({"type": "emotion", "emotion": "confusion", "intensity": 0.5, "pain": 4.0,
                             "discomfort": 0.9})
        await face.drain()
        return hub.sent

    sent = asyncio.run(run())
    assert [(m["emotion"], m["intensity"], m.get("cue")) for m in sent] == [
        ("anger", 0.9, None),  # the marker's face, before the director
        ("anger", 0.9, "sighs"),  # the sigh keeps the angry face
        ("anger", 0.9, None),  # the director adds its pain, never its emotion
    ]
    assert sent[-1]["pain"] == 4.0 and sent[-1]["discomfort"] == 0.6  # the marker's discomfort stays
    assert all(m["breathing"] == "laboured" for m in sent)


def test_missing_marker_uses_the_case_mood_never_the_director_emotion():
    case = {"personality": {"mood": "fear"}, "presentation": {"breathing": "normal", "pain": 4}}

    async def run():
        hub = Hub()
        face = ex.TurnFace(hub.send, lambda: hub.emotion, case, is_current=lambda: True,
                           director_pending=True, actor_pending=True)
        await face.director({"type": "emotion", "emotion": "confusion", "intensity": 0.5, "pain": 5,
                             "discomfort": 0.3, "breathing": "fast_shallow"})
        assert hub.sent == []  # waits for the marker
        face.actor_missing()
        await asyncio.sleep(0.01)
        return hub.sent, face.source

    sent, source = asyncio.run(run())
    assert [(m["emotion"], m["intensity"]) for m in sent] == [("fear", 0.4)]  # the case's mood, calm
    assert sent[0]["pain"] == 5 and sent[0]["discomfort"] == 0.3 and sent[0]["breathing"] == "fast_shallow"
    assert source == "baseline"
    assert ex.baseline_marker({"personality": {"mood": "grumpy"}}) == {"emotion": "neutral", "intensity": 0.4}
    assert ex.baseline_marker(None)["emotion"] == "neutral"


def test_emotion_names_match_the_director():
    import director

    assert ex.EMOTION_NAMES == director.EMOTIONS


def test_director_update_leaves_a_relief_cue_breathing_alone():
    async def run():
        hub = Hub()
        face = ex.TurnFace(hub.send, lambda: hub.emotion, NORMAL, is_current=lambda: True,
                           director_pending=True, actor_pending=True)
        face.actor({"emotion": "neutral", "intensity": 0.4, "discomfort": 0.2})
        face.tag("exhales")
        await asyncio.sleep(0.01)
        await face.drain()
        await face.director({"type": "emotion", "emotion": "fear", "intensity": 0.4, "pain": 0, "discomfort": 0.5})
        return hub.sent

    sent = asyncio.run(run())
    assert [(m["emotion"], m["breathing"], m.get("cue")) for m in sent] == [
        ("neutral", "normal", None), ("neutral", "slow_deep", "exhales"),
    ]  # nothing new from the director (pain 0, the marker's discomfort): no update, relief breathing kept


def test_strong_marker_keeps_its_emotion_through_a_relief_tag():
    async def run():
        hub = Hub()
        face = ex.TurnFace(hub.send, lambda: hub.emotion, NORMAL, is_current=lambda: True,
                           director_pending=False, actor_pending=True)
        face.actor({"emotion": "fear", "intensity": 0.8})
        face.tag("exhales")
        await asyncio.sleep(0.01)
        await face.drain()
        return hub.sent

    sent = asyncio.run(run())
    assert [(m["emotion"], m["intensity"]) for m in sent][:2] == [("fear", 0.8), ("fear", 0.8)]


# ---- feelings fade; tags only for a new reaction ----

def test_carried_feeling_fades_anger_fast_and_sadness_slowly():
    calm = {"personality": {"mood": "neutral"}}
    anger = {"emotion": "anger", "intensity": 0.9}
    assert ex.carried_feeling([anger], calm) == {"emotion": "anger", "intensity": 0.45, "fading": True}
    assert ex.carried_feeling([anger, None], calm) == {"emotion": "neutral", "intensity": 0.4, "fading": False}
    sad = {"emotion": "sad", "intensity": 0.8}
    assert ex.carried_feeling([sad, None, None], calm)["intensity"] == round(0.8 * 0.85 ** 3, 2)  # lingers
    # the strongest leftover wins; the case's own mood is not a leftover
    assert ex.carried_feeling([sad, anger], calm)["emotion"] == "sad"
    assert ex.carried_feeling([{"emotion": "fear", "intensity": 1.0}], {"personality": {"mood": "fear"}}) == {
        "emotion": "fear", "intensity": 0.4, "fading": False}


def test_marker_tag_only_for_a_new_reaction_and_never_the_same_twice():
    angry = {"emotion": "anger", "intensity": 0.9}
    assert ex.marker_tag(angry) == "exhales sharply"
    assert ex.marker_tag(angry, previous_tags=("exhales sharply",)) is None  # not the previous reply's tag again
    assert ex.marker_tag(angry, previous_face={"emotion": "anger", "intensity": 0.8}) is None  # going on
    assert ex.marker_tag(angry, previous_face={"emotion": "anger", "intensity": 0.4}) == "exhales sharply"  # flares up
    assert ex.marker_tag({"emotion": "anger", "intensity": 0.6}, carried={"emotion": "anger", "intensity": 0.45}) is None
    assert ex.marker_tag(angry, carried={"emotion": "fear", "intensity": 0.6}) == "exhales sharply"  # a new emotion


def test_director_tears_and_signs_reach_unreal_without_its_emotion():
    async def run():
        hub = Hub()
        face = ex.TurnFace(hub.send, lambda: hub.emotion, NORMAL, is_current=lambda: True,
                           director_pending=True, actor_pending=True)
        face.actor({"emotion": "sad", "intensity": 0.9, "discomfort": 0.5})
        face.tag("sighs")
        await asyncio.sleep(0.01)
        await face.drain()
        await face.director({"type": "emotion", "emotion": "anger", "intensity": 0.5, "pain": 0, "discomfort": 0.2,
                             "crying": 0.6, "signs": {"sweaty": 0.0, "pale": 0.4, "flushed": 0.0}})
        face.tag("exhales")
        await asyncio.sleep(0.01)
        await face.drain()
        return hub.sent

    sent = asyncio.run(run())
    assert all(m["emotion"] == "sad" for m in sent)  # the marker's emotion, never the director's anger
    update = sent[2]
    assert update["crying"] == 0.6 and update["signs"]["pale"] == 0.4 and update["discomfort"] == 0.5
    assert sent[-1]["cue"] == "exhales" and sent[-1]["crying"] == 0.6  # a later cue keeps the tears
