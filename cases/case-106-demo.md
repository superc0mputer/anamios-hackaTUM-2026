# Demo script: case-106, Jonas Weber (pulmonary embolism)

Shows an impatient, assertive personality whose irritation turns into fear: breathless, pale and sweaty, a sharp pain on breathing in, frightened when the coughed-up blood comes up and briefly tearful about his daughter. The diagnosis needs the student to connect the knee operation, the flight and the swollen calf.

## Before the demo

1. Voice server and Unreal running with the new build (README, "Connect the MetaHuman").
2. Website: Student, enter a name, start **Jonas Weber**.
3. Check the debug panel once (`D`): report "live", patient Bruce, signs `pale` and `sweaty`, pain 5, fast breathing, mood anger. Close with `D`.
4. For recordings: captions (`C`), hide the controls (`H`).

## The conversation (about 10 questions)

| # | Student asks | What should happen |
|---|---|---|
| 1 | "Hello, I'm the doctor on duty. What's brought you in?" | Impatient: suddenly out of breath since last evening, the stairs nearly finished him; he wants something quick, he has calls. |
| 2 | "Any pain?" | Sharp, stabbing, right side of the chest, worse on breathing in; winces on a deep breath. |
| 3 | "Have you coughed anything up?" | Goes quiet: streaks of bright red blood twice this morning. Irritation turns to fear. |
| 4 | "Any recent travel or operations?" | "What has that got to do with my chest?" Then: back from Singapore four days ago, knee surgery six weeks ago. |
| 5 | "I ask because both can cause blood clots. Any swelling or pain in your legs?" | Right calf swollen and sore for a week; he thought it was the knee. |
| 6 | "After the operation, were you given any injections or tablets?" | Embarrassed: blood-thinning injections, stopped after three days because he hates needles. |
| 7 | "On the flight, did you move around much?" | Sleeping tablet and wine, barely moved for eleven hours. |
| 8 | "Anyone in your family with blood clots?" | His mother had a clot in the leg in her forties. |
| 9 | "You seem worried. What's going through your mind?" | Admits he googled it and is terrified; mentions Mia, eight; briefly tearful. |
| 10 | "I think this may be a clot in the lungs. It needs treatment today, and it is treatable." | Shaken but cooperative and grateful. |

Likely diagnosis to submit: pulmonary embolism from a deep vein thrombosis in the right calf. A good interview also covers the stopped injections, the immobile flight and the family history (possible clotting tendency).

## If a moment does not come by itself

Open the debug panel (`D`), tick **Hold**:

- **Pain attack** for the deep breath (question 2).
- `fear` at strength 1.3 for the blood (question 3).
- **Breaks down in tears** briefly for Mia (question 9), then **Calms down**.

**Reset to the case** releases Hold and goes back to Jonas's starting look.

## Not tested yet

The full conversation with the ElevenLabs agent and this case has not been run end to end.
