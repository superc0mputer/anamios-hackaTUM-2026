"""Debrief after a conversation: what the student found out and how they talked (#27, #62).

The order follows simulated-patient seminars at German medical schools (for example
Rostock's SP programme): the student assesses themselves first, then the patient gives
feedback, then the tutor sums up. Feedback follows the usual rules:
the concrete observation, its effect as an I-statement, then a wish.

The debrief is made in four parts, each one OpenAI structured-output call with its own
short task, so they run side by side and the page fills in as each one is ready:

- ``diagnosis``: the submitted diagnosis against the case, and the findings that point to it
- ``history``: the case checklist, each fact found, partly found or missed
- ``talk``: communication ratings and tutor notes on the student's own sentences
- ``coach``: an action plan, three things to do in the next interview

The page adds up the score from the checklist and the ratings, so the number it shows
always matches the ticks and ratings next to it.
"""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI, OpenAIError

from llm_client import DEFAULT_MODEL, _supports_reasoning_effort

CATEGORY_LABELS = {
    "symptoms": "Presenting complaint",
    "medical_history": "Past medical history",
    "medications": "Medication",
    "allergies": "Allergies",
    "family_history": "Family history",
    "lifestyle": "Social history and lifestyle",
    "secrets": "Things the patient holds back",
}
ENGINE_TIERS = {
    "spontaneous": "Presenting complaint",
    "on_specific_query": "Asked for specifically",
    "gated_secrets": "Things the patient holds back",
}

# Communication, rated 1 to 5. The four areas and their techniques come from the
# feedback sheet for SP seminars at Rostock (structure, WWSZ, doctor-centred, NURSE).
COMMUNICATION = {
    "structure": {
        "label": "Structure",
        "looks_for": "Introduces themselves and their role, sets the time frame, lets the patient tell their story "
                     "first, then announces the move to focused questions, closes with a summary.",
    },
    "patient_centred": {
        "label": "Listening",
        "looks_for": "Patient-centred techniques: waiting, repeating, mirroring, summarising (WWSZ). Open questions, "
                     "lets the patient finish.",
    },
    "focused_questions": {
        "label": "Focused questions",
        "looks_for": "One clear question at a time, never a series; closed questions with time to answer; everyday "
                     "words instead of jargon.",
    },
    "emotions": {
        "label": "Emotions",
        "looks_for": "Handles emotions with NURSE: naming, understanding, respect, support, exploring. Picks up cues "
                     "and worries the patient hints at.",
    },
}
ANNOTATION_KINDS = ["strength", "improve", "missed_cue", "harmful"]
DIAGNOSIS_VERDICTS = ["correct", "partly", "wrong", "none"]
FOUND = ["yes", "partly", "no"]
PARTS = ("diagnosis", "history", "talk", "coach")


class DebriefError(RuntimeError):
    """The debrief could not be made (no model, bad reply, empty transcript)."""


def case_facts(data: dict[str, Any]) -> list[dict[str, str]]:
    """Every fact a student could find out, with a stable id, its category and its text."""
    facts: list[dict[str, str]] = []
    if "schema_version" in data:
        ids = data.get("evaluation_fact_ids") or {}
        for category, label in CATEGORY_LABELS.items():
            for index, text in enumerate(data.get(category) or [], start=1):
                known = ids.get(category) or []
                fact_id = known[index - 1] if index - 1 < len(known) else f"{category}-{index:03d}"
                facts.append({"id": fact_id, "category": category, "label": label, "text": str(text)})
        return facts
    tiers = data.get("information_tiers") or {}
    for tier, label in ENGINE_TIERS.items():
        for index, text in enumerate(tiers.get(tier) or [], start=1):
            facts.append({"id": f"{tier}-{index:03d}", "category": tier, "label": label, "text": str(text)})
    return facts


def case_summary(data: dict[str, Any]) -> dict[str, Any]:
    """Who the patient is and what they have (shown on the debrief page after the talk)."""
    if "schema_version" in data:
        patient = data.get("patient") or {}
        return {
            "case_id": data.get("case_id"),
            "name": patient.get("name"),
            "first_name": str(patient.get("name") or "").split(" ")[0],
            "age": patient.get("age"),
            "character_id": data.get("character_id"),
            "diagnosis": data.get("diagnosis"),
        }
    demo = data.get("demographics") or {}
    return {
        "case_id": data.get("case_id"),
        "name": demo.get("full_name"),
        "first_name": str(demo.get("full_name") or "").split(" ")[0],
        "age": demo.get("age"),
        "character_id": None,
        "diagnosis": data.get("case_title"),
    }


def clean_transcript(raw: Any) -> list[dict[str, Any]]:
    """Keep student and patient turns with text; roles become ``student`` and ``patient``."""
    turns = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        role = {"user": "student", "student": "student", "agent": "patient", "patient": "patient"}.get(
            str(item.get("role")))
        text = str(item.get("text") or "").strip()
        if role and text:
            t = item.get("t")
            turns.append({"role": role, "text": text[:2000], "t": int(t) if isinstance(t, (int, float)) else None})
    return turns[:400]


# ---------- what every part sees ----------

VOICE_TUTOR = (
    "You are the tutor. Write to the student as 'you'. Name the patient in the third person by first name; never "
    "write as the patient ('I', 'me'). Plain, direct sentences, like a good clinical teacher talking after the "
    "station. Refer to what this student actually said; nothing that would fit any conversation. No praise padding. "
    "Never mention turn numbers or fact ids; quote or describe the moment instead."
)


def _context(data: dict[str, Any], facts: list[dict[str, str]], turns: list[dict[str, Any]],
             self_assessment: dict[str, Any]) -> list[str]:
    summary = case_summary(data)
    personality = data.get("personality") or {}
    lines = [
        "A medical student has just taken a history from a simulated patient. Judge only what is in the transcript.",
        "The transcript is automatic speech recognition of a spoken conversation. Filler words (uh, um), stutters, "
        "false starts, cut-off words and words that were plainly mis-heard ('your pee is heavier' for 'your periods "
        "heavier') are not the student's mistakes: judge what the student meant and how they said it, never the "
        "transcription.",
        "",
        f"PATIENT: {summary['name']}, {summary['age']}. Case diagnosis (the student did not know it): "
        f"{summary['diagnosis']}.",
    ]
    if personality:
        lines.append(f"Personality: {personality.get('type')}; {personality.get('description') or ''}".strip())
    lines += ["", "FACTS THE STUDENT COULD FIND OUT (id [category]: text):"]
    lines += [f"- {f['id']} [{f['label']}]: {f['text']}" for f in facts]
    lines += ["", "TRANSCRIPT (turn index, speaker, text):"]
    lines += [f"[{i}] {'Student' if t['role'] == 'student' else 'Patient'}: {t['text']}" for i, t in enumerate(turns)]
    lines += [
        "",
        "WHAT THE STUDENT SUBMITTED AFTER THE TALK:",
        f"- Diagnosis: {self_assessment.get('diagnosis') or '(nothing)'}",
        f"- Symptoms they found: {self_assessment.get('findings') or '-'}",
        f"- Notes and reasoning: {self_assessment.get('notes') or '-'}",
        "",
    ]
    return lines


def _turn(turns: list[dict[str, Any]], role: str, what: str) -> dict[str, Any]:
    indexes = [i for i, t in enumerate(turns) if t["role"] == role]
    return {"type": ["integer", "null"], "description": f"{what} One of the {role} turns {indexes}, or null."}


# ---------- the four parts: task, schema, and how the reply is checked ----------

def _diagnosis_task(facts, turns) -> tuple[list[str], dict[str, Any]]:
    task = [
        "TASK: judge the diagnosis the student submitted against the case diagnosis.",
        "verdict: correct (the same condition; other words or a more general name are fine), partly (the right "
        "direction, or the case diagnosis named only as one of several), wrong, or none (nothing submitted).",
        "clues: the ids of the two to five facts that point most clearly to the case diagnosis.",
        "note: at most 40 words. If wrong or partly: what led away from it and which findings should have "
        "pointed to the case diagnosis. If correct: which findings carried it, and anything that did not fit.",
        VOICE_TUTOR,
    ]
    schema = {
        "type": "object", "additionalProperties": False, "required": ["verdict", "clues", "note"],
        "properties": {
            "verdict": {"type": "string", "enum": DIAGNOSIS_VERDICTS},
            "clues": {"type": "array", "items": {"type": "string", "enum": [f["id"] for f in facts]}},
            "note": {"type": "string"},
        },
    }
    return task, schema


def _history_task(facts, turns) -> tuple[list[str], dict[str, Any]]:
    task = [
        "TASK: tick the history checklist. One entry for every fact id, in the order given.",
        "found: yes when the main point came out: the patient said it, or confirmed or denied it when asked (a 'no' "
        "to 'any fever?' finds the fact that she has none). partly when only part of a fact with several parts came "
        "out (asked about smoking but not drugs), or only vaguely. no when it did not come out.",
        "turn: the patient turn where it came out; check the index against the transcript.",
        "missing: for partly, the part that did not come out, a few words. Otherwise empty.",
        "how_to_ask: for partly or no, one natural question in everyday words that would have found it (the missing "
        "part). For yes, empty.",
    ]
    schema = {
        "type": "object", "additionalProperties": False, "required": ["facts"],
        "properties": {"facts": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["id", "found", "turn", "missing", "how_to_ask"],
            "properties": {
                "id": {"type": "string", "enum": [f["id"] for f in facts]},
                "found": {"type": "string", "enum": FOUND},
                "turn": _turn(turns, "patient", "Where it came out."),
                "missing": {"type": "string"},
                "how_to_ask": {"type": "string"},
            },
        }}},
    }
    return task, schema


def _talk_task(facts, turns) -> tuple[list[str], dict[str, Any]]:
    task = [
        "TASK 1: rate the student's communication in four areas on this scale, the same for every area:",
        "5 excellent: does it throughout; nothing a tutor would correct.",
        "4 good: does it well; one or two small slips.",
        "3 adequate: the basics are there, with several slips or one clear gap.",
        "2 weak: frequent slips, or one serious gap (for example a worry about safety left unexplored).",
        "1 poor: mostly absent, or the student was hurtful or alarming.",
        "Rate what the student did well as much as what went wrong. reason: one sentence on what decided the "
        "rating, about this conversation.",
        *[f"- {key}: {area['looks_for']}" for key, area in COMMUNICATION.items()],
        "",
        "TASK 2: annotations, like a tutor marking up the transcript. Three to eight notes on the student's own "
        "turns, most of them corrections, at least one strength if there was any. Pick the moments that mattered "
        "most: a cue the patient gave that went unanswered, a closed or double question where an open one was "
        "needed, medical words the patient may not know, a harmful or alarming remark, and what went well.",
        "kind, exactly one of: strength (went well); improve (could have been asked or phrased better: a closed or "
        "double question, medical words the patient may not know, a missing introduction); missed_cue (the patient "
        "hinted at a worry or feeling and it went unanswered); harmful (alarming, hurtful or disrespectful to the "
        "patient, or medically unsafe).",
        "quote: a short exact piece of that student turn's text (copy it character for character).",
        "note: what happened and why it matters, max 18 words.",
        "better: for anything but a strength, the exact sentence the student could have said at that moment. "
        "For a strength, empty.",
        VOICE_TUTOR,
    ]
    student = _turn(turns, "student", "The student turn.")
    schema = {
        "type": "object", "additionalProperties": False, "required": ["communication", "annotations"],
        "properties": {
            "communication": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["key", "score", "turn", "reason"],
                "properties": {
                    "key": {"type": "string", "enum": list(COMMUNICATION)},
                    "score": {"type": "integer", "description": "1 to 5."},
                    "turn": {**student, "description": "The student turn that shows it best, or null."},
                    "reason": {"type": "string"},
                },
            }},
            "annotations": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["turn", "kind", "quote", "note", "better"],
                "properties": {
                    "turn": {"type": "integer", "description": "A student turn index."},
                    "kind": {"type": "string", "enum": ANNOTATION_KINDS},
                    "quote": {"type": "string"},
                    "note": {"type": "string"},
                    "better": {"type": "string"},
                },
            }},
        },
    }
    return task, schema


def _coach_task(facts, turns) -> tuple[list[str], dict[str, Any]]:
    task = [
        "TASK: an action plan for the student's next interview (feed-forward): exactly three actions, the one that "
        "would make the biggest difference first. Weigh what was missed in the history (the facts above) and how "
        "the student talked. Each action is something they can do in the next conversation and check afterwards; "
        "not a summary of this one, and do not quote this conversation.",
        "action: an instruction, max 8 words ('Ask about mood, sleep and interest'). why: one sentence, what it "
        "would have given in this case. done_when: how they will know they did it, one short sentence starting with "
        "'You' ('You asked about ... before ...'). No example sentences or scripts to say: this is a list of "
        "actions, not wording. covers: "
        "the ids of the facts above this action would have found that were missed (may be empty). area: the "
        "communication area it trains, or null.",
        VOICE_TUTOR,
    ]
    schema = {
        "type": "object", "additionalProperties": False, "required": ["next_time"],
        "properties": {
            "next_time": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["action", "why", "done_when", "covers", "area"],
                "properties": {
                    "action": {"type": "string"},
                    "why": {"type": "string"},
                    "done_when": {"type": "string"},
                    "covers": {"type": "array", "items": {"type": "string", "enum": [f["id"] for f in facts]}},
                    "area": {"type": ["string", "null"], "enum": [*COMMUNICATION, None]},
                },
            }},
        },
    }
    return task, schema


TASKS = {"diagnosis": _diagnosis_task, "history": _history_task, "talk": _talk_task, "coach": _coach_task}


def _turn_of(value: Any, turns: list[dict[str, Any]], role: str | None = None) -> int | None:
    if not isinstance(value, int) or not 0 <= value < len(turns):
        return None
    return value if role is None or turns[value]["role"] == role else None


def _exact(quote: Any, text: str) -> str:
    """The quote as it stands in the text (any case), or empty when it is not there."""
    quote = str(quote or "").strip().strip("\"“”„'")
    at = text.lower().find(quote.lower()) if quote else -1
    return text[at:at + len(quote)] if at >= 0 else ""


def _check(part: str, data: dict[str, Any], turns: list[dict[str, Any]], raw: dict[str, Any]) -> dict[str, Any]:
    """Keep what fits the case and the transcript; fill in what the page needs around it."""
    facts = case_facts(data)
    if part == "diagnosis":
        verdict = raw.get("verdict") if raw.get("verdict") in DIAGNOSIS_VERDICTS else "none"
        text = {f["id"]: f["text"] for f in facts}
        clues = [{"id": c, "text": text[c]} for c in dict.fromkeys(raw.get("clues") or []) if c in text]
        return {"diagnosis": {"verdict": verdict, "note": str(raw.get("note") or ""), "clues": clues[:5]}}

    if part == "history":
        by_id = {f.get("id"): f for f in raw.get("facts") or [] if isinstance(f, dict)}
        checked = []
        for fact in facts:
            judged = by_id.get(fact["id"]) or {}
            found = judged.get("found") if judged.get("found") in FOUND else "no"
            checked.append({
                **fact,
                "found": found,
                "turn": _turn_of(judged.get("turn"), turns) if found != "no" else None,
                "missing": str(judged.get("missing") or "") if found == "partly" else "",
                "how_to_ask": str(judged.get("how_to_ask") or "") if found != "yes" else "",
            })
        return {"facts": checked}

    if part == "talk":
        rated = {c.get("key"): c for c in raw.get("communication") or [] if isinstance(c, dict)}
        communication = []
        for key, area in COMMUNICATION.items():
            item = rated.get(key) or {}
            value = item.get("score")
            communication.append({
                "key": key, "label": area["label"], "looks_for": area["looks_for"],
                "score": min(5, max(1, value)) if isinstance(value, int) else 1,
                "turn": _turn_of(item.get("turn"), turns, "student"),
                "reason": str(item.get("reason") or ""),
            })
        annotations = []
        for a in raw.get("annotations") or []:
            turn = _turn_of(a.get("turn") if isinstance(a, dict) else None, turns, "student")
            if turn is None or a.get("kind") not in ANNOTATION_KINDS:
                continue
            annotations.append({
                "turn": turn, "kind": a["kind"], "quote": _exact(a.get("quote"), turns[turn]["text"]),
                "note": str(a.get("note") or ""),
                "better": "" if a["kind"] == "strength" else str(a.get("better") or ""),
            })
        return {"communication": communication, "annotations": sorted(annotations, key=lambda a: a["turn"])[:10]}

    # coach: the action plan
    ids = {f["id"] for f in facts}
    next_time = []
    for n in raw.get("next_time") or []:
        if not isinstance(n, dict) or not n.get("action"):
            continue
        next_time.append({
            "action": str(n["action"]), "why": str(n.get("why") or ""),
            "done_when": str(n.get("done_when") or ""),
            "covers": [c for c in dict.fromkeys(n.get("covers") or []) if c in ids],
            "area": n.get("area") if n.get("area") in COMMUNICATION else None,
        })
    return {"next_time": next_time[:3]}


# ---------- the model call ----------

def _client_and_model(client: Any | None, model: str | None) -> tuple[Any, str]:
    load_dotenv()
    model = (model or os.getenv("DEBRIEF_MODEL") or os.getenv("OPENAI_MODEL") or DEFAULT_MODEL).strip()
    if client is None:
        key = (os.getenv("OPENAI_API_KEY") or "").strip()
        if not key:
            raise DebriefError("OPENAI_API_KEY is not set.")
        client = OpenAI(api_key=key, base_url=(os.getenv("OPENAI_BASE_URL") or "").strip() or None)
    return client, model


def _prepare(data: dict[str, Any], transcript: Any) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    turns = clean_transcript(transcript)
    if not any(t["role"] == "student" for t in turns):
        raise DebriefError("The transcript has no student turns to debrief.")
    facts = case_facts(data)
    if not facts:
        raise DebriefError("The case has no facts to check.")
    return turns, facts


def _ask(part: str, data, facts, turns, self_assessment, client, model) -> dict[str, Any]:
    task, schema = TASKS[part](facts, turns)
    request: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": "\n".join(_context(data, facts, turns, self_assessment) + task)}],
        "response_format": {"type": "json_schema", "json_schema": {"name": f"debrief_{part}", "strict": True,
                                                                  "schema": schema}},
        "max_completion_tokens": 6000,
    }
    if _supports_reasoning_effort(model):
        request["reasoning_effort"] = os.getenv("DEBRIEF_REASONING_EFFORT") or "low"
    try:
        response = client.chat.completions.create(**request)
        raw = json.loads(response.choices[0].message.content or "")
    except OpenAIError as exc:
        raise DebriefError(f"The model request failed: {exc}") from exc
    except (ValueError, AttributeError, IndexError, TypeError) as exc:
        raise DebriefError("The model did not return a usable debrief.") from exc
    if not isinstance(raw, dict):
        raise DebriefError("The model did not return a usable debrief.")
    return _check(part, data, turns, raw)


def grade_part(part: str, data: dict[str, Any], transcript: Any, self_assessment: dict[str, Any] | None = None,
               *, client: Any | None = None, model: str | None = None) -> dict[str, Any]:
    """One part of the debrief (see PARTS). ``client`` is an OpenAI client (tests pass a fake)."""
    if part not in TASKS:
        raise DebriefError(f"Unknown part {part!r}; choose one of {', '.join(PARTS)}.")
    turns, facts = _prepare(data, transcript)
    client, model = _client_and_model(client, model)
    result = _ask(part, data, facts, turns, self_assessment or {}, client, model)
    return {"part": part, "case": case_summary(data), "transcript": turns, **result}


def grade_conversation(data: dict[str, Any], transcript: Any, self_assessment: dict[str, Any] | None = None,
                       *, client: Any | None = None, model: str | None = None) -> dict[str, Any]:
    """The whole debrief: all four parts at the same time, merged."""
    turns, facts = _prepare(data, transcript)
    client, model = _client_and_model(client, model)
    with ThreadPoolExecutor(len(PARTS)) as pool:
        futures = [pool.submit(_ask, part, data, facts, turns, self_assessment or {}, client, model) for part in PARTS]
        merged: dict[str, Any] = {"case": case_summary(data), "transcript": turns, "parts": list(PARTS)}
        for future in futures:
            merged.update(future.result())
    return merged
