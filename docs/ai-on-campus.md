# 🏫 AI on Campus: the Reply challenge

[← Back to the overview](../README.md)

Reply asked us to *pick a real problem in learning or teaching at university that students or teachers face, and design an AI-based solution*, in one of three areas: **Teaching, Learning, Assessment**. Anamios covers all three.

## The real problem

Medical students have to learn to **take a history**: talk to a patient, ask the right questions, earn their trust and work out what is wrong. It is examined in practical exams with actors who play patients.

| Today | Why it hurts |
|---|---|
| 🎭 Practice needs a trained actor and a tutor | Expensive and hard to schedule, so each student practises only a handful of times |
| 📝 The rest is textbooks and case write-ups | A text case gives every fact away. A real patient does not |
| ⏳ Feedback comes once, at the end of a seminar | Mistakes in how a student asks and listens are found late, often in the exam itself |
| 👩‍🏫 Teachers see the result, not the conversation | They cannot tell *why* a student missed the diagnosis |

## Our answer

**A virtual patient that any student can talk to, any time, followed by feedback straight away and a teacher who sees the whole conversation.** The student speaks, the AI patient answers with a voice and a face, and only tells their story to a student who asks well.

▶️ [The 2-minute demo on YouTube](https://youtu.be/pyUZ4c7AXdg) · 🎬 [a student interview](../videos/student-interview-sofia-ahmadi-ectopic-pregnancy.mp4) · [the feedback afterwards](../videos/feedback-after-interview.mp4) · [a teacher building a case](../videos/teacher-case-builder-demo.mov)

## The three areas

### 🟦 Teaching: catch confusion before the exam

*Reply: "Turn student questions, errors and uncertainty into timely teaching action."*

- Every interview lands on the teacher's **Student responses** screen, with a count of those still to review.
- The teacher sees the student's diagnosis **next to** the real one, the full transcript, and the AI feedback: which facts the student missed and how they communicated.
- So the teacher sees *where* a student went wrong (never asked about medication, rushed through closed questions, missed a worried hint) weeks before the exam, and can respond with a grade and written feedback.
- Teachers write new cases in four plain steps, so practice can follow what the class is struggling with.

### 🟩 Learning: don't just solve it, learn it

*Reply: "Build AI that helps students master difficult problems without taking over the thinking."*

The AI here is the **patient, not a helper**. It never does the thinking for the student:

- It **never names the diagnosis** and never volunteers facts. Only the opening complaint comes for free.
- Secrets come out only after the student **earns trust** with open, kind, well-explained questions. Rushing, jargon and judging lose trust. Trying to trick the AI earns nothing.
- It behaves like a person, not an answer machine: worried, embarrassed, stubborn. The student practises the real skill, the conversation, not just looking up facts.
- Students can practise as often as they like. Each conversation is different, even with the same patient.

### 🟧 Assessment: show your reasoning, not just your output

*Reply: "Design better ways for students to demonstrate understanding, decisions and progress in an AI-enabled university."*

The answer alone is not the grade. Anamios looks at **how the student got there**:

| What is assessed | How |
|---|---|
| **The answer** | The student's diagnosis next to the case diagnosis, and the findings that point to it |
| **The reasoning** | The student writes down the symptoms they found and why they suspect this disease |
| **The process** | A checklist of every fact in the case: found, partly found or missed, and where in the talk it came out. For each missed fact, a question that would have found it |
| **The conversation skills** | Structure, listening, focused questions and handling emotions, each rated 1 to 5 with a reason, plus notes on the student's own sentences (*You said* / *Better*) |
| **Progress** | Three concrete next steps for the next interview, each with a way to tell it worked |

The AI feedback is for practice. **The teacher's grade counts.** The page says so.

## Where AI is used

| AI role | What it does |
|---|---|
| 🧠 The patient | Plays the role from the teacher's case, in short, natural sentences |
| 🎬 The director | Judges each question (open, kind, rushed?) and decides how much the patient trusts the student |
| 🎙️ The voice | Hears the student and speaks the patient's answer with emotion (ElevenLabs) |
| 🙂 The face | Moves the lips with the voice and shows feeling, pain and illness (Unreal Engine MetaHuman) |
| 📊 The tutor | Reads the finished interview and writes the checklist, ratings, notes and next steps |

## Does it work?

- **The patient keeps its secrets.** In our tests with AI "students", the old approach gave secrets away to every student, even rude ones. Ours gave them only to the kind, careful students, after a hint, and never invented facts. [Details](how-it-works.md#how-we-know-it-works)
- **The feedback matches the interview.** Each ready-made case has a scripted model interview. Graded by the feedback, these scored 66 to 92 out of 100, and the facts each run missed are listed in the [demo scripts](../cases/). Re-grading the same interview moves the score by only a few points.

## Fair and safe

- No accounts and no tracking. Interviews stay on the computer that runs the app.
- Students never see the diagnosis before they submit.
- The AI feedback is labelled as such. Teachers decide the grade.
- The medical content of the cases was written by our team and has not been checked by a doctor yet.

## What comes next

- A **class overview** for teachers: which facts and skills most students miss, so a seminar can target them.
- Student **logins**, so progress can be followed over a semester. Today a student's feedback is found by the name they type.
- More cases, written together with medical teachers.

---

[← Back to the overview](../README.md) · [🎓 The student's interview](student.md) · [👩‍🏫 The teacher's side](teacher.md)
