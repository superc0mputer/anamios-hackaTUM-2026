# Demo script: case-107, Carmen Ortiz (overactive thyroid, Graves' disease)

Shows emotional swings that belong to the illness: fast talking and fidgeting, a flushed, sweaty face and red, irritated eyes, snapping when someone says "stress", then tears ("this isn't me"), and visible hope when the student suggests a treatable gland problem.

## Before the demo

1. Voice server and Unreal running with the new build (README, "Connect the MetaHuman").
2. Website: Student, enter a name, start **Carmen Ortiz**.
3. Check the debug panel once (`D`): report "live", patient Lani, signs `flushed`, `sweaty` and `red_eyes`, discomfort 0.5, mood fear. Close with `D`.
4. For recordings: captions (`C`), hide the controls (`H`).

## The conversation (about 10 questions)

| # | Student asks | What should happen |
|---|---|---|
| 1 | "Hello, I'm the doctor today. What can I do for you?" | Talks fast: on edge for three months, heart racing even sitting still, cannot sleep. |
| 2 | "Has your weight changed?" | Lost about seven kilos although she eats more. |
| 3 | "How do you cope with heat and cold?" | Always too hot and sweaty, windows open in winter. |
| 4 | "Do you notice any shaking?" | Hands tremble, drops cups, hard to hold the scissors at work. |
| 5 | "Could stress be behind this?" | Snaps: "Everyone keeps saying stress!" Anger, then she apologises. |
| 6 | "That's fine. How have you been feeling in yourself?" | Tearful: shouting at her family, crying in the car, "this isn't me", afraid she is going mad. |
| 7 | "Any problems with your eyes?" | Gritty, red, watering; her husband says she looks startled. |
| 8 | "Have you noticed anything in your neck?" | The front of her neck feels fuller, her necklace tighter; she had not mentioned it. |
| 9 | "Does anyone in your family have thyroid problems?" | Her sister takes thyroid tablets; her mother had a swollen neck. |
| 10 | "This sounds like an overactive thyroid gland. It explains a lot of this, and it can be treated." | Visible relief and hope, a small smile. |

Likely diagnosis to submit: overactive thyroid (hyperthyroidism), most likely Graves' disease. A good interview also picks up the eye symptoms, the swelling in her neck (goitre), the family history, her vitiligo and the work accident she is afraid of (she nicked a client's ear).

## If a moment does not come by itself

Open the debug panel (`D`), tick **Hold**:

- `anger` at strength 1.2 for question 5.
- **Breaks down in tears** for question 6, then **Calms down**.
- `happy` at strength 0.4 for the relief (question 10).
- The `flushed` and `sweaty` sliders stay high throughout; the case sets them.

**Reset to the case** releases Hold and goes back to Carmen's starting look.

## Not tested yet

The full conversation with the ElevenLabs agent and this case has not been run end to end. The patient cannot show bulging eyes, a typical sign of Graves' disease; only red, irritated eyes show.
