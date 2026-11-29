<p align="center">
  <img src="teacher-ui/static/assets/logo.png" alt="Anamios logo" width="140">
</p>

<h1 align="center">Anamios · Virtual Interview Patient</h1>

<p align="center"><b>A patient you can talk to, any time, who answers like a real person.</b><br>
HackaTUM 2026 · Avelios challenge · Reply challenge "AI on Campus"</p>

---

Every doctor learns to take a medical history by talking to patients. Universities train this with actors who play patients, but actors are expensive and hard to book, so most students practise only a few times.

**Anamios gives every student a patient of their own.** The student simply speaks. The patient answers out loud, with a face that shows how they feel, and a story they only tell to a doctor who asks the right questions, kindly.

**▶️ [Watch the 2-minute demo on YouTube](https://youtu.be/oTiYO5FRs70)**: a teacher creates a case, a student interviews Marcus, then the feedback.

**🎬 All recordings**

| | |
|---|---|
| The 2-minute demo (same as on YouTube) | [watch](videos/anamios-demo.mp4) |
| Interview with Sofia, 31: belly pain, playing it down | [watch](videos/student-interview-sofia-ahmadi-ectopic-pregnancy.mp4) |
| Interview with Marcus, 29: sure it is his heart | [watch](videos/student-interview-marcus-owusu-panic-attack.mp4) |
| Interview with Carmen, 46: on edge for months | [watch](videos/student-interview-carmen-ortiz-hyperthyroidism.mp4) |
| Feedback after the interview | [watch](videos/feedback-after-interview.mp4) |
| A teacher builds a new patient | [watch](videos/teacher-case-builder-demo.mov) |

<p align="center"><img src="docs/media/interview.jpg" alt="A student interviewing the virtual patient" width="800"></p>

## In 30 seconds

| | |
|---|---|
| 🗣️ **Talk, don't type** | The student speaks into the microphone. The patient replies with a natural voice that sighs, hesitates and gets upset. |
| 🎭 **A real personality** | Shy, anxious, distrustful, bossy or playing it down: two patients with the same illness feel completely different. |
| 🔒 **Secrets need trust** | The embarrassing part of the story only comes out when the student is respectful and asks about it. |
| 😟 **A face that reacts** | A lifelike 3D patient listens, thinks, winces in pain, looks pale or sweaty, and can break down in tears. |
| 📊 **Feedback straight away** | After the interview the student gets a score, a checklist of what they found and missed, and tips on their own sentences. |
| 👩‍🏫 **Teachers write the cases** | A four-step form turns a teacher's idea into a playable patient. Teachers then read each interview and give a grade. |

## Explore the project

| Page | What you will find |
|---|---|
| 🎓 [The student's interview](docs/student.md) | From choosing a patient to the feedback afterwards, step by step |
| 👩‍🏫 [The teacher's side](docs/teacher.md) | Building a patient in four steps, and grading students |
| 🧠 [A patient with a mind of their own](docs/patient-mind.md) | Personality, secrets, trust and feelings that change over the talk |
| 🎙️ [A voice that feels](docs/voice.md) | How the patient sounds human: sighs, pauses, interruptions |
| 🙂 [A face that reacts](docs/face.md) | Six 3D patients, twelve emotions, pain, breathing and illness you can see |
| 📋 [Six patients, six stories](docs/cases.md) | The ready-made cases, from panic attack to ectopic pregnancy |
| ⚙️ [How it works](docs/how-it-works.md) | The whole system in one picture, plus how we tested it |
| 🖼️ [Gallery of patient states](docs/patient-states.md) | Every face, emotion and visible sign side by side |
| 🏫 [AI on Campus](docs/ai-on-campus.md) | Our answer to the Reply challenge: teaching, learning and assessment |
| 📄 [Everything as one PDF](docs/Anamios.pdf) | All of these pages in one document, with pictures |

## How we meet the Avelios challenge

| Avelios asked for | What Anamios does | More |
|---|---|---|
| Believable medical background | Every case has a life story, history, medication, family and lifestyle; six ready-made cases | [Cases](docs/cases.md) |
| Speaks and understands English | Fully spoken conversation, with captions | [Voice](docs/voice.md) |
| Distinct personality, emotion in the voice | Seven personality types; emotional voice with sighs, gulps and laughs | [Mind](docs/patient-mind.md), [Voice](docs/voice.md) |
| Flowing talk, facts only when asked | Facts are released step by step; secrets need trust | [Mind](docs/patient-mind.md) |
| Working demo | Live demo, recorded videos, and a Windows app | [Student](docs/student.md) |
| *Nice to have:* teacher tool | Case builder and review screen with grades | [Teacher](docs/teacher.md) |
| *Nice to have:* structured history taking | A checklist of every case fact: found, partly found or missed | [Student](docs/student.md) |
| *Nice to have:* student feedback | Instant score, communication ratings, tips and next steps, plus the teacher's grade | [Student](docs/student.md) |
| *Nice to have:* avatar and facial expressions | Unreal Engine MetaHuman with emotions, pain and visible signs | [Face](docs/face.md) |

## How we meet the Reply challenge: AI on Campus

Reply asked for an AI solution to a real learning or teaching problem at university. Ours: medical students get too little practice, and too little feedback, in talking to patients.

| Reply area | What Anamios does | More |
|---|---|---|
| 🟦 **Teaching:** catch confusion before the exam | Teachers see every interview: transcript, missed facts and communication ratings, and respond with a grade and feedback long before the exam | [AI on Campus](docs/ai-on-campus.md#-teaching-catch-confusion-before-the-exam), [Teacher](docs/teacher.md) |
| 🟩 **Learning:** don't just solve it, learn it | The AI is the patient, not a helper: it never names the diagnosis and shares its secrets only with a student who asks well | [AI on Campus](docs/ai-on-campus.md#-learning-dont-just-solve-it-learn-it), [Mind](docs/patient-mind.md) |
| 🟧 **Assessment:** show your reasoning, not just your output | Feedback grades the process: which facts were found and where, how the student asked and listened, and their written reasoning, not only the final diagnosis | [AI on Campus](docs/ai-on-campus.md#-assessment-show-your-reasoning-not-just-your-output), [Student](docs/student.md) |

## Team

| Who | Built |
|---|---|
| Maia ([maiafilip](https://github.com/maiafilip)) | Teacher website and patient case format |
| Senan ([Senan04](https://github.com/Senan04)) | AI patient engine, prompt design, speed |
| Nayer ([Nayer-kotry](https://github.com/Nayer-kotry)) | AI patient engine and ElevenLabs voice |
| Jennifer ([superc0mputer](https://github.com/superc0mputer)) | 3D patient in Unreal Engine |

## For developers

Installation, running, testing and every technical detail are in the **[developer guide](docs/developer-guide.md)**.

The repository is public, so it holds only our own code. The 3D patients are rebuilt on your machine from Epic's MetaHuman presets, and no API keys are stored here. The medical content of the cases was written by us and has not been checked by a doctor.
