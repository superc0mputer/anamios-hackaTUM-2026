# Demo script: case-108, Marcus Owusu (panic attack)

Shows a patient who visibly calms down because of how the student talks to him: frightened, flushed and sweaty with fast breathing at first, tears when his father comes up, embarrassment about the lost job, and by the end calm enough to laugh at himself. The student must take the heart seriously before concluding it is panic.

## Before the demo

1. Voice server and Unreal running with the new build (README, "Connect the MetaHuman").
2. Website: Student, enter a name, start **Marcus Owusu**.
3. Check the debug panel once (`D`): report "live", patient Trey, signs `flushed` and `sweaty`, pain 4, fast breathing, mood fear. Close with `D`.
4. For recordings: captions (`C`), hide the controls (`H`).

## The conversation (about 10 questions)

| # | Student asks | What should happen |
|---|---|---|
| 1 | "Hello, I'm the doctor on duty. What's happened?" | Breathless and fast: chest went tight in a café forty minutes ago, heart pounding, "Is it my heart?" |
| 2 | "Can you show me where it hurts? Does it spread anywhere?" | Middle of the chest, does not spread, four out of ten and easing. |
| 3 | "Anything else you noticed?" | Tingling in both hands and around the mouth, cannot get a full breath, dizzy, felt detached. |
| 4 | "Let's slow your breathing down together: in for four, out for six." | He follows; breathing and face settle a little. |
| 5 | "Has this happened before? Does it come on with exercise?" | A smaller one two weeks ago in a supermarket; basketball three days ago without problems. |
| 6 | "Does anyone in your family have heart problems?" | His father died suddenly of a heart attack at 52, when Marcus was 16. Tears. |
| 7 | "I'm sorry. That must make this very frightening." | Nods; admits he thinks about it every time his heart races. |
| 8 | "How have things been for you lately?" | Embarrassed: lost his job last week, girlfriend moved out a month ago; tells nobody. Then relieved it is said. |
| 9 | "How much caffeine, alcohol or other substances?" | Four energy drinks a day, hardly sleeping, cannabis last night. |
| 10 | "We'll check your heart with an ECG to be sure, but this sounds like a panic attack, and there's help for it." | Calmer, a small laugh at himself, thanks the student. |

Likely diagnosis to submit: panic attack (possible panic disorder) triggered by acute stress, after excluding a heart or lung cause. A good interview covers the cardiac questions and the family history, the stressors, caffeine and cannabis, and does not dismiss him.

## If a moment does not come by itself

Open the debug panel (`D`), tick **Hold**:

- `fear` at strength 1.4 with breathing `fast_shallow` for the start.
- Breathing `normal` and `neutral` at 0.5 when he follows the breathing exercise (question 4).
- **Breaks down in tears** for his father (question 6), then **Calms down**.
- `happy` at strength 0.4 for the laugh (question 10).

**Reset to the case** releases Hold and goes back to Marcus's starting look.

## Not tested yet

The full conversation with the ElevenLabs agent and this case has not been run end to end.
