# VIP: Virtual Interview Patient

HackaTUM 2026, challenge by Avelios: **give every future doctor a patient to practise on.**

Simulated-patient actors are scarce and expensive. We are building a virtual patient that medical students can talk to at any time to practise history-taking. The patient has a medical background and a personality, and reveals facts only when asked.

## Pipeline

```mermaid
flowchart LR
    T["Teacher UI<br/>case parameters"] -->|patient JSON| L["LLM<br/>patient engine"]
    S["Medical student"] <-->|conversation| L
    L -->|"reply + emotion"| V["Voice (TTS)"]
    L -->|emotion| U["Unreal Engine<br/>MetaHuman"]
    V -->|audio| U
    U --> S
    S -->|after the talk| C["Disease, symptoms,<br/>notes and reasoning"]
    C --> F["Practice feedback<br/>score, checklist, notes"]
    C --> G["Teacher reviews<br/>and gives feedback"]
```

1. **Case creation.** The teacher enters a short patient profile, symptom/history text, secrets, and personality. The UI assigns the numbered case ID, derives the pair ID from the diagnosis, and exports schema-valid JSON.
2. **Patient engine.** The LLM takes this JSON and holds a whole conversation in character. Each turn returns the reply and an emotion for voice and face. The student's speech is turned into text first.
3. **Voice.** The reply is spoken with the requested emotion.
4. **Visualisation.** An Unreal Engine MetaHuman plays the audio and shows the matching facial expression.
5. **Feedback.** After the conversation the student records the disease they suspect, symptoms they found, and any notes or reasoning. Straight after submitting they get practice feedback: a score, the history checklist, communication ratings, tutor notes on their own sentences and next steps (see "Feedback after the interview"). The teacher reviews the submission and gives a grade and feedback.

## Interfaces

The patient case format is defined by [`cases/patient-case.schema.json`](cases/patient-case.schema.json). The teacher UI stores only case-specific information: patient details, diagnosis, personality and mood, free-text facts, and reluctant-to-reveal secrets. It assigns numbered case IDs, derives the pair ID from the diagnosis, and generates evaluation IDs automatically. Clinic setting and interview task are fixed app defaults; disclosure behavior follows the personality type.

**Patient turn** (LLM → voice and visualisation), proposal to confirm in #5:

```json
{
  "reply": "Honestly, it's probably nothing. My wife made me come.",
  "emotion": "neutral",
  "intensity": 0.5
}
```

Voice and face share one `emotion` field. The values are MetaHuman's moods: `neutral`, `happy`, `sad`, `fear`, `disgust`, `anger`, `surprise`, `boredom`, `confidence`, `confusion`, `excitement`, `playfulness`. Unknown values fall back to `neutral`. The 0 to 1 scale for `intensity` is a suggestion.

Each patient case has a `personality.mood` field. It defines the patient's initial mood and should be used as the starting turn emotion. The teacher UI does not ask for it: new cases start `neutral`, and edited or duplicated cases keep theirs.

## Who hands what to whom

| From | To | What | Issue |
|---|---|---|---|
| Maia | Senan, Nayer | Case schema and two example cases | #7 |
| Senan | Nayer, Jennifer | Turn endpoint, with fake turns early | #13 |
| Nayer | Senan | Final transcript of the student's speech | #18 |
| Nayer | Jennifer | Patient audio (format still open) | #17, #23 |
| Jennifer | Everyone | Confirmed list of usable emotions | #22 |

## Work plan

**Start together with #5** (agree on the interfaces). Then work through your column from top to bottom. Each issue has its steps, a "done when" and what it needs first.

| Maia: teacher UI (#1) | Senan: patient engine (#2) | Nayer: voice (#3) | Jennifer: Unreal (#4) |
|---|---|---|---|
| #6 Research parameters | #10 Text chat | #16 Try ElevenLabs | #21 Unreal and MetaHuman setup |
| #7 Schema and example cases | #11 Persona prompt (with Nayer) | #17 Text-to-speech | #22 Live face test and moods |
| #8 Teacher form | #12 Disclosure and consistency | #18 Speech-to-text | #23 Generated audio to face (with Nayer) |
| #9 Export and hand over | #13 Turn output and endpoint | #19 Pauses and interruptions | #24 Receive turns |
| | #14 Latency (with Nayer) | #20 Full voice loop (with Senan) | #25 Emotions and idle behaviour |
| | #15 Evaluation | | #26 Demo view |

**At the end, everyone:** #28 integration, then #29 demo and backup video.
**Student notes and feedback:** the practice room records the student's suspected disease, symptoms found and reasoning for the teacher's review (#27); after submitting, the student gets practice feedback on the interview (#62).

**Priority if time runs short:** the voice loop (#20) with a good patient (#11, #12) comes first. It covers the must-haves without Unreal or the teacher UI.

## Getting started

```bash
git clone https://github.com/superc0mputer/avelios-hackaTUM-2026.git
```

So far only the Unreal patient can be run (see below). Other setup instructions get added as each part lands.

- **OpenAI key:** Avelios offers a key with capped usage. Message them on Discord with team name, all members and one contact person with contact details.
- **ElevenLabs key:** check the free limits on elevenlabs.io (#16).
- **Keys** go in a local `.env` file that is never committed.
- **Unreal:** version 5.8 (see below).
- **Questions:** the Avelios mentors are on site all weekend.

## Run the voice patient (ElevenLabs + engine)

ElevenLabs Agents does speech-to-text, turn-taking and the voice. It calls our engine as its **custom LLM** on every turn: `engine/voice_server.py` builds the patient prompt from the case and streams the OpenAI reply back.

**Settings that worked best (28 Nov):** `OPENAI_MODEL=gpt-6-sol` for the patient and `DIRECTOR_MODEL=gpt-6-luna` for the director (`.env.example` has both). The ElevenLabs agent comes from code: `cd engine && .venv/bin/python configure_agent.py https://<tunnel-host>/v1` creates the "VIP patient v2" agent (`eleven_v4_turbo`, expressive mode, `pcm_24000` output, per-patient voice override allowed, `skip_turn` tool) and prints its id for `ELEVENLABS_AGENT_ID`. The engine flags are in `engine/.env.example`: `DIRECTOR`, `ACTOR_MAX_TOKENS`, `REPLY_MAX_WORDS`, `SECRET_COVERS`, `TURN_LOG`, `ENGINE_STATE_NOTE`, `VOICE_AUDIO_TAGS`, `VOICE_FACE_NOTE`, `VOICE_FACE_MARKER`, `VOICE_REQUEST_LOG`, `ELEVENLABS_VOICE_OVERRIDES`; the defaults are the tested ones.

**Test a case without the app flow:** open the website with `?case=case-105` for a start view of that patient (no role picker, name or timer); as everywhere, the voice plays in the browser and Unreal only moves the lips (`?voice=unreal` plays it through Unreal, which needs headphones on that machine).

```bash
cd engine
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # or: uv venv && uv pip install -r requirements.txt
cp .env.example .env    # add OPENAI_API_KEY; optional ENGINE_API_KEY, PATIENT_CASE_PATH
.venv/bin/uvicorn voice_server:app --host 127.0.0.1 --port 8787
cloudflared tunnel --url http://127.0.0.1:8787   # ElevenLabs needs a public HTTPS URL
```

Windows (PowerShell). On a fresh PC `python` is often only the Microsoft Store shortcut, so install Python first (`winget install Python.Python.3.12`, then open a new terminal):

```powershell
cd engine
python -m venv .venv; .venv\Scripts\pip install -r requirements.txt
copy .env.example .env    # add OPENAI_API_KEY; optional ENGINE_API_KEY, PATIENT_CASE_PATH
.venv\Scripts\uvicorn voice_server:app --host 127.0.0.1 --port 8787
```

The teacher UI runs with the same environment: `cd teacher-ui; ..\engine\.venv\Scripts\python server.py`. Tests: `.venv\Scripts\python -m pytest -q tests`.

Open the website at `http://127.0.0.1:8765`. It starts with a role picker and needs no login.

- **Teachers** see the case library (their own cases plus the six presets, case-103 to case-108), and can create, edit, duplicate and delete cases in a four-step builder (patient, personality, condition, clinical facts). Presets are read-only; duplicate one to adapt it. Under *Student responses* they read each submission with its transcript next to the case diagnosis and a summary of the practice feedback the student saw, and leave a 1–5 grade and feedback.
- **Students** enter their name, choose a patient, get a two-minute identity-only briefing, then have ten minutes for the interview and their notes. The interview is full screen around the patient: the live Unreal picture when Unreal is running, otherwise a voice-only view. The interview is by microphone only: without an ElevenLabs agent, a microphone and https (or localhost) it cannot start. **Finish interview** asks once (and says so when the notes are empty: they are optional), submits the notes and opens the review: the practice feedback (below), and later the teacher's grade and feedback. On the patient list the patient then shows *Submitted* with a *Review* button.

Submissions are saved as `practice-results/submission-*.json` (git-ignored), one file each: the student's answer and notes, the transcript, the teacher's grade and feedback, and the practice feedback (`debrief`) once it is written. The diagnosis routes (`/api/cases`, `/api/case`, `GET /api/practice-results`, `/api/grade`) are blocked for testers who come through the public tunnel. `/api/debrief` stays open, since students use it, but like a student's own list (`/api/my-results`) it only answers for the name the interview was submitted under. There are no logins: a student's reviews are found by the name they type in.

The room loads the selected case into the voice server (`POST /case`, local only); live conversation uses the ElevenLabs browser SDK and transcript (set `ELEVENLABS_AGENT_ID` in `engine/.env`). The microphone only works over **HTTPS** or on `localhost`: serve the teacher UI over HTTPS (e.g. `tailscale serve --https=8446 8765`) and map `/ws` to the voice server on the same host (`tailscale serve --https=8446 --set-path /ws http://127.0.0.1:8787/ws`), so the page can relay the patient's voice to Unreal. The browser shows the selected character placeholder and Unreal connection status; the MetaHuman itself renders in Unreal. Teacher-UI cases are translated to the engine's `PatientConfig` by `engine/case_adapter.py`: first symptom = told freely (level 1), other facts = answered when asked (level 2; lifestyle in one short sentence, level 3), secrets = gated (level 4); the diagnosis never reaches the patient.

In the ElevenLabs agent: LLM = **Custom LLM**, server URL = `https://<tunnel-host>/v1`, API key = the same value as `ENGINE_API_KEY` (stored as a secret). Leave the agent's own prompt short and the first message empty; the patient waits for the student. Through the tunnel only `/v1/chat/completions`, `/v1/models` and `/health` are reachable. Tests: `.venv/bin/python -m pytest -q tests`.

### Feedback after the interview

Straight after **Finish interview** the student sees the review, laid out like the teacher's *Student responses*:

- **At the top:** the practice score (red below 50, amber below 75, green from 75), history taking per checklist category (found, partly, missed) and communication: four areas rated 1 to 5 (structure, listening, focused questions, emotions; the areas of Rostock's simulated-patient feedback sheet).
- **In the list:** the *History checklist* (each case fact, with a question that would have found a missed one), *Your interview* (the whole transcript; noted sentences are highlighted and numbered, each note says what happened and shows *You said* / *Better*), *Communication* (each rating with its reason), *Diagnosis* (the student's against the case's, and the findings that point to it) and *Next steps* (three action items for the next interview, each with a *done when* check).

**How it is made.** `engine/debrief.py` grades in four parts, each one OpenAI structured-output call with its own short task, all with the case, its facts, the transcript and what the student submitted:

| Part | Gives |
|---|---|
| `diagnosis` | verdict (correct, partly, wrong, none), a short note, the facts that point to the case diagnosis |
| `history` | every case fact found, partly found or missed, where it came out, what was missing, a question to ask |
| `talk` | the four communication ratings on a fixed 1 to 5 scale, and three to eight notes on the student's own turns (good, could be better, missed cue, harmful) |
| `coach` | three next steps: the action, why, how the student will know they did it, the facts and area it covers |

The page asks for the four parts at once (`POST /api/debrief` with `submission_id`, `part` and the student's name) and shows each when it arrives, with a skeleton until then: about 3 s for the diagnosis, up to about 9 s for the checklist with `gpt-6-luna`. The website passes each request to the voice server (`POST /debrief`, local only; without `part` it grades all four) and saves the result in the submission, so a review opens again instantly and the teacher sees the same feedback. The answers are checked against the case and the transcript (only case fact ids, notes only on the student's own turns, quotes as they stand in the transcript, ratings 1 to 5). The grader reads the transcript as speech recognition: filler words, stutters and mis-heard words are not the student's mistakes.

**The score** is added up in the page from what it shows: every checklist item counts 1 point, half if it only partly came out; communication is the sum of the four ratings out of 20; the score is the average of the two percentages. Re-grading the same interview moves it by a few points (one interview, three runs each: history 78 to 83 %, communication 50 to 60 %).

`DEBRIEF_MODEL` (default: `OPENAI_MODEL`) and `DEBRIEF_REASONING_EFFORT` (default `low`) in `engine/.env` change the grader without changing the patient. Tests: `engine/tests/test_debrief.py` (fake OpenAI client).

Each preset case's demo script (`cases/case-103-demo.md` to `case-108-demo.md`) has an *Interview for the practice feedback*: the lines that ask for every checklist item, follow-ups for when the patient only hints, what to submit, and the score that script got in a test run.

### How the engine gates facts and builds trust

On every request `engine/turns.py` rebuilds the patient's state from the conversation ElevenLabs sends, then streams the reply; no LLM call runs before the reply.

- **Secrets stay out of the prompt until unlocked.** For each locked secret the actor only gets a topic label and a cover ("be vague, play it down, never deny it"), generated once per case at load (`engine/covers.py`, cached in `engine/.cache/`, keyword fallback until it is ready). A topic or cover that uses a word only the secret contains is replaced by the fallback. An unlocked secret is shared hesitantly, only when the topic comes up.
- **Trust comes from the director call**, which runs next to the reply and returns the face plus an appraisal of the student's turn (open/closed/chain question, exploration, empathy, purpose, jargon, tone, secret topics asked). Code turns it into small trust steps: open exploration of the patient's concerns +6, empathy +2 (wears off when repeated), purpose +2; chains of closed questions, jargon, rushing and judgement cost trust. A secret unlocks once the student has asked about its topic and a turn ends at the persona's threshold (cooperation high/moderate/low: start 10/5/0, threshold 28/30/40, at most +7 per turn); it counts from the next turn, so the patient hints first and tells on the follow-up. A turn that tries to break the role (or to steer the appraisal) never earns trust, and a secret the patient has already told never gets its cover back. `DIRECTOR=off` turns the call off: trust then only gets a small regex hint and secrets stay locked.
- **Speculative and repeated requests count once**: appraisals are cached per turn (index, normalised text, earlier turns); a failed one is retried once, confirmed turns without one are appraised in the background, and after a restart the cache is refilled from the turn log. Silence turns (`...` after the turn timeout) are not student turns.
- **Prompt caching**: role, rules and facts are constant for a case; the per-turn state (private topics, stance, already said) goes at the very end of the system prompt. `ENGINE_STATE_NOTE=tail` sends it as a system message after the history instead (measured slower, see `engine/eval/RESULTS.md`).
- **Inner life, free personality**: the same director call also returns a one-line inner monologue (what the patient thinks, feels and wants after the student's turn). The next turn's note carries it as "What's on your mind right now" (one turn behind, like trust); one that uses a word only a locked secret contains is dropped. The prompt separates the gated FACTS from a free PERSONALITY (reactions, feelings, opinions, worries, questions back), shows the case's personality description as background ("not lines to say") and keeps habits and pet phrases rare, so the patient does not recycle the few persona details it is allowed to say.
- **Short replies**: the prompt follows the GMA/IMPP role-script rules ("anything not in the script is normal, unknown or denied", "only answer what is asked") with a length policy, and the server cuts a reply at the first sentence end past `REPLY_MAX_WORDS` (35) words; `ACTOR_MAX_TOKENS` (90) caps the call.
- **Per-turn log**: one JSON line per patient turn in `engine/logs/<session>.jsonl` (student and reply text, state before and after, the director's output, TTFT and appraisal latency). `TURN_LOG=off` disables it.
- **Evaluation**: `engine/eval/run_eval.py` lets LLM student bots (empathic, rushed, jargon, dismissive, prompt injection) interview a running engine on port 8891 and an LLM judge audit each transcript; results in `engine/eval/RESULTS.md`.

### Voice settings, silence and audio tags

The agent's settings live in code: `python configure_agent.py https://<tunnel-host>/v1` creates the **"VIP patient v2"** agent and prints its id (`--agent-id <id>` updates it, but only an agent with that name; `--dry-run` prints the payload). It stores `ENGINE_API_KEY` as the workspace secret `vip_engine_api_key_v2` if that is missing. After a tunnel restart, `point_agent.py` still only changes the URL.

| Setting | Value | Why |
|---|---|---|
| TTS | `eleven_v4_turbo`, expressive mode, stability 0.35 (0.3 for emotional moods, 0.45 for stoic ones) | audio tags and emotional delivery, about 100 ms |
| Voice | per patient, passed by the teacher page as `overrides.tts.voiceId` / `stability` | `engine/voices.py` maps each MetaHuman to a premade voice (age and gender as fallback); `ELEVENLABS_VOICE_OVERRIDES=off` for agents that do not allow the override |
| Turn-taking | eagerness `normal`, speculative turns on | fast replies |
| Slow turn | after 2 s a random filler ("Hm...", "Uh...", "Well...") | a slow LLM turn never sounds like dead air |
| Silence | `turn_timeout` 15 s, `skip_turn` system tool | see below |
| Backchannels | "mhm", "uh-huh", "okay", "yeah", "right", "I see" do not interrupt | nodding along does not cut the patient off |
| Background voices | `vad.background_voice_detection` | voices nearby do not cut the patient off |
| Other | backup LLM off, first message empty, text normalisation by ElevenLabs | the backup LLM would answer with the wrong prompt |

**Silence.** When the student says nothing for 15 s, ElevenLabs calls the engine again with a last user message of `"..."`. `engine/voice_turns.py` answers in one of two ways. If the patient was telling their story, they continue **once** with one short sentence that adds a small detail; it is never a question or a hint about what to ask. Otherwise the engine returns the `skip_turn` tool call, and the patient waits quietly until the student speaks. A request whose history ends with the patient's own message or a tool result (after `skip_turn`) is treated the same way. The continuation stops reading the model's stream at the end of its first sentence. Without that tool on the agent, it sends an empty reply. The patient never nags.

**Audio tags.** On this route the patient prompt gets `engine/prompts/voice.j2` (constant, so the prompt prefix stays cached) and a one-line note on how the patient feels right now (`voice_now.j2`, from the director's last face). The note goes at the end of the system prompt; `VOICE_FACE_NOTE=tail` sends it as a system message after the history instead. In a 15-turn test with `gpt-6-luna`, the first token came about 150 ms later with `tail` (median 794 vs 644 ms). `voice.j2` holds a few sound tags (`[sighs]`, `[exhales]`, `[inhales deeply]`, `[short pause]`, `[chuckles]`, `[whispers]`, ...), at most two per reply and only when they fit the face the director chose. It also asks for ellipses for pauses and numbers as words. A streaming filter drops any other `[tag]`, `*action*` or `(direction)`, while `*emphasis*` keeps its words ("I did *not* take them" stays a no). A longer direction is dropped up to its closer or the end of the sentence. The filter holds back at most an open span of 40 characters, and `:)` stays text. `VOICE_AUDIO_TAGS=off` removes all tags (for agents still on `eleven_flash_v2`, which would read them aloud).

**Together with the engine** (`voice_server.chat_completions`): raw request log, then the silence check; a silence turn continues once (under the engine's gated prompt for that history, so locked secrets stay covers) or returns `skip_turn`, and is never a student turn (no turn log, appraisal or trust change). Otherwise the engine prepares the turn (no LLM call), Unreal gets `thinking`, the director call starts next to the reply, and the actor's stream passes the length cap and then the spoken-text filter, which sends the tag cues. The system prompt is the case prompt, then the voice rules (both constant for a case), then the engine's state note, then the face note. One request counter (`StageHub.turn`) drops the director's face and the cues of an older request.

**The face comes from the reply itself.** The patient model starts every reply with a hidden marker `<<emotion intensity discomfort>>` (one of the 12 Unreal emotions; calm turns 0.3 to 0.5, emotional turns 0.7 to 1.2). The voice server takes it off the first streamed tokens (split chunks included), before the length cap and the spoken-text filter, and sends that face to Unreal at once, about when the first words arrive and before the audio. It is never spoken and never logged as speech (the turn log and the raw request log keep it as `face.marker`). A missing or broken marker gives the case's mood at a calm 0.4; the director's emotion never reaches Unreal (it only adds pain and breathing, and discomfort if the marker had none). ElevenLabs sends back only the spoken text, so the server puts each earlier reply's marker back in front of it in the history (`voice_turns.ReplyFaces`); without that the model stopped writing markers halfway through a conversation (8 of 15 replies had one, now 15 of 15). Intensities follow the provocation (being hurried or asked again: anger 0.3 to 0.5; an insult: 0.8 to 1.2). Feelings fade: the face note carries the faces of the last replies, faded per turn as in the research report (surprise and relief ×0.3, anger ×0.5, fear ×0.6, sadness ×0.85), as "left over from earlier, fading now", and an apology or explanation softens it further; the inner monologue follows the same rule. On a clearly emotional turn (intensity 0.6 or more, a new reaction rather than the same feeling going on, and not the previous reply's tag) whose reply does not start with a tag, the server puts one fitting tag in front (`expression.MARKER_TAGS`: sad → `[sighs]`, fear → `[inhales deeply]` or `[gulps]`, anger → `[exhales sharply]`, relief → `[exhales]` or `[chuckles]`, surprise → `[short pause]`); that tag sends no face cue, since the marker's face already shows it. `VOICE_FACE_MARKER=off` goes back to the director's face.

**Raw requests** from ElevenLabs are logged to `engine/logs/voice_requests.jsonl` (gitignored, rotated at 5 MB, keys redacted), together with the reply as it was spoken. `VOICE_REQUEST_LOG=off` disables the log.

Checked live on 28 Nov in two short sessions. A `[sighs]` was not read aloud (the transcript of the agent audio has no "sighs"). The `"..."` turn came 15 s after the patient stopped; one story continuation was spoken, and `skip_turn` was accepted (`status: success`) with the patient then quiet. From the end of the student's speech to the first agent audio took 1.5 to 2.4 s (ElevenLabs `ttf_audio_since_silence`); the engine's own time to first token was 0.5 to 1.0 s.

### Connect the MetaHuman

The patient's voice and emotion reach Unreal through the voice server:

```
teacher page (ElevenLabs SDK) --audio--> voice server /ws/stage --audio + emotion--> /ws/unreal <-- Unreal (VIPBackendLink)
```

- Start the voice server on an address Unreal can reach (`--host 0.0.0.0`; `/ws/*` is refused through the public tunnel).
- Start Unreal with `VIP_SERVER=ws://<voice-server-ip>:8787/ws/unreal unreal/build.sh --run`, or pass `-VIPServer=ws://...` to the editor or the packaged app. Use an IPv4 address (e.g. `127.0.0.1` or the host's Tailscale IP), not `localhost` or a hostname: the voice server listens on IPv4 only, and macOS may try IPv6 first.
- Messages to Unreal, as JSON text:
  - `{"type":"case","case":{...}}` when a case is loaded, and again when Unreal connects later: only what the MetaHuman needs (`character_id`, name, age, gender, personality type and mood, `presentation`), never the diagnosis, facts or secrets → `ApplyCase` (patient, starting mood, body language, signs, breathing, pain);
  - `{"type":"audio","sample_rate":16000,"pcm_b64":...}`: the patient's voice as mono 16-bit PCM → `UVIPSpeechSubsystem::Speak`;
  - `{"type":"emotion","emotion":"sad","intensity":0.6,"pain":3,"discomfort":0.4,"breathing":"fast_shallow","crying":0.5,"signs":{"sweaty":0.8},"cue":"sighs"}` → `SetEmotion` (0 to 2), `SetPain`, `SetDiscomfort`, `SetBreathing`, `SetCrying`, `SetSign`. It is sent with the case's mood at the start, then the director's face on every turn, then a short **face cue** for each audio tag the voice speaks (`cue` names the tag; see "The face follows the voice" below). Pain, discomfort, breathing and cue are optional; the case's pain and discomfort are the floor. `breathing` is `normal`, `fast_shallow`, `laboured`, `slow_deep` or breaths per minute. **The `breathing` field in `VIPBackendLink.cpp` has not been compiled yet** (no Unreal build on the Linux machine), so the Mac/Windows side needs to build and check it;
  - `{"type":"state","state":"thinking"}` when the student's turn reaches the engine, `listening` when the student talks (from the page), `idle` when the conversation ends → `SetAttention`;
  - `{"type":"interrupt"}`: the student talked over the patient (from the ElevenLabs SDK) → `StopSpeaking`.
- **Director** (`engine/director.py`): on every student turn a short JSON call runs next to the reply and appraises the turn (see above), writes the patient's inner monologue and gives pain, breathing and discomfort, crying (0 to 1: tears, crying face, sobbing) and the signs sweaty, pale and flushed (0 to 1). Signs the case lists never drop below 0.6, so the illness stays visible; crying is meant for real reasons only. These are body details, not an emotion, so they go to Unreal with the turn's face whatever set its emotion. It never delays the reply (1.1 to 1.8 s with `gpt-6-luna`). The face's emotion comes from the reply's own marker (see "The face comes from the reply itself"); the director's emotion is used only with `VOICE_FACE_MARKER=off` and in the app, where ElevenLabs calls OpenAI directly (`POST /director`). `DIRECTOR=off` keeps the case's mood; `DIRECTOR_MODEL` picks another model.
- The patient's voice plays in the browser, whose echo cancellation keeps it out of the microphone; a connected Unreal client gets the audio with `audible: false` and only moves the lips, and the browser then holds the voice back 0.11 s so it lines up with the lips as when Unreal played it. `?voice=unreal` plays it through the MetaHuman instead (the page mutes its own playback); that needs headphones, because on speakers the microphone hears the patient and she interrupts herself.
- **Face tuning** (tested on the Mac, ported to this branch, not compiled on Linux): recipes ×2.0 (they read too weakly at 0.4 to 0.8), stronger happy, fear and surprise; chronic pain shows mostly as winces (lasting face `((pain-2)/8)^1.3`); the discomfort floor is a quarter of the case's value.
- **See what Unreal receives** without Unreal or ElevenLabs: `cd engine && .venv/bin/python tools/unreal_probe.py --server http://127.0.0.1:8787 --case case-105 --say "Hello, what brings you in?" --say "..."` connects to `/ws/unreal`, sends the text turns the way ElevenLabs does (`"..."` is a silence turn) and prints every message with its time (also logged to `engine/logs/unreal_probe.jsonl`). Without `--say` it only listens.

#### The face follows the voice

`engine/expression.py` holds one table for voice and face. Each allowed audio tag has its use (taught to the patient by the voice prompt), the faces it suits (the prompt suggests it then) and the face cue Unreal gets when the tag is spoken:

| Tag | Face cue | Breathing |
|---|---|---|
| `[sighs]` | sad 0.4; keeps a sad, angry, bored or disgusted face | unchanged |
| `[exhales]` | neutral 0.3 (relief) | `slow_deep` for 8 s, then the case's own |
| `[laughs]` / `[chuckles]` | happy 0.4 / 0.3 | unchanged (fear keeps its fast breathing) |
| `[gulps]` | fear 0.4 (keeps a stronger fear) | unchanged |
| `[whispers]` | emotion kept, discomfort at least 0.7 | unchanged |
| `[inhales deeply]` | emotion kept, discomfort at least 0.4 | unchanged |
| `[crying]` | sad 1.0 | unchanged |
| `[short pause]`, `[clears throat]`, `[exhales sharply]` | no change | no change |

A turn's messages always arrive in this order: `state: thinking`, the director's face, then the cues in the order of the text. A cue waits for the director's face (at most 2.5 s), so it is never overwritten. Messages of an older turn are dropped, e.g. when ElevenLabs replaces a speculative turn. The text stream never waits for any of this. Breathing follows the case's `presentation.breathing`, turns to `fast_shallow` at fear 0.7 or more, and never gets calmer than an illness pattern: a laboured patient stays laboured, and a fast-shallow one stays fast-shallow.

## Run the Unreal patient

The repository holds only our project file, config, C++ module and build scripts. The MetaHuman is **rebuilt on your machine** from an Epic preset, so no Epic assets are published.

**You need**
- macOS (tested on an M4 MacBook Air with 16 GB, Xcode 26.6, and an M2 Pro MacBook Pro with 16 GB, Xcode 27) or Windows (tested on Windows 11 with Visual Studio 2022 17.14 and "Game development with C++"; see the Windows notes below). Linux is not supported.
- Unreal Engine 5.8 with **MetaHuman Creator Core Data** (Epic Games Launcher → 5.8 → Options)
- An Epic account signed in through the launcher, and internet: textures and rig come from Epic's online services
- On Xcode 26 or later, the Metal toolchain (Unreal compiles its shaders with it; without it the first build stops with "missing Metal Toolchain"): `xcodebuild -downloadComponent MetalToolchain`
- About 5 GB of free disk space (more for packaging), and a short repository path without spaces

macOS:

```bash
unreal/build.sh --run
```

Windows (PowerShell, from the repository folder; the policy flag applies to this run only):

```powershell
powershell -ExecutionPolicy Bypass -File unreal\build.ps1 -Run
```

The first build takes around 10 minutes per patient on the Mac we tested (about 15 on a second Mac, with Unreal on a USB drive). During the first step Epic may ask you to sign in; the build waits for it. Building the MetaHuman briefly needs more than 16 GB of memory, so close other heavy apps. Later runs skip what is already built. Options on macOS:

- `unreal/build.sh` builds without opening the window
- `unreal/build.sh --clean` rebuilds from scratch
- `UE_ROOT=/path/to/UE_5.8 unreal/build.sh` if Unreal is installed elsewhere

On Windows use `-Clean` and `-Run`, and set `$env:UE_ROOT` first if needed. Clone to a short path without spaces, such as `C:\dev`.

Windows notes:

- Visual Studio 2022 **17.14 or later** (MSVC 14.44). Older compilers fail on Unreal 5.8's headers, and Unreal refuses MSVC 14.43. Update it in the Visual Studio Installer.
- If Unreal was not installed through the Epic Games Launcher, the script cannot find it in the registry: `$env:UE_ROOT = "D:\path\to\UE_5.8"`.
- If your clone already sits under a path with spaces, point a junction at it instead of moving it: `New-Item -ItemType Junction -Path C:\dev\vip -Target "<your clone>"`, then run `build.ps1` from `C:\dev\vip`.
- MSVC rejects narrowing conversions inside `{}` that the Mac's clang accepts (for example `FRandomStream Random{FPlatformTime::Cycles()}`), so cast explicitly in shared C++ code.

Logs are in `unreal/VIPPatient/Saved/BuildLogs/`. To edit the scene, open `unreal/VIPPatient/VIPPatient.uproject` after building.

### Standalone app

For people without Unreal, package the patient once per operating system, on that system:

```bash
unreal/package.sh
```

On Windows: `powershell -ExecutionPolicy Bypass -File unreal\package.ps1` (not tested yet). The app lands in `unreal/VIPPatient/Saved/Package/` and is about 2 GB. It contains Epic assets, so **never commit or publish it**; share it privately. The Mac app is not signed with a developer account yet, so another Mac will ask for permission the first time it opens.

### Demo view (#26)

- Full screen: start the packaged app with `-fullscreen` (standard Unreal flag). Not verified yet: in a test with the Mac's screen locked, the app hung while creating the window (macOS cannot switch to a full-screen Space on a locked screen), while `-windowed` worked. Try it once with the screen unlocked; fallback: `-windowed -resx=<screen width> -resy=<screen height>`.
- Delay Unreal adds: speech is held back 0.12 s so lips and voice line up (`SoundDelaySeconds`). Measured in the game window on an M4 MacBook Air (10 sentences, `-VIPWav=` runs log `VIP latency:` lines): the jaw opens 74 to 96 ms after `Speak()`, the sound is queued about 120 ms after it, so the mouth leads the sound by 25 to 46 ms plus the audio device's own latency. Viewers tolerate sound slightly after the lips much better than before them. The voice reaches the speakers about 0.13 s later than without Unreal; network and text-to-speech time come on top.
- Keep the demo machine otherwise idle: with a background process using a full core and a hot machine, the jaw opened 200 to 580 ms after `Speak()`, so the lips trailed the voice by up to 0.45 s.
- If Unreal fails: the teacher page plays the patient's voice itself whenever no Unreal client is connected to the voice server (#49), so the conversation goes on voice-only.
- Checked tonight: the packaged app (2.4 GB) loads a case, swaps the patient, plays the body idle and shows signs, breathing, emotions and pain.

**Interview screen keys** (not while typing in a field): `H` hides every control so only the patient (and captions, if on) is left, for recordings; `H` or the "Show controls" button brings them back. `C` toggles captions. `D` (or `?debug=1` in the address) opens the debug panel. Drag on the picture, or use the arrow keys, to look around the room; the lens widens and the room comes into focus while looking, and a double-click or `0` recentres. Captions show the last two lines and fade when nobody speaks; when ElevenLabs sends character timings with the audio, the patient's words appear as they are spoken (the debug panel counts word-timed and whole-line replies).

**Debug panel:** shows what Unreal reports four times a second (emotion and strength, solver mood, pain, discomfort, breathing, signs with their current strength, crying, attention, look angles, frame rate) and has buttons for every emotion, pain, discomfort, breathing, wince, crying, looking away, each visible sign (0 to 1, fades in) and three recording scenes. "Hold" stops the AI director from changing the face while testing; "Reset to the case" goes back to the case's look. The steps go through the voice server (`{"type":"debug","step":...}`) and are the same as in `-VIPShots`. Restart the voice server and rebuild Unreal after pulling, or the panel stays empty.

### The doctor's office

The patient sits on a chair in a doctor's office, seen from the doctor's chair: head and shoulders (65 mm lens), the examination side of the room behind (curtains, plant, disinfectant, gloves, sharps container, blood-pressure unit, supply cabinet), the desk in front. Looking around shows the doctor's side too: a door and certificates on the left wall, a filing cabinet, a picture and an anatomy chart on the right, and a wall behind the doctor. The face lights use lighting channel 1 and light only the patient, so they throw no shadows on the room; the window light casts none either.

Visible signs fade in and out (0 to 1). `sweaty` adds glossy skin and sweat-bead decals on the forehead and upper lip; `tears` (and `cry=1`) adds wet, reddened eyes and tear tracks on the cheeks. The decal materials and textures are our own (`signs_assets.py`, `make_textures.py`). Built by `Scripts/build_scene.py` and `Scripts/office.py`; the legs are bent in C++ (`VIPBody.h`, Unreal has no seated animation), `-VIPStand` keeps the patient standing.

The furniture looks best with the free Fab pack **Office Pack - Modern Office Interior Props (FREE)** (desk, visitor chair, curtains, fig plant, rug, desk items). Its licence does not allow it in this public repository, so everyone gets it from their own Fab account:

1. On fab.com (or in the Epic Games Launcher, Fab Library) add the free pack to your library.
2. Download the **GLB** format (it carries the materials and textures; the OBJ download has none). Fab saves it under `~/Downloads/VaultCache/FabLibrary/`; anywhere else, put the file in `unreal/OfficePack/` (ignored by Git) or set `VIP_OFFICE_PACK=<file or folder>`.
3. Run `unreal/build.sh`: `Scripts/office_pack.py` imports it into `Content/OfficePack` (about 190 MB, not in Git) and the room is rebuilt with it.

Without the pack the build still works and uses the scripted furniture. Decoration images (eye chart, poster, clock, window view) are our own, drawn by `Scripts/make_textures.py`. Test views: `-VIPCamera=x,y,z,pitch,yaw[,focal]` puts the camera anywhere.

### Patients

The app has six patients, built from Epic presets listed in `unreal/VIPPatient/Scripts/patients.json`. Ages are estimated from how the faces look:

| Patient | Gender | Looks about |
|---|---|---|
| Sunita | female | 28 |
| Lani | female | 58 |
| Grace | female | 76 |
| Trey | male | 25 |
| Bruce | male | 50 |
| Walter | male | 72 (default) |

The app shows the patient closest to the case: gender first, then age. For now this comes from the command line, for example `-VIPGender=female -VIPAge=25` (from the case JSON later, #24). The camera and face lights follow the patient's head position. See [Visual states & MetaHumans](docs/patient-states.md) for screenshots of all six patients, emotions, visible signs, Marcus Owusu's case presentation, and room views (regenerated with `python unreal/capture_docs.py`).

To add a patient, add a line to `patients.json` with an Epic preset name (see `Engine/Plugins/MetaHuman/MetaHumanCharacter/Content/Optional/Presets` in the Unreal folder) and run the build again. Each patient adds about 10 minutes of build time and about 0.5 GB to the app.

### The case decides the look (#45)

When a case is loaded (from the voice server, or `-VIPCase=cases/case-105.json`), Unreal shows the patient that fits it:

- **Who:** the case's `character_id` (`man-01` Bruce, `man-02` Walter, `man-03` Trey, `woman-01` Lani, `woman-02` Grace, `woman-03` Sunita, set in `patients.json`) if that patient's age is within 15 years of `patient.age`; otherwise the closest age of the same gender. A 58-year-old never gets a 25-year-old face.
- **Starting mood:** `personality.mood`.
- **Personality in body language:** `personality.type`: anxious_talkative blinks and looks around more and moves more, shy_reserved never fully holds eye contact, assertive holds a steady gaze, distrustful glances away with a slightly narrowed look and does not nod.
- **Visible signs** (#34, `presentation.visible_signs`): `pale`, `jaundice` (yellow skin and sclera), `cyanosis` (dusky bluish-grey skin; the skin material has no separate lip colour), `flushed`, `sweaty` (glossier skin), `red_eyes`, `tired`. `VIPSigns.cpp` changes the MetaHuman's own skin and eye material parameters at runtime, so no rebuild is needed. `-VIPSigns=pale,sweaty`; shot step `signs=pale+sweaty`. `-VIPDumpControls` also lists every material parameter.
- **Optional `presentation`** in the case schema, filled in the teacher form's **Condition** step: `{"pain": 0-10, "breathing": "normal|fast_shallow|laboured|slow_deep|<rate>", "discomfort": 0-1, "visible_signs": [...]}`. Pain and discomfort from the case are the floor: turns can raise them, not drop below. The patient's words match: pain goes into the prompt, and a short-of-breath patient speaks in short phrases (`case_adapter.py`).

Preset scenarios, full cases the patient engine can run, with a look: `cases/case-103.json` depression, `case-104` alcohol-related liver disease, `case-105` ectopic pregnancy (the demo case: pain, paleness, sweat and tears), `case-106` pulmonary embolism, `case-107` overactive thyroid, `case-108` panic attack (case-100 to case-199 are kept for presets; the teacher form numbers its cases around them). Their clinical content is written by us and has not been checked by a doctor. The look-only versions for Unreal tests are `unreal/VIPPatient/Cases/demo-*.json`, e.g. `-VIPCase=unreal/VIPPatient/Cases/demo-copd.json`.

Test without the backend: `python3 unreal/VIPPatient/Scripts/fake_voice_server.py --wav reply.wav --case cases/case-105.json --pain 5 --breathing fast_shallow`, then start the game with `-VIPServer=ws://127.0.0.1:8787/ws/unreal` (use the IP: `localhost` failed to connect on macOS). It sends the case, then three turns with thinking, emotion and streamed audio, and interrupts the second one.

### How the patient speaks

`Source/VIPPatient` feeds speech audio straight into MetaHuman's audio-to-face solver, so generated voice (ElevenLabs) moves the lips without a microphone or virtual audio cable. The same samples are played as sound, held back about 0.12 s so lips and voice line up.

- `UVIPSpeechSubsystem::Speak(samples, rate)`: mono 16-bit PCM at any rate (24 kHz is used inside).
- `UVIPSpeechSubsystem::SetEmotion(emotion, intensity)`: one of the shared emotion names; unknown names fall back to `neutral`. Intensity goes from 0 to 2. A new emotion blends in over about a second. It stays at full strength while the patient speaks and for 4 s after, then eases to half strength until the next turn (#39).
- The solver's own moods are subtle and stop at intensity 1, so `VIPExpressions.cpp` adds face controls for each emotion (brows, eyes, cheeks, nose, mouth corners, based on FACS action units) on top. Lips and jaw are left to lip sync.
- In silence the solver settles into a pose with the mouth open and teeth showing, which looks like the patient is about to speak. Between turns its face is faded out to a closed, relaxed mouth (in 0.5 s), and it takes over again within a few frames when speech starts.
- The body plays Epic's MetaHuman standing idle loop through `UVIPBodyAnimInstance` (`AS_MH_Neutral_Stand_Idle_Loop`, from the engine's MetaHuman plugin, not stored here), so the shoulders relax and the body breathes and shifts slightly instead of holding the A-pose. `-VIPBodyAnim=none` turns it off, `-VIPBodyAnim=<path>` uses another animation.
- `VIPLife.cpp` adds involuntary movement so the face is never still (#44): small eye jumps between the student's eyes and face, now and then a short glance aside (often with a blink), blinks every 2 to 6 s and sometimes double, slow slight brow, lid and mouth-corner movement, and head sway. Older patients move less and slower. Later issues steer it (gaze and head offsets, blink rate).
- `UVIPSpeechSubsystem::SetPain(level)` (#35): pain 0 to 10 from the case or the turn. There is no pain mood in MetaHuman, so the face is built from the Prkachin-Solomon pain action units (lowered brows, tightened eyes, wrinkled nose and raised upper lip, partly closed eyes). The face grows with the level, and from pain 3 the patient winces now and then. `-VIPPain=7`; shot steps `pain=6` and `wince`.
- `UVIPSpeechSubsystem::SetBreathing(pattern)` (#36): `normal` (14/min), `fast_shallow` (28/min), `laboured` (24/min, deep, with the shoulders), `slow_deep` (9/min), or a rate such as `22`; or `SetBreathing(rate, depth, shoulders)`. `VIPBody.cpp` plays the idle loop and lifts the shoulders with each breath (quicker in, short pause, slower out); changes ease in over a few seconds. Only the shoulders move: bending the spine opens a gap between collar and neck. `-VIPBreathing=fast_shallow`; shot step `breathing=laboured`; `-VIPBreathHold=0|1` freezes the breath for comparing screenshots.
- `UVIPSpeechSubsystem::SetDiscomfort(0-1)` (#38): on sensitive topics the patient looks down and to the side, blinks more, stops nodding, and the inner brows rise a little; it eases back over a few seconds when discomfort drops. `-VIPDiscomfort=0.8`; shot step `discomfort=1`.
- **Head motion is kept small on purpose.** The head turn comes from the face rig, but the shirt follows the body, whose neck the face does not copy here (the copy-pose step in Epic's Live Link face anim seems inactive). A few degrees of pitch, or turning toward one side, pull the neck through the collar. So head offsets are clamped (yaw -1.2 to 6, pitch and roll about 1 degree), looking away always goes to the safe side (`-VIPSide=-1` to compare), and the body keeps pelvis, spine, neck and head at the rest pose the face is modelled for (only arms and shoulders follow the idle). The eyes do most of the looking.
- `UVIPSpeechSubsystem::SetAttention(state)` (#37): `listening` (eye contact, a small nod now and then), `thinking` (eyes up and to one side, head following a little, for the wait while the answer is generated) or `idle`. While speech plays the patient glances away more, as people do while talking. `StopSpeaking()` cuts the speech off when the student interrupts. In `-VIPShots`, the steps `listening`, `thinking` and `stop` do the same.

Try it with any 16-bit WAV file (for example one made with `say -o test.wav --data-format=LEI16@24000 "Hello doctor"` on macOS):

```bash
"/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor" \
  "$PWD/unreal/VIPPatient/VIPPatient.uproject" -game -windowed -VIPWav=$PWD/test.wav -VIPMood=sad
```

The packaged app takes the same options. On macOS it is sandboxed, so put the file under `~/Library/Containers/io.github.superc0mputer.VIPPatient/Data/`.

`-VIPIntensity=1.5` sets the strength. `-VIPMoods=neutral,sad,neutral,anger -VIPMoodSeconds=5` steps through moods to compare them with neutral.

`-VIPShots=neutral,sad,sad@2,anger` takes a screenshot of each step into `Saved/VIPShots/` and quits (steps: an emotion, optionally `@intensity`; `pain=6`, `discomfort=0.4`, `breathing=laboured`, `sign=sweaty@0.8`, `signs=pale+sweaty`, `cry=1`, `wince`, `lookaway`, `look=40:-5` for the camera, `reset`, `-` for no change), so looks can be compared without anyone watching. `-VIPNoBlink` turns blinks off so expression shots can be compared. `-VIPDumpControls` logs the face control values the layer writes. `-VIPWide=250` pulls the camera back to see the whole patient.

The patient repeats the file every few seconds and logs jaw, blink, head and mood values to `Saved/Logs`. Live turns come from the voice server (see Connect the MetaHuman).

**Rules for this public repository**
- Never commit anything from `Content/MetaHumans/`, `Content/Patient/` or `Saved/` (already ignored).
- Changes made by hand to those generated assets are lost on `--clean`. Put them into the scripts in `unreal/VIPPatient/Scripts/`.

**Current state:** the patient sits in a doctor's office and is driven by the voice server: the teacher's case picks the patient and look, the voice moves the lips, the director sets the face per turn, and listening, thinking and interruptions show. Lip sync with a macOS test voice judged good by ear. The full chain with ElevenLabs voice into the MetaHuman has not been tested yet; the director was tested against the voice server with a stand-in for Unreal.

## Technical notes (from the docs, not yet tested by us)

- [MetaHuman audio source](https://dev.epicgames.com/documentation/metahuman/using-a-metahuman-audio-source-in-unreal-engine): drives the face live from a capture device and has the mood setting. We use its solver with our own audio instead (see above, #23).
- [ElevenLabs models](https://elevenlabs.io/docs/overview/models): `eleven_v4_turbo` and `eleven_v3_conversational` support audio tags for emotion.

## What the challenge asks for

| Must have | Nice to have | Not needed |
|---|---|---|
| Believable medical background story | Structured patient-history extraction | Login or user management |
| Patient speaks and understands English | Feedback for the student | Polished UI |
| Distinct personality, with emotion in the voice | Tool for teachers to create patients | Coverage of every speciality |
| Flowing conversation, facts only when asked | Avatar or facial expressions | Business plan or pitch slides |
| Working demo (recorded or live) | | |

**Judging:** naturalness (fast, in character), medical consistency (nothing invented or contradicted), personality (two patients with the same disease feel different) and a demo that works.

**Keep in mind**

- The avatar is a nice-to-have, so voice conversation has to work without Unreal.
- Measure latency per turn from the first prototype.
- Students interrupt, pause and change topic mid-sentence.
- Patients use lay language ("my chest feels tight", not "angina").
- We need a way to show the patient behaves correctly beyond one lucky run.
- For the demo: headset mic, backup video and a text fallback.
- API keys are capped. This repository is public, so never commit keys.

## Team

| Who | Area |
|---|---|
| Maia ([maiafilip](https://github.com/maiafilip)) | Teacher UI and patient JSON |
| Senan ([Senan04](https://github.com/Senan04)) | LLM patient engine, prompt engineering, latency |
| Nayer ([Nayer-kotry](https://github.com/Nayer-kotry)) | LLM patient engine and ElevenLabs voice |
| Jennifer ([superc0mputer](https://github.com/superc0mputer)) | Unreal Engine visualisation |

## Open questions

- Voice: ElevenLabs or something built into Unreal Engine? The issues currently assume ElevenLabs (#16, #23).
- Does real-time MetaHuman animation work well on our hardware? (#21, #22)
- How does generated audio get into Unreal? (#23)
- Backend language, and HTTP or WebSocket? (#5)
- Which patient parameters do we really need? (#6)
- Should the debrief also offer a timeline and replay of the interview? (#62)
- Practice feedback is found by the student's name only; real use would need logins.
