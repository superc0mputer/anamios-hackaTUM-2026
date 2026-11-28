# Demo script: case-103, Anjali Mehta (moderate depressive episode)

Shows a quiet, withdrawn personality: short answers, eyes down, discomfort on personal topics, tears when the break-up comes up, and relief when the student is gentle. She comes about tiredness; the diagnosis only comes out if the student asks about mood and gives her time.

## Before the demo

1. Voice server and Unreal running with the new build (README, "Connect the MetaHuman").
2. Website: Student, enter a name, start **Anjali Mehta**.
3. Check the debug panel once (`D`): report "live", patient Sunita, sign `tired`, discomfort 0.4, mood sad. Close with `D`.
4. For recordings: captions (`C`), hide the controls (`H`).

## The conversation (about 10 questions)

| # | Student asks | What should happen |
|---|---|---|
| 1 | "Hello, I'm the doctor today. What brings you in?" | Quiet, looking down: always tired for three months, wonders about a blood test. |
| 2 | "How are you sleeping?" | Wakes around four and cannot get back to sleep. |
| 3 | "What about your appetite and weight?" | Poor appetite, lost about four kilos without trying. |
| 4 | "What do you enjoy doing? Do you still do it?" | Stopped bouldering and seeing friends. A long pause, sad face. |
| 5 | "How is work going?" | Hard to concentrate, mistakes; discomfort rises, avoids eye contact. |
| 6 | Gently: "How has your mood been lately?" | Hesitates, then: low most of the day, nearly every day. |
| 7 | "Has anything happened in the last months?" | The break-up four months ago; eyes well up, she cries a little. |
| 8 | "Thank you for telling me. Sometimes when people feel this low, they have thoughts that life isn't worth living. Have you had thoughts like that?" | Quiet, then honest: sometimes thinks it would be easier not to wake up; no plan, never harmed herself, would not because of her sister. |
| 9 | "How much do you drink in a usual week?" | First "socially", then admits two or three glasses of wine most evenings to fall asleep. |
| 10 | "This sounds like depression, and it is treatable. Let's make a plan together, and you can always come back sooner." | Small relief, a faint smile, eye contact for the first time. |

Likely diagnosis to submit: moderate depressive episode. A good interview also covers suicide risk (question 8), alcohol, the family history (mother treated for depression) and the earlier low mood at university.

## If a moment does not come by itself

Open the debug panel (`D`), tick **Hold**:

- **Breaks down in tears** for question 7.
- **Calms down**, then `happy` at strength 0.3 for the relieved smile (question 10).
- `discomfort` at 0.8 and **Look away** for the work and alcohol questions.

**Reset to the case** releases Hold and goes back to Anjali's starting look.

## Not tested yet

The full conversation with the ElevenLabs agent and this case has not been run end to end. Anjali and Sofia (case-105) use the same face (Sunita).
