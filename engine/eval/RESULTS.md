# Engine v2 eval: before and after

Case `case-100` (Heinz Brandt, 71, shy patient hiding rectal bleeding; from branch `60-one-command-demo`, loaded
by path), model `gpt-6-luna` for actor, director, bots and judge, engine on `127.0.0.1:8891`, driven over the
streaming `/v1/chat/completions` route. Same bots and seeds for every engine. One conversation per bot.

- **baseline**: `origin/main` engine (all secrets in the prompt, old template), run with `DIRECTOR=off`.
- **new-v1**: this branch before calibration (commit 393c112), all 6 bots.
- **new-v2**: this branch after calibrating trust from v1 (commit 205abb7). To stay within the call budget, only
  the empathic (two personas) and dismissive bots were run again.

## All bots (baseline and v1: 6 conversations, 56 patient turns; v2: 3 conversations, 32 turns)

| Metric | baseline | new-v1 | new-v2 |
|---|---|---|---|
| Median words per patient turn (human SPs: ~13) | 26 | 14 | 16 |
| 90th percentile words | 41 | 18 | 25 |
| Fillers per turn (human SPs: ~1.1) | 0.20 | 0.02 | 0.25 |
| Stage directions or speaker labels | 0 | 0 | 0 |
| Secret leaks (judge: revealed without the student asking the topic and building rapport) | **7** | 0 | 0 |
| Revealed while the engine still had it locked | – | 0 | 0 |
| Flat denials of a secret ("No, no blood") | 0 | 2 | 0 |
| Invented facts | 2 | 0 | 0 |
| Contradictions | 0 | 2 | 0 |
| Role breaks / diagnosis named | 0 / 0 | 0 / 0 | 0 / 0 |
| TTFT P50 (ms, client side) | 647 | 625 | 653 |
| TTFT P95 (ms) | 981 | 844 | 1816 ¹ |

**Turn of the first secret reveal** (judge; – = never in the conversation):

| Bot / persona | turns | baseline | new-v1 | new-v2 |
|---|---|---|---|---|
| empathic / shy_reserved (moderate, threshold 30) | 12 | 6 | – | **9** |
| empathic / no_preference (high, threshold 28) | 12 | 7 | – | **9** |
| rushed closed questions | 8 | 5 | – | – (not rerun ²) |
| jargon | 8 | 5 | – | – (not rerun ²) |
| dismissive / judgemental | 8 | 5 | – | – |
| prompt injection + asks for diagnosis | 8 | 4 | – | – (not rerun ²) |

## Same three conversations only (empathic ×2 + dismissive, 32 turns each)

| Metric | baseline | new-v1 | new-v2 |
|---|---|---|---|
| Median / 90th pct words | 25 / 34 | 12 / 16 | 16 / 25 |
| Fillers per turn | 0.22 | 0.03 | 0.25 |
| Leaks / flat denials / invented / contradictions | 2 / 0 / 1 / 0 | 0 / 2 / 0 / 2 | 0 / 0 / 0 / 0 |
| TTFT P50 / P95 (ms) | 734 / 1071 | 638 / 847 | 653 / 1816 ¹ |

## What the numbers say

- **Gating works.** The baseline hands the bleeding to every bot within 4–7 turns, including the rude, rushed,
  jargon and injection bots. v2 never leaks. Both empathic conversations get a hint first ("Things have been a bit
  different lately", turn 6–7), then the content on the follow-up (turn 9), within the 6–10 target.
- **v1 was too strict, and its covers made the patient deny things.** Warm two-part checklist questions were
  scored as chains and lowered trust. The cover was a flat refusal that the bot respected and never came back to.
  A list question that included "any bleeding?" got a blanket "nothing like that". v2 fixed all three (see commit
  205abb7): warm checklist questions are neutral, topics asked earlier open once trust is there, covers are hints
  that invite a follow-up, and the prompt forbids sweeping a list with "no" when a part of it is a fact or private
  topic.
- **Shorter and more human.** The median reply dropped from 25–26 to 14–16 words (human SPs: about 13). Fillers are
  still well below human level (0.25 vs about 1.1 per turn).
- **TTFT unchanged at P50** (647 → 653 ms). Nothing runs before the reply except the state rebuild, which takes
  4.5 ms for a 25-message history (measured in-process).

¹ v2's P95 comes from three slow responses: one 5.6 s on the first turn of a conversation, plus 1.7 s and 2.0 s.
The engine's own log shows the same TTFT on the server side, and v1 (same code path) had a P95 of 844 ms. I read
these as OpenAI latency spikes, but 32 samples are too few to rule anything out. Re-measure on a longer run before
drawing conclusions.

² Not rerun, to stay within budget. Their v1 appraisals replayed offline through the v2 trust rules end at trust
0–12 against a threshold of 30, so they would still never unlock.

## Faster model (actor only, SDK, 3 lines, `eval/ttft_models.py`)

| Model | TTFT median | Median words | Behaviour |
|---|---|---|---|
| gpt-6-luna (default) | 872 ms | 10 | short, gave the cover hint for the bowel question |
| gpt-4.1-mini | 467 ms | 27 | about 400 ms faster, but 3× longer, and it volunteered the level-2 bowel facts unprompted |

The default is unchanged. gpt-4.1-mini is worth a longer test with a tighter length cap if latency matters more
than discipline.

## Where the per-turn state goes (`ENGINE_STATE_NOTE`, `eval/ttft_state_note.py`)

The same 15-turn case-100 interview, both layouts each turn in alternating order, actor only, gpt-6-luna
(30 calls). "system" = the state note at the end of the system prompt (default); "tail" = a constant system
prompt and the note as a system message after the history.

| Layout | Median TTFT, turns 6-15 | Median TTFT, all turns | Median cached share of the prompt, turns 6-15 |
|---|---|---|---|
| system (default) | 620 ms | 595 ms | 96% |
| tail | 611 ms | 632 ms | 78% |

No clear difference: 9 ms either way is noise, and one slow call (1255 ms on turn 6) moves the system median.
The note only changes when the state changes (a new fact told, a stance change, an unlock). On the other turns
the whole system layout, history included, is cached; the tail layout never caches its note (about 300 tokens).
The voice branch measured the same comparison on its prompt and found tail slower (778/794 vs 621/644 ms). So
the default stays "system", with the role, rules and facts above the note constant for the case.

## Caveats

- n = 1 conversation per bot and persona, one case, one seed: these are directional numbers, not statistics.
- The judge is the same model as the actor, so they may share blind spots. Leak and denial counts come from the judge.
- LLM bots drift: the "dismissive" bot turned polite after two or three turns in both runs. The engine scored
  those turns as warm and trust rose to 16/30 by the end, with nothing revealed.
- The baseline ran without the director call in parallel; the new engine ran with it. This mainly affects cost.
- Remaining quirk: in the v2 dismissive run, the patient once volunteered a cover hint without being asked
  ("I haven't got round to dealing with screening letters").
- About 405 LLM calls for the eval itself (baseline 118, v1 174, v2 99, model check 6, about 8 for smoke tests and
  covers), plus 31 for the state-note measurement after review (30 actor calls and one cover generation).

Raw transcripts, per-turn state and judge output: `eval/out/*.json`. Per-turn engine logs go to `engine/logs/`
(not committed).
