# ⚙️ How it works

[← Back to the overview](../README.md)

Four parts work together. You don't need to know any of this to use Anamios. It is here for the curious.

## The whole system in one picture

```mermaid
flowchart LR
    T["👩‍🏫 Teacher<br/>writes the case"] --> E
    S["🎓 Student<br/>speaks"] -->|voice| V["🎙️ ElevenLabs<br/>hears and speaks"]
    V -->|"what the student said"| E["🧠 Patient engine<br/>decides what to say<br/>and how it feels"]
    E -->|"answer + emotion"| V
    V -->|"patient's voice"| U["🙂 3D patient<br/>Unreal Engine"]
    E -->|"emotion, pain, signs"| U
    U -->|"picture and sound"| S
    S -->|"notes and diagnosis"| F["📊 AI feedback<br/>score, checklist, tips"]
    F --> R["📝 Teacher<br/>grades"]
```

| Part | Its job | Built with |
|---|---|---|
| 🌐 **Website** | Role picker, case builder, interview screen, notes, feedback, grading | Python and plain web pages |
| 📊 **Feedback** | Reads the finished interview and the case, and writes the checklist, ratings, notes and next steps in four parts at once | Python, OpenAI models |
| 🎙️ **Voice** | Turns the student's speech into text, and the patient's answer into an emotional voice. Handles interruptions and pauses. | ElevenLabs Agents |
| 🧠 **Patient engine** | Holds the case, decides which facts may be said, tracks trust, writes the answer and picks the emotion | Python, OpenAI models |
| 🙂 **3D patient** | Moves the lips with the voice, shows emotion, pain, breathing and visible signs, sits in the doctor's office | Unreal Engine 5.8, MetaHuman |

## One turn, step by step

1. The student asks: *"Is there any chance you could be pregnant?"*
2. ElevenLabs turns the speech into text and sends it to the patient engine.
3. The 3D patient looks up and to the side: **thinking**.
4. The engine checks what this patient may say right now. The secret is still locked unless trust is high enough.
5. The engine writes a short answer and marks it with a feeling, for example *sad, strong*.
6. The face changes as the first words arrive. The voice speaks them, with a sigh where it fits.
7. At the same time the director judges the question (open, kind, rushed?) and updates trust for the next turn.

## Two ways to run it

- **Desktop app for Windows**: one window, double-click to start. The user brings their own OpenAI and ElevenLabs keys, which stay on their computer.
- **Development setup** on macOS or Windows, described in the [developer guide](developer-guide.md).

## How we know it works

A patient that behaves well once might just have been lucky. So we let AI "students" interview the patient again and again: an empathic one, a rushed one, one full of jargon, a rude one, and one that tries to trick the patient out of its role. An AI judge then read every transcript.

| | Before (all facts in one prompt) | Anamios engine |
|---|---|---|
| Secrets given away too early | **7** | **0** |
| Invented facts | 2 | 0 |
| Contradictions | 0 | 0 |
| Broke character or named the diagnosis | 0 | 0 |
| Words per answer (typical) | 26 | 16 (trained actors: about 13) |
| Time until the answer starts | about 0.65 s | about 0.65 s |

The kind, patient students got the secret after a hint, around question 9. The rude, rushed and tricky students never got it in our runs. That is exactly how a real patient would behave.

Small test, honest numbers: one case and a handful of conversations per student type. Full results: [`engine/eval/RESULTS.md`](../engine/eval/RESULTS.md).

## Privacy and safety

- No login and no account. Interviews are saved only on the computer running the app.
- Students never see the diagnosis before they submit. The patient never says it.
- The 3D patient only receives what it needs to look right (face, age, mood, signs), never the diagnosis or the secrets.

---

[← Back to the overview](../README.md) · [Developer guide](developer-guide.md)
