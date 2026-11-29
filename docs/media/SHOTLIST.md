# Shot list: screenshots and videos for the docs

Every place in the docs that waits for a picture has an HTML comment starting with `📸 SCREENSHOT` or `🎬 VIDEO`. Comments are invisible on GitHub, so nothing looks broken until the file exists.

**To add one:** save the file under the name below in `docs/media/`, then delete the comment markers (`<!--` and `-->`) around the image line. For videos, upload the `.mp4` by dragging it into a GitHub issue or pull request comment, copy the link it gives you, and put it in place of `LINK-TO-VIDEO`. Or put a YouTube link there.

Tips: capture at 16:9, at least 1600 px wide. Press `H` on the interview screen to hide the controls and `C` to toggle captions. Use a realistic student name. Make sure no API key or private data is visible.

## Screenshots

| File | Where | What to show |
|---|---|---|
| `interview.jpg` | README (top) | The interview: patient full screen, captions on, controls hidden. The best-looking frame you have |
| `landing.jpg` | student.md, step 1 | Start page with the two role cards |
| `student-patients.jpg` | student.md, step 2 | "Choose a patient" grid with name entered |
| `student-briefing.jpg` | student.md, step 3 | Briefing card with the two-minute timer |
| `student-interview.jpg` | student.md, step 4 | Interview with notes panel open and some notes typed |
| `student-look-around.jpg` | student.md, step 4 | Picture dragged to look around the office |
| `student-review.jpg` | student.md, step 5 | "Interview submitted": student's diagnosis next to the case diagnosis (ideally graded, with feedback) |
| `teacher-library.jpg` | teacher.md | Case library with own cases and the six presets |
| `teacher-builder-patient.jpg` | teacher.md | Builder step 1 with the face picker |
| `teacher-builder-condition.jpg` | teacher.md | Builder step 3: pain slider, breathing, visible signs ticked |
| `teacher-review.jpg` | teacher.md | Student responses: diagnosis comparison, transcript open, grade and feedback |

## Videos

| Thumbnail file | Where | What to record | Length |
|---|---|---|---|
| `video-thumbnail.jpg` | README (top) | The main demo: Sofia (case-105) from greeting to diagnosis, see [the demo script](../../cases/case-105-demo.md) | 2–3 min |
| `video-interview-thumbnail.jpg` | student.md | The whole student flow: role, patient, briefing (skip ahead), interview, submit, review | 2–4 min |
| `video-voice-thumbnail.jpg` | voice.md | A moment with a sigh or hesitation, an interruption, and a "mhm" that does not interrupt | 30–60 s |
| `video-face-thumbnail.jpg` | face.md | Close-up: thinking, a wince, then crying, then relief (debug panel scenes help, then hide the panel) | 30–60 s |

A thumbnail is any still from the video. Overlay a ▶ symbol if you like.

## Gallery screenshots to refresh

The sweat screenshots in `docs/screenshots/` were taken before the calmer sweat shine landed, and look much glossier than the app does now. Regenerate them with `python unreal/capture_docs.py` before the final submission. The docs avoid showing them for now.
