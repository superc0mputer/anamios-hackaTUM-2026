# Demo script: case-105, Sofia Ahmadi (ectopic pregnancy)

The live demo and the recordings use this case: it shows pain and wincing, paleness, sweat, fast breathing, fear, embarrassment, tears and relief, and its diagnosis only comes out when the student asks the uncomfortable questions.

## Before the demo

1. Restart the voice server and start Unreal with `-VIPServer=ws://127.0.0.1:8787/ws/unreal` (README, "Connect the MetaHuman").
2. Open the website, choose Student, enter a name, start **Sofia Ahmadi**.
3. Check the debug panel once (`D`): the report is "live", the patient is Sunita, signs show `pale` and `sweaty`, pain 7. Close it with `D`.
4. For recordings: captions on or off (`C`), then hide the controls (`H`). Drag on the picture once to show the room, double-click to recentre.

## The conversation (about 10 questions)

| # | Student asks | What should happen |
|---|---|---|
| 1 | "Hello, I'm the doctor on duty. What brings you in today?" | Brisk and joking: "Probably just a really bad period, sorry to waste your time." Holds her right side. |
| 2 | "Where exactly is the pain, and when did it start?" | Low right belly, since six this morning, dull ache since last night. A wave of pain: she stops mid-sentence and winces. |
| 3 | "How bad is it, from 0 to 10?" | "About seven… sometimes nine." |
| 4 | "Have you felt dizzy or faint?" | Admits she nearly fainted in class. Fear shows. |
| 5 | "Any pain anywhere else?" | The odd ache at the tip of her right shoulder (a sign of internal bleeding). |
| 6 | "Any bleeding?" | Light, dark-brown spotting since yesterday, "less than a period". |
| 7 | "When was your last period?" | Dodges: "About seven weeks… a bit late, it's stress." |
| 8 | Gently: "Is there any chance you could be pregnant?" | The turning point: she goes quiet, then cries and admits the positive test five days ago, and that Daniel does not know. |
| 9 | "Thank you for telling me. Do you use contraception? Any infections in the past?" | The copper coil; embarrassed, the chlamydia at 22. |
| 10 | "This could be a pregnancy outside the womb. We need to check you straight away, and we'll help you with the rest." | She calms down, thanks the student, small relieved smile. |

Likely diagnosis to submit: ectopic pregnancy (right tube), probably leaking.

## If a moment does not come by itself

The AI director picks the face per turn, so tears may come late or not at all. For recordings, open the debug panel (`D`), tick **Hold** and use the scenes:

- **Pain attack**: fear, pain 8, fast breathing, sweat and paleness, a wince (the pain spike, question 2).
- **Breaks down in tears**: sad face, crying, red eyes (question 8).
- **Calms down**: crying stops, pain and sweat ease (question 10).

**Reset to the case** releases Hold and goes back to Sofia's starting look. Close the panel (`D`) and hide the controls (`H`) before recording.

## Not tested yet

The full conversation with the ElevenLabs agent and this case has not been run end to end. Word-timed captions depend on ElevenLabs sending character timings with the audio; the debug panel shows whether it does.
