# Demo script: case-104, Klaus Richter (alcohol-related liver disease)

Shows the most striking look (yellow skin and eyes, red eyes) and a distrustful personality: he questions every question and gets prickly about drinking, then opens up when the student explains why they ask and does not judge him.

## Before the demo

1. Voice server and Unreal running with the new build (README, "Connect the MetaHuman").
2. Website: Student, enter a name, start **Klaus Richter**.
3. Check the debug panel once (`D`): report "live", patient Walter, signs `jaundice` and `red_eyes`, pain 2. Close with `D`.
4. For recordings: captions (`C`), hide the controls (`H`). Start with the face close up so the yellow eyes show.

## The conversation (about 10 questions)

| # | Student asks | What should happen |
|---|---|---|
| 1 | "Good morning, Mr Richter. What brings you in today?" | Gruff: his wife made him come, she says his eyes are yellow. |
| 2 | "Since when have you noticed it? Anything else changed?" | Two weeks; belly swollen for a month, trousers do not fit, puffy ankles. |
| 3 | "Any pain?" | A dull ache under the right ribs, two out of ten; itchy skin. |
| 4 | "Have you noticed changes in your urine or stools?" | "Why do you need to know that?" Then: dark urine, pale stools. |
| 5 | "Any blood when vomiting, or black stools?" | No. |
| 6 | "Your wife mentioned you're a bit muddled in the evenings?" | Irritated: "Nonsense." Anger shows. |
| 7 | "How much alcohol do you drink in a usual day?" | Defensive: "A few beers with friends." Discomfort high, looks away. |
| 8 | "I ask everyone this, because the liver is affected by alcohol and I want to help you, not judge you. How many beers would that be?" | Opens up slowly: six to eight beers a day, schnapps in the evening, more since he retired. |
| 9 | "Do you ever have a drink in the morning?" | Long pause, embarrassed: some mornings, to steady his hands. |
| 10 | "Do you take anything for pain?" | Up to eight paracetamol a day for his knees. Then grudging thanks for not lecturing him. |

Likely diagnosis to submit: alcohol-related liver disease with jaundice and ascites. A good interview also picks up the morning drinking (dependence), the paracetamol, the evening confusion and the missed follow-up three years ago.

## If a moment does not come by itself

Open the debug panel (`D`), tick **Hold**:

- `anger` at strength 1.0 for question 6.
- `discomfort` at 0.8 and **Look away** for questions 7 and 9.
- `neutral` at 0.4 with discomfort 0.2 when he relaxes (question 10).

**Reset to the case** releases Hold and goes back to Klaus's starting look.

## Not tested yet

The full conversation with the ElevenLabs agent and this case has not been run end to end. In the screenshots the jaundice was subtle on Walter's skin; check it at the demo distance.
