# Virtual Interview Patient — Visual States & MetaHumans

[← Back to the overview](../README.md) · [A face that reacts](face.md)

Reference gallery of every patient model, facial expression, visible clinical sign, reaction, and consultation-room camera angle supported by `unreal/VIPPatient`.
Regenerate all screenshots, Teacher UI neutral portraits, and this page with `python unreal/capture_docs.py`.

## Marcus Owusu (`case-108`, panic attack) — Default Demo Patient

Marcus Owusu (`man-03`, MetaHuman preset **Trey**, age 29, male) is the default documentation patient, shown below in his neutral baseline and as students first meet him (`fear`, `pain=4`, `breathing=fast_shallow`, `signs=flushed+sweaty`).

| State | Preview | Parameters |
| --- | --- | --- |
| Neutral baseline | <img src="screenshots/emotions/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="220"> | `neutral` |
| Opening case look (`case-108`) | <img src="screenshots/marcus/trey_case_look.jpg" alt="Marcus Owusu (Trey) case-108 opening look" width="220"> | `fear@1`, `pain=4`, `breathing=fast_shallow`, `signs=flushed+sweaty` |

## All Patients — Emotions (Strength 1.0)

Each turn's `emotion` drives both Epic's audio-to-face solver mood and the FACS expression layer across all six MetaHuman presets.

| Patient | `neutral` | `happy` | `sad` | `fear` | `disgust` | `anger` |
| --- | --- | --- | --- | --- | --- | --- |
| **Marcus Owusu (Trey)**<br>male, age 29<br>`man-03` | <img src="screenshots/emotions/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="140"> | <img src="screenshots/emotions/trey_happy.jpg" alt="Marcus Owusu (Trey) happy" width="140"> | <img src="screenshots/emotions/trey_sad.jpg" alt="Marcus Owusu (Trey) sad" width="140"> | <img src="screenshots/emotions/trey_fear.jpg" alt="Marcus Owusu (Trey) fear" width="140"> | <img src="screenshots/emotions/trey_disgust.jpg" alt="Marcus Owusu (Trey) disgust" width="140"> | <img src="screenshots/emotions/trey_anger.jpg" alt="Marcus Owusu (Trey) anger" width="140"> |
| **Bruce**<br>male, age 50<br>`man-01` | <img src="screenshots/emotions/bruce_neutral.jpg" alt="Bruce neutral" width="140"> | <img src="screenshots/emotions/bruce_happy.jpg" alt="Bruce happy" width="140"> | <img src="screenshots/emotions/bruce_sad.jpg" alt="Bruce sad" width="140"> | <img src="screenshots/emotions/bruce_fear.jpg" alt="Bruce fear" width="140"> | <img src="screenshots/emotions/bruce_disgust.jpg" alt="Bruce disgust" width="140"> | <img src="screenshots/emotions/bruce_anger.jpg" alt="Bruce anger" width="140"> |
| **Walter**<br>male, age 72<br>`man-02` | <img src="screenshots/emotions/walter_neutral.jpg" alt="Walter neutral" width="140"> | <img src="screenshots/emotions/walter_happy.jpg" alt="Walter happy" width="140"> | <img src="screenshots/emotions/walter_sad.jpg" alt="Walter sad" width="140"> | <img src="screenshots/emotions/walter_fear.jpg" alt="Walter fear" width="140"> | <img src="screenshots/emotions/walter_disgust.jpg" alt="Walter disgust" width="140"> | <img src="screenshots/emotions/walter_anger.jpg" alt="Walter anger" width="140"> |
| **Sunita**<br>female, age 28<br>`woman-03` | <img src="screenshots/emotions/sunita_neutral.jpg" alt="Sunita neutral" width="140"> | <img src="screenshots/emotions/sunita_happy.jpg" alt="Sunita happy" width="140"> | <img src="screenshots/emotions/sunita_sad.jpg" alt="Sunita sad" width="140"> | <img src="screenshots/emotions/sunita_fear.jpg" alt="Sunita fear" width="140"> | <img src="screenshots/emotions/sunita_disgust.jpg" alt="Sunita disgust" width="140"> | <img src="screenshots/emotions/sunita_anger.jpg" alt="Sunita anger" width="140"> |
| **Lani**<br>female, age 58<br>`woman-01` | <img src="screenshots/emotions/lani_neutral.jpg" alt="Lani neutral" width="140"> | <img src="screenshots/emotions/lani_happy.jpg" alt="Lani happy" width="140"> | <img src="screenshots/emotions/lani_sad.jpg" alt="Lani sad" width="140"> | <img src="screenshots/emotions/lani_fear.jpg" alt="Lani fear" width="140"> | <img src="screenshots/emotions/lani_disgust.jpg" alt="Lani disgust" width="140"> | <img src="screenshots/emotions/lani_anger.jpg" alt="Lani anger" width="140"> |
| **Grace**<br>female, age 76<br>`woman-02` | <img src="screenshots/emotions/grace_neutral.jpg" alt="Grace neutral" width="140"> | <img src="screenshots/emotions/grace_happy.jpg" alt="Grace happy" width="140"> | <img src="screenshots/emotions/grace_sad.jpg" alt="Grace sad" width="140"> | <img src="screenshots/emotions/grace_fear.jpg" alt="Grace fear" width="140"> | <img src="screenshots/emotions/grace_disgust.jpg" alt="Grace disgust" width="140"> | <img src="screenshots/emotions/grace_anger.jpg" alt="Grace anger" width="140"> |

| Patient | `surprise` | `boredom` | `confidence` | `confusion` | `excitement` | `playfulness` |
| --- | --- | --- | --- | --- | --- | --- |
| **Marcus Owusu (Trey)**<br>male, age 29<br>`man-03` | <img src="screenshots/emotions/trey_surprise.jpg" alt="Marcus Owusu (Trey) surprise" width="140"> | <img src="screenshots/emotions/trey_boredom.jpg" alt="Marcus Owusu (Trey) boredom" width="140"> | <img src="screenshots/emotions/trey_confidence.jpg" alt="Marcus Owusu (Trey) confidence" width="140"> | <img src="screenshots/emotions/trey_confusion.jpg" alt="Marcus Owusu (Trey) confusion" width="140"> | <img src="screenshots/emotions/trey_excitement.jpg" alt="Marcus Owusu (Trey) excitement" width="140"> | <img src="screenshots/emotions/trey_playfulness.jpg" alt="Marcus Owusu (Trey) playfulness" width="140"> |
| **Bruce**<br>male, age 50<br>`man-01` | <img src="screenshots/emotions/bruce_surprise.jpg" alt="Bruce surprise" width="140"> | <img src="screenshots/emotions/bruce_boredom.jpg" alt="Bruce boredom" width="140"> | <img src="screenshots/emotions/bruce_confidence.jpg" alt="Bruce confidence" width="140"> | <img src="screenshots/emotions/bruce_confusion.jpg" alt="Bruce confusion" width="140"> | <img src="screenshots/emotions/bruce_excitement.jpg" alt="Bruce excitement" width="140"> | <img src="screenshots/emotions/bruce_playfulness.jpg" alt="Bruce playfulness" width="140"> |
| **Walter**<br>male, age 72<br>`man-02` | <img src="screenshots/emotions/walter_surprise.jpg" alt="Walter surprise" width="140"> | <img src="screenshots/emotions/walter_boredom.jpg" alt="Walter boredom" width="140"> | <img src="screenshots/emotions/walter_confidence.jpg" alt="Walter confidence" width="140"> | <img src="screenshots/emotions/walter_confusion.jpg" alt="Walter confusion" width="140"> | <img src="screenshots/emotions/walter_excitement.jpg" alt="Walter excitement" width="140"> | <img src="screenshots/emotions/walter_playfulness.jpg" alt="Walter playfulness" width="140"> |
| **Sunita**<br>female, age 28<br>`woman-03` | <img src="screenshots/emotions/sunita_surprise.jpg" alt="Sunita surprise" width="140"> | <img src="screenshots/emotions/sunita_boredom.jpg" alt="Sunita boredom" width="140"> | <img src="screenshots/emotions/sunita_confidence.jpg" alt="Sunita confidence" width="140"> | <img src="screenshots/emotions/sunita_confusion.jpg" alt="Sunita confusion" width="140"> | <img src="screenshots/emotions/sunita_excitement.jpg" alt="Sunita excitement" width="140"> | <img src="screenshots/emotions/sunita_playfulness.jpg" alt="Sunita playfulness" width="140"> |
| **Lani**<br>female, age 58<br>`woman-01` | <img src="screenshots/emotions/lani_surprise.jpg" alt="Lani surprise" width="140"> | <img src="screenshots/emotions/lani_boredom.jpg" alt="Lani boredom" width="140"> | <img src="screenshots/emotions/lani_confidence.jpg" alt="Lani confidence" width="140"> | <img src="screenshots/emotions/lani_confusion.jpg" alt="Lani confusion" width="140"> | <img src="screenshots/emotions/lani_excitement.jpg" alt="Lani excitement" width="140"> | <img src="screenshots/emotions/lani_playfulness.jpg" alt="Lani playfulness" width="140"> |
| **Grace**<br>female, age 76<br>`woman-02` | <img src="screenshots/emotions/grace_surprise.jpg" alt="Grace surprise" width="140"> | <img src="screenshots/emotions/grace_boredom.jpg" alt="Grace boredom" width="140"> | <img src="screenshots/emotions/grace_confidence.jpg" alt="Grace confidence" width="140"> | <img src="screenshots/emotions/grace_confusion.jpg" alt="Grace confusion" width="140"> | <img src="screenshots/emotions/grace_excitement.jpg" alt="Grace excitement" width="140"> | <img src="screenshots/emotions/grace_playfulness.jpg" alt="Grace playfulness" width="140"> |

## All Patients — Visible Signs (Full Strength)

Visible signs adjust skin tone, roughness, sclera tint and irritation veins, lacrimal wetness, and forehead/cheek decals to convey clinical findings at runtime.

| Patient | `neutral` | `pale` | `flushed` | `jaundice` | `cyanosis` |
| --- | --- | --- | --- | --- | --- |
| **Marcus Owusu (Trey)**<br>`man-03` | <img src="screenshots/signs/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="150"> | <img src="screenshots/signs/trey_pale.jpg" alt="Marcus Owusu (Trey) pale" width="150"> | <img src="screenshots/signs/trey_flushed.jpg" alt="Marcus Owusu (Trey) flushed" width="150"> | <img src="screenshots/signs/trey_jaundice.jpg" alt="Marcus Owusu (Trey) jaundice" width="150"> | <img src="screenshots/signs/trey_cyanosis.jpg" alt="Marcus Owusu (Trey) cyanosis" width="150"> |
| **Bruce**<br>`man-01` | <img src="screenshots/signs/bruce_neutral.jpg" alt="Bruce neutral" width="150"> | <img src="screenshots/signs/bruce_pale.jpg" alt="Bruce pale" width="150"> | <img src="screenshots/signs/bruce_flushed.jpg" alt="Bruce flushed" width="150"> | <img src="screenshots/signs/bruce_jaundice.jpg" alt="Bruce jaundice" width="150"> | <img src="screenshots/signs/bruce_cyanosis.jpg" alt="Bruce cyanosis" width="150"> |
| **Walter**<br>`man-02` | <img src="screenshots/signs/walter_neutral.jpg" alt="Walter neutral" width="150"> | <img src="screenshots/signs/walter_pale.jpg" alt="Walter pale" width="150"> | <img src="screenshots/signs/walter_flushed.jpg" alt="Walter flushed" width="150"> | <img src="screenshots/signs/walter_jaundice.jpg" alt="Walter jaundice" width="150"> | <img src="screenshots/signs/walter_cyanosis.jpg" alt="Walter cyanosis" width="150"> |
| **Sunita**<br>`woman-03` | <img src="screenshots/signs/sunita_neutral.jpg" alt="Sunita neutral" width="150"> | <img src="screenshots/signs/sunita_pale.jpg" alt="Sunita pale" width="150"> | <img src="screenshots/signs/sunita_flushed.jpg" alt="Sunita flushed" width="150"> | <img src="screenshots/signs/sunita_jaundice.jpg" alt="Sunita jaundice" width="150"> | <img src="screenshots/signs/sunita_cyanosis.jpg" alt="Sunita cyanosis" width="150"> |
| **Lani**<br>`woman-01` | <img src="screenshots/signs/lani_neutral.jpg" alt="Lani neutral" width="150"> | <img src="screenshots/signs/lani_pale.jpg" alt="Lani pale" width="150"> | <img src="screenshots/signs/lani_flushed.jpg" alt="Lani flushed" width="150"> | <img src="screenshots/signs/lani_jaundice.jpg" alt="Lani jaundice" width="150"> | <img src="screenshots/signs/lani_cyanosis.jpg" alt="Lani cyanosis" width="150"> |
| **Grace**<br>`woman-02` | <img src="screenshots/signs/grace_neutral.jpg" alt="Grace neutral" width="150"> | <img src="screenshots/signs/grace_pale.jpg" alt="Grace pale" width="150"> | <img src="screenshots/signs/grace_flushed.jpg" alt="Grace flushed" width="150"> | <img src="screenshots/signs/grace_jaundice.jpg" alt="Grace jaundice" width="150"> | <img src="screenshots/signs/grace_cyanosis.jpg" alt="Grace cyanosis" width="150"> |

| Patient | `tired` | `red_eyes` | `tears` | `sweaty` |
| --- | --- | --- | --- | --- |
| **Marcus Owusu (Trey)**<br>`man-03` | <img src="screenshots/signs/trey_tired.jpg" alt="Marcus Owusu (Trey) tired" width="150"> | <img src="screenshots/signs/trey_red_eyes.jpg" alt="Marcus Owusu (Trey) red_eyes" width="150"> | <img src="screenshots/signs/trey_tears.jpg" alt="Marcus Owusu (Trey) tears" width="150"> | <img src="screenshots/signs/trey_sweaty.jpg" alt="Marcus Owusu (Trey) sweaty" width="150"> |
| **Bruce**<br>`man-01` | <img src="screenshots/signs/bruce_tired.jpg" alt="Bruce tired" width="150"> | <img src="screenshots/signs/bruce_red_eyes.jpg" alt="Bruce red_eyes" width="150"> | <img src="screenshots/signs/bruce_tears.jpg" alt="Bruce tears" width="150"> | <img src="screenshots/signs/bruce_sweaty.jpg" alt="Bruce sweaty" width="150"> |
| **Walter**<br>`man-02` | <img src="screenshots/signs/walter_tired.jpg" alt="Walter tired" width="150"> | <img src="screenshots/signs/walter_red_eyes.jpg" alt="Walter red_eyes" width="150"> | <img src="screenshots/signs/walter_tears.jpg" alt="Walter tears" width="150"> | <img src="screenshots/signs/walter_sweaty.jpg" alt="Walter sweaty" width="150"> |
| **Sunita**<br>`woman-03` | <img src="screenshots/signs/sunita_tired.jpg" alt="Sunita tired" width="150"> | <img src="screenshots/signs/sunita_red_eyes.jpg" alt="Sunita red_eyes" width="150"> | <img src="screenshots/signs/sunita_tears.jpg" alt="Sunita tears" width="150"> | <img src="screenshots/signs/sunita_sweaty.jpg" alt="Sunita sweaty" width="150"> |
| **Lani**<br>`woman-01` | <img src="screenshots/signs/lani_tired.jpg" alt="Lani tired" width="150"> | <img src="screenshots/signs/lani_red_eyes.jpg" alt="Lani red_eyes" width="150"> | <img src="screenshots/signs/lani_tears.jpg" alt="Lani tears" width="150"> | <img src="screenshots/signs/lani_sweaty.jpg" alt="Lani sweaty" width="150"> |
| **Grace**<br>`woman-02` | <img src="screenshots/signs/grace_tired.jpg" alt="Grace tired" width="150"> | <img src="screenshots/signs/grace_red_eyes.jpg" alt="Grace red_eyes" width="150"> | <img src="screenshots/signs/grace_tears.jpg" alt="Grace tears" width="150"> | <img src="screenshots/signs/grace_sweaty.jpg" alt="Grace sweaty" width="150"> |

## Marcus Owusu (Trey) — Emotion Intensity (`0.5`, `1.0`, `1.5`)

The engine sends an emotion intensity from `0` to `2`. The face compresses it (`x / (1 + 0.6x)`) so everyday turns stay natural and strong values do not turn into grimaces: `0.5` shows at 38 % of the full expression, `1.0` at 63 %, `1.5` at 79 % and `2.0` at 91 %.

| Emotion | Neutral (`0`) | Strength `0.5` | Strength `1.0` | Strength `1.5` |
| --- | --- | --- | --- | --- |
| `happy` | <img src="screenshots/emotions/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="150"> | <img src="screenshots/intensity/trey_happy_0.5.jpg" alt="Marcus Owusu (Trey) happy 0.5" width="150"> | <img src="screenshots/intensity/trey_happy_1.0.jpg" alt="Marcus Owusu (Trey) happy 1.0" width="150"> | <img src="screenshots/intensity/trey_happy_1.5.jpg" alt="Marcus Owusu (Trey) happy 1.5" width="150"> |
| `sad` | <img src="screenshots/emotions/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="150"> | <img src="screenshots/intensity/trey_sad_0.5.jpg" alt="Marcus Owusu (Trey) sad 0.5" width="150"> | <img src="screenshots/intensity/trey_sad_1.0.jpg" alt="Marcus Owusu (Trey) sad 1.0" width="150"> | <img src="screenshots/intensity/trey_sad_1.5.jpg" alt="Marcus Owusu (Trey) sad 1.5" width="150"> |
| `fear` | <img src="screenshots/emotions/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="150"> | <img src="screenshots/intensity/trey_fear_0.5.jpg" alt="Marcus Owusu (Trey) fear 0.5" width="150"> | <img src="screenshots/intensity/trey_fear_1.0.jpg" alt="Marcus Owusu (Trey) fear 1.0" width="150"> | <img src="screenshots/intensity/trey_fear_1.5.jpg" alt="Marcus Owusu (Trey) fear 1.5" width="150"> |
| `disgust` | <img src="screenshots/emotions/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="150"> | <img src="screenshots/intensity/trey_disgust_0.5.jpg" alt="Marcus Owusu (Trey) disgust 0.5" width="150"> | <img src="screenshots/intensity/trey_disgust_1.0.jpg" alt="Marcus Owusu (Trey) disgust 1.0" width="150"> | <img src="screenshots/intensity/trey_disgust_1.5.jpg" alt="Marcus Owusu (Trey) disgust 1.5" width="150"> |
| `anger` | <img src="screenshots/emotions/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="150"> | <img src="screenshots/intensity/trey_anger_0.5.jpg" alt="Marcus Owusu (Trey) anger 0.5" width="150"> | <img src="screenshots/intensity/trey_anger_1.0.jpg" alt="Marcus Owusu (Trey) anger 1.0" width="150"> | <img src="screenshots/intensity/trey_anger_1.5.jpg" alt="Marcus Owusu (Trey) anger 1.5" width="150"> |
| `surprise` | <img src="screenshots/emotions/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="150"> | <img src="screenshots/intensity/trey_surprise_0.5.jpg" alt="Marcus Owusu (Trey) surprise 0.5" width="150"> | <img src="screenshots/intensity/trey_surprise_1.0.jpg" alt="Marcus Owusu (Trey) surprise 1.0" width="150"> | <img src="screenshots/intensity/trey_surprise_1.5.jpg" alt="Marcus Owusu (Trey) surprise 1.5" width="150"> |
| `boredom` | <img src="screenshots/emotions/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="150"> | <img src="screenshots/intensity/trey_boredom_0.5.jpg" alt="Marcus Owusu (Trey) boredom 0.5" width="150"> | <img src="screenshots/intensity/trey_boredom_1.0.jpg" alt="Marcus Owusu (Trey) boredom 1.0" width="150"> | <img src="screenshots/intensity/trey_boredom_1.5.jpg" alt="Marcus Owusu (Trey) boredom 1.5" width="150"> |
| `confidence` | <img src="screenshots/emotions/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="150"> | <img src="screenshots/intensity/trey_confidence_0.5.jpg" alt="Marcus Owusu (Trey) confidence 0.5" width="150"> | <img src="screenshots/intensity/trey_confidence_1.0.jpg" alt="Marcus Owusu (Trey) confidence 1.0" width="150"> | <img src="screenshots/intensity/trey_confidence_1.5.jpg" alt="Marcus Owusu (Trey) confidence 1.5" width="150"> |
| `confusion` | <img src="screenshots/emotions/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="150"> | <img src="screenshots/intensity/trey_confusion_0.5.jpg" alt="Marcus Owusu (Trey) confusion 0.5" width="150"> | <img src="screenshots/intensity/trey_confusion_1.0.jpg" alt="Marcus Owusu (Trey) confusion 1.0" width="150"> | <img src="screenshots/intensity/trey_confusion_1.5.jpg" alt="Marcus Owusu (Trey) confusion 1.5" width="150"> |
| `excitement` | <img src="screenshots/emotions/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="150"> | <img src="screenshots/intensity/trey_excitement_0.5.jpg" alt="Marcus Owusu (Trey) excitement 0.5" width="150"> | <img src="screenshots/intensity/trey_excitement_1.0.jpg" alt="Marcus Owusu (Trey) excitement 1.0" width="150"> | <img src="screenshots/intensity/trey_excitement_1.5.jpg" alt="Marcus Owusu (Trey) excitement 1.5" width="150"> |
| `playfulness` | <img src="screenshots/emotions/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="150"> | <img src="screenshots/intensity/trey_playfulness_0.5.jpg" alt="Marcus Owusu (Trey) playfulness 0.5" width="150"> | <img src="screenshots/intensity/trey_playfulness_1.0.jpg" alt="Marcus Owusu (Trey) playfulness 1.0" width="150"> | <img src="screenshots/intensity/trey_playfulness_1.5.jpg" alt="Marcus Owusu (Trey) playfulness 1.5" width="150"> |

## Marcus Owusu (Trey) — Pain & Wince

Pain (`0`–`10`) combines Prkachin–Solomon facial action units for the lasting pain baseline with periodic acute winces from level `3` upward.

| `pain=0` | `pain=3` | `pain=6` | `pain=10` | `wince` (peak at `pain=6`) |
| --- | --- | --- | --- | --- |
| <img src="screenshots/pain/trey_pain_0.jpg" alt="Marcus Owusu (Trey) pain 0" width="160"> | <img src="screenshots/pain/trey_pain_3.jpg" alt="Marcus Owusu (Trey) pain 3" width="160"> | <img src="screenshots/pain/trey_pain_6.jpg" alt="Marcus Owusu (Trey) pain 6" width="160"> | <img src="screenshots/pain/trey_pain_10.jpg" alt="Marcus Owusu (Trey) pain 10" width="160"> | <img src="screenshots/reactions/trey_wince.jpg" alt="Marcus Owusu (Trey) wince" width="160"> |

## Marcus Owusu (Trey) — Discomfort (`0`, `0.5`, `1`)

Discomfort expresses unease on sensitive topics by pulling gaze down and aside, raising inner brows slightly, and depressing mouth corners.

| `discomfort=0` | `discomfort=0.5` | `discomfort=1` |
| --- | --- | --- |
| <img src="screenshots/discomfort/trey_discomfort_0.jpg" alt="Marcus Owusu (Trey) discomfort 0" width="180"> | <img src="screenshots/discomfort/trey_discomfort_0.5.jpg" alt="Marcus Owusu (Trey) discomfort 0.5" width="180"> | <img src="screenshots/discomfort/trey_discomfort_1.jpg" alt="Marcus Owusu (Trey) discomfort 1" width="180"> |

## Marcus Owusu (Trey) — Attention, Look Away & Crying

Attention states (`listening`, `thinking`) and transient cues (`lookaway`, `cry=1`) show engagement, cognitive pause, gaze aversion, and tearful breakdown.

| `listening` | `thinking` | `lookaway` | `cry=1` |
| --- | --- | --- | --- |
| <img src="screenshots/attention/trey_listening.jpg" alt="Marcus Owusu (Trey) listening" width="170"> | <img src="screenshots/attention/trey_thinking.jpg" alt="Marcus Owusu (Trey) thinking" width="170"> | <img src="screenshots/attention/trey_lookaway.jpg" alt="Marcus Owusu (Trey) lookaway" width="170"> | <img src="screenshots/reactions/trey_crying.jpg" alt="Marcus Owusu (Trey) crying" width="170"> |

## Marcus Owusu (Trey) — Visible Sign Strength (`0.5` vs. `1.0`)

Every sign accepts a `0`–`1` strength so symptoms can build gradually during a consultation.

| Sign | Neutral (`0`) | Half (`0.5`) | Full (`1.0`) |
| --- | --- | --- | --- |
| `pale` | <img src="screenshots/signs/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="160"> | <img src="screenshots/sign-strengths/trey_pale_0.5.jpg" alt="Marcus Owusu (Trey) pale 0.5" width="160"> | <img src="screenshots/signs/trey_pale.jpg" alt="Marcus Owusu (Trey) pale 1.0" width="160"> |
| `flushed` | <img src="screenshots/signs/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="160"> | <img src="screenshots/sign-strengths/trey_flushed_0.5.jpg" alt="Marcus Owusu (Trey) flushed 0.5" width="160"> | <img src="screenshots/signs/trey_flushed.jpg" alt="Marcus Owusu (Trey) flushed 1.0" width="160"> |
| `jaundice` | <img src="screenshots/signs/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="160"> | <img src="screenshots/sign-strengths/trey_jaundice_0.5.jpg" alt="Marcus Owusu (Trey) jaundice 0.5" width="160"> | <img src="screenshots/signs/trey_jaundice.jpg" alt="Marcus Owusu (Trey) jaundice 1.0" width="160"> |
| `cyanosis` | <img src="screenshots/signs/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="160"> | <img src="screenshots/sign-strengths/trey_cyanosis_0.5.jpg" alt="Marcus Owusu (Trey) cyanosis 0.5" width="160"> | <img src="screenshots/signs/trey_cyanosis.jpg" alt="Marcus Owusu (Trey) cyanosis 1.0" width="160"> |
| `tired` | <img src="screenshots/signs/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="160"> | <img src="screenshots/sign-strengths/trey_tired_0.5.jpg" alt="Marcus Owusu (Trey) tired 0.5" width="160"> | <img src="screenshots/signs/trey_tired.jpg" alt="Marcus Owusu (Trey) tired 1.0" width="160"> |
| `red_eyes` | <img src="screenshots/signs/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="160"> | <img src="screenshots/sign-strengths/trey_red_eyes_0.5.jpg" alt="Marcus Owusu (Trey) red_eyes 0.5" width="160"> | <img src="screenshots/signs/trey_red_eyes.jpg" alt="Marcus Owusu (Trey) red_eyes 1.0" width="160"> |
| `tears` | <img src="screenshots/signs/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="160"> | <img src="screenshots/sign-strengths/trey_tears_0.5.jpg" alt="Marcus Owusu (Trey) tears 0.5" width="160"> | <img src="screenshots/signs/trey_tears.jpg" alt="Marcus Owusu (Trey) tears 1.0" width="160"> |
| `sweaty` | <img src="screenshots/signs/trey_neutral.jpg" alt="Marcus Owusu (Trey) neutral" width="160"> | <img src="screenshots/sign-strengths/trey_sweaty_0.5.jpg" alt="Marcus Owusu (Trey) sweaty 0.5" width="160"> | <img src="screenshots/signs/trey_sweaty.jpg" alt="Marcus Owusu (Trey) sweaty 1.0" width="160"> |

## Marcus Owusu (Trey) — Clinical Combinations

Multiple emotions, pain, discomfort, crying, and visible signs layer simultaneously to depict realistic clinical moments.

| Scenario | Preview | Steps |
| --- | --- | --- |
| Marcus Owusu opening look (`case-108`) | <img src="screenshots/marcus/trey_case_look.jpg" alt="Marcus Owusu opening look" width="190"> | `fear@1`, `pain=4`, `breathing=fast_shallow`, `signs=flushed+sweaty` |
| Pain attack | <img src="screenshots/combinations/trey_pain_attack.jpg" alt="Pain attack combination" width="190"> | `fear@1.3`, `pain=8`, `breathing=fast_shallow`, `signs=sweaty+pale` |
| Feverish and exhausted | <img src="screenshots/combinations/trey_feverish.jpg" alt="Feverish combination" width="190"> | `sad@0.6`, `discomfort=0.8`, `signs=flushed+sweaty+tired` |
| Jaundiced and guarded | <img src="screenshots/combinations/trey_jaundiced_guarded.jpg" alt="Jaundiced and guarded combination" width="190"> | `anger@0.6`, `discomfort=0.5`, `signs=jaundice+red_eyes` |
| Breaks down in tears | <img src="screenshots/combinations/trey_breakdown.jpg" alt="Breaks down in tears combination" width="190"> | `sad@1.4`, `cry=1`, `sign=red_eyes@0.5` |

## Breathing Patterns (Live Movement Only)

Breathing is continuous chest and shoulder animation in `VIPBody.cpp` and is only visible in live video, not in still screenshots.

| Pattern | Rate | Depth | Shoulder lift |
| --- | --- | --- | --- |
| `normal` | 14 / min | 1.0 | 0.15 |
| `fast_shallow` | 28 / min | 0.55 | 0.35 |
| `laboured` | 24 / min | 1.6 | 1.0 |
| `slow_deep` | 9 / min | 1.5 | 0.2 |
| `sobbing` (auto during `cry>=0.5`) | 22 / min | 1.4 | 0.7 |

## Consultation Room Views

Turning the camera widens the lens (`65 mm` to `24 mm`) and increases aperture so the doctor can look around the clinic room.

| `look=30:-5` (Right wall) | `look=55:-12` (Filing & anatomy) | `look=-45:-5` (Door & certificates) |
| --- | --- | --- |
| <img src="screenshots/room/room_look_30_-5.jpg" alt="Room view look 30:-5" width="280"> | <img src="screenshots/room/room_look_55_-12.jpg" alt="Room view look 55:-12" width="280"> | <img src="screenshots/room/room_look_-45_-5.jpg" alt="Room view look -45:-5" width="280"> |
