#!/usr/bin/env python3
"""Capture documentation screenshots and Teacher UI neutral portraits from Unreal Engine 5.8.

Runs one Unreal game window at a time with -VIPShots, crops each raw PNG consistently,
converts to compact JPGs under docs/screenshots/ and teacher-ui/static/patients/, and
generates docs/patient-states.md from the produced files.

Usage:
  python unreal/capture_docs.py                     # run everything
  python unreal/capture_docs.py --calibrate         # render one neutral frame for crop checks
  python unreal/capture_docs.py --only emotions     # run selected groups (comma-separated)
  python unreal/capture_docs.py --patients Trey     # re-shoot only named preset(s)
  python unreal/capture_docs.py --skip-render       # re-crop existing raw PNGs and rebuild docs
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageStat

REPO_ROOT = Path(__file__).resolve().parents[1]
PROJECT_DIR = REPO_ROOT / "unreal" / "VIPPatient"
UPROJECT = PROJECT_DIR / "VIPPatient.uproject"
PATIENTS_JSON = PROJECT_DIR / "Scripts" / "patients.json"
RAW_ROOT = PROJECT_DIR / "Saved" / "DocShots"
DOCS_DIR = REPO_ROOT / "docs"
SHOTS_DIR = DOCS_DIR / "screenshots"
DOCS_MD = DOCS_DIR / "patient-states.md"
PORTRAITS_DIR = REPO_ROOT / "teacher-ui" / "static" / "patients"

RES_X = 1280
RES_Y = 720
THUMB_WIDTH = 480
ROOM_WIDTH = 960
JPG_QUALITY = 85

EMOTIONS = [
    "neutral",
    "happy",
    "sad",
    "fear",
    "disgust",
    "anger",
    "surprise",
    "boredom",
    "confidence",
    "confusion",
    "excitement",
    "playfulness",
]

SIGNS = [
    "pale",
    "flushed",
    "jaundice",
    "cyanosis",
    "tired",
    "red_eyes",
    "tears",
    "sweaty",
]

# Marcus Owusu (Trey, man-03, age 29) is always first in every table.
PATIENT_ORDER = ["Trey", "Bruce", "Walter", "Sunita", "Lani", "Grace"]
PATIENT_OVERRIDES = {
    "Trey": {"age": 29, "label": "Marcus Owusu (Trey)"},
}

# Normalized crop boxes (left, top, right, bottom) relative to raw frame dimensions.
# Calibrated against the 65 mm ConsultationRoom camera (patient head in upper-middle).
CROPS = {
    "shoulders": (0.26, 0.03, 0.74, 0.96),
    "face": (0.34, 0.06, 0.66, 0.74),
}


def find_unreal_editor() -> Path:
    """Locate UnrealEditor binary on Windows or macOS without hardcoded user paths."""
    env_root = os.environ.get("UE_ROOT", "").strip()
    candidates: list[Path] = []
    system = platform.system()

    if env_root:
        candidates.append(Path(env_root))

    if system == "Windows":
        try:
            import winreg  # type: ignore

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\EpicGames\Unreal Engine\5.8"
            ) as key:
                installed, _ = winreg.QueryValueEx(key, "InstalledDirectory")
                if installed:
                    candidates.append(Path(installed))
        except OSError:
            pass
        candidates.append(Path.home() / "Epic Games" / "UE_5.8")
        prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        candidates.append(Path(prog_files) / "Epic Games" / "UE_5.8")
        rel_bin = Path("Engine") / "Binaries" / "Win64" / "UnrealEditor.exe"
    elif system == "Darwin":
        candidates.append(Path("/Users/Shared/Epic Games/UE_5.8"))
        rel_bin = (
            Path("Engine")
            / "Binaries"
            / "Mac"
            / "UnrealEditor.app"
            / "Contents"
            / "MacOS"
            / "UnrealEditor"
        )
    else:
        raise RuntimeError(f"Unsupported OS for Unreal capture: {system}")

    for root in candidates:
        exe = root / rel_bin
        if exe.is_file():
            return exe

    searched = ", ".join(str(c / rel_bin) for c in candidates)
    raise RuntimeError(f"Unreal Engine 5.8 editor not found (set UE_ROOT). Checked: {searched}")


def ensure_no_unreal_running() -> None:
    """Abort if another Unreal or VIPPatient process is already running."""
    system = platform.system()
    if system == "Windows":
        res = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            check=False,
        )
        for line in res.stdout.splitlines():
            name = line.split(",")[0].strip('"').lower()
            if "unrealeditor" in name or "vippatient" in name:
                raise RuntimeError(
                    f"Another Unreal/VIPPatient process is running ({name}). Close it first."
                )
    else:
        res = subprocess.run(
            ["pgrep", "-f", "UnrealEditor.*VIPPatient|VIPPatient\\.app"],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            raise RuntimeError("Another VIPPatient Unreal process is running; close it first.")


def load_patients() -> list[dict]:
    raw = json.loads(PATIENTS_JSON.read_text(encoding="utf-8"))["patients"]
    by_preset = {p["preset"]: p for p in raw}
    ordered: list[dict] = []
    for preset in PATIENT_ORDER:
        if preset not in by_preset:
            continue
        item = dict(by_preset[preset])
        item.update(PATIENT_OVERRIDES.get(preset, {}))
        item.setdefault("label", preset)
        item["slug"] = preset.lower()
        ordered.append(item)
    for p in raw:
        if p["preset"] not in PATIENT_ORDER:
            item = dict(p)
            item.setdefault("label", p["preset"])
            item["slug"] = p["preset"].lower()
            ordered.append(item)
    return ordered


def index_raw_shots(raw_dir: Path) -> dict[int, Path]:
    """Map integer step index NN from NN_<step>.png to its file path."""
    indexed: dict[int, Path] = {}
    for png in sorted(raw_dir.glob("*.png")):
        prefix = png.stem.split("_", 1)[0]
        if prefix.isdigit():
            indexed[int(prefix)] = png
    return indexed


def run_shots_batch(
    editor: Path,
    batch_name: str,
    patient: dict,
    steps: list[str],
    skip_render: bool,
) -> dict[int, Path]:
    """Execute one -VIPShots run (or reuse existing raw PNGs when skip_render is True)."""
    raw_dir = RAW_ROOT / batch_name
    log_path = RAW_ROOT / f"{batch_name}.log"

    if not skip_render:
        ensure_no_unreal_running()
        if raw_dir.exists():
            shutil.rmtree(raw_dir)
        raw_dir.mkdir(parents=True, exist_ok=True)
        if log_path.exists():
            log_path.unlink()

        cmd = [
            str(editor),
            str(UPROJECT),
            "-game",
            "-windowed",
            f"-resx={RES_X}",
            f"-resy={RES_Y}",
            f"-VIPGender={patient['gender']}",
            f"-VIPAge={patient['age']}",
            f"-VIPShots={','.join(steps)}",
            f"-VIPShotDir={raw_dir}",
            f"-abslog={log_path}",
            "-nosplash",
            "-unattended",
            "-stdout",
            "-FullStdOutLogOutput",
        ]
        print(f"==> [{batch_name}] {patient['label']} ({len(steps)} steps)...")
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        log_text = (
            log_path.read_text(encoding="utf-8", errors="replace")
            if log_path.is_file()
            else proc.stdout + "\n" + proc.stderr
        )
        if "VIP: SHOTS DONE" not in log_text:
            raise RuntimeError(
                f"Batch '{batch_name}' did not log 'VIP: SHOTS DONE'. See {log_path}"
            )
        expected_patient = f"Patient {patient['preset']} ("
        if expected_patient not in log_text:
            raise RuntimeError(
                f"Batch '{batch_name}' did not select {patient['preset']}. See {log_path}"
            )
        if "not found (rebuild the room" in log_text:
            raise RuntimeError(
                f"Batch '{batch_name}' reported missing decal materials; rebuild room first."
            )

    indexed = index_raw_shots(raw_dir)
    if len(indexed) < len(steps):
        raise RuntimeError(
            f"Batch '{batch_name}' produced {len(indexed)} PNGs, expected {len(steps)} in {raw_dir}"
        )
    return indexed


def check_not_blank(image: Image.Image, target: Path) -> None:
    stat = ImageStat.Stat(image.convert("L"))
    if stat.mean[0] < 12.0 or stat.stddev[0] < 10.0:
        raise RuntimeError(
            f"Frame looks blank/black ({target}): mean={stat.mean[0]:.1f}, std={stat.stddev[0]:.1f}"
        )


def save_cropped(
    src_png: Path,
    dst_jpg: Path,
    mode: str,
    width: int = THUMB_WIDTH,
) -> tuple[int, int]:
    """Crop src_png according to mode ('shoulders', 'face', 'portrait', 'room') and save JPG."""
    image = Image.open(src_png).convert("RGB")
    w, h = image.size

    if mode == "portrait":
        # Match unreal/render_portraits.sh 4:5 portrait crop (480x600).
        ch = round(h * 0.97)
        cw = round(ch * 4 / 5)
        left = (w - cw) // 2
        top = round(h * 0.03)
        cropped = image.crop((left, top, left + cw, top + ch))
        target_size = (480, 600)
    elif mode == "room":
        cropped = image
        target_size = (width, round(h * width / w))
    else:
        fx0, fy0, fx1, fy1 = CROPS[mode]
        box = (round(w * fx0), round(h * fy0), round(w * fx1), round(h * fy1))
        cropped = image.crop(box)
        cw, ch = cropped.size
        target_size = (width, round(ch * width / cw))

    resized = cropped.resize(target_size, Image.Resampling.LANCZOS)
    check_not_blank(resized, dst_jpg)
    dst_jpg.parent.mkdir(parents=True, exist_ok=True)
    resized.save(dst_jpg, quality=JPG_QUALITY, optimize=True, progressive=True)
    return target_size


def write_portrait_index(all_patients: list[dict]) -> None:
    """Write teacher-ui/static/patients/index.json matching render_portraits.sh."""
    PORTRAITS_DIR.mkdir(parents=True, exist_ok=True)
    moods = ["neutral", "happy", "sad", "fear", "disgust", "anger", "surprise"]
    entries = []
    for p in all_patients:
        folder = PORTRAITS_DIR / p["character"]
        rendered = [m for m in moods if (folder / f"{m}.jpg").is_file()]
        entries.append(
            {
                "character": p["character"],
                "gender": p["gender"],
                "age": p["age"],
                "moods": rendered,
            }
        )
    index_path = PORTRAITS_DIR / "index.json"
    index_path.write_text(
        json.dumps({"age_tolerance": 15, "patients": entries}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {index_path.relative_to(REPO_ROOT)}")


def run_emotions(
    editor: Path,
    patients: list[dict],
    all_patients: list[dict],
    skip_render: bool,
    save_docs: bool,
    save_portraits: bool,
    states: set[str] | None = None,
) -> None:
    target_emotions = [e for e in EMOTIONS if not states or e in states]
    if not target_emotions:
        return
    steps = ["hold=1"] + [e if e == "neutral" else f"{e}@1" for e in target_emotions]
    suffix = "_patch" if states else ""
    for p in patients:
        shots = run_shots_batch(editor, f"emotions_{p['slug']}{suffix}", p, steps, skip_render)
        if save_docs:
            for idx, emotion in enumerate(target_emotions, start=1):
                dst = SHOTS_DIR / "emotions" / f"{p['slug']}_{emotion}.jpg"
                save_cropped(shots[idx], dst, "shoulders")
        if save_portraits and "neutral" in target_emotions:
            neutral_idx = 1 + target_emotions.index("neutral")
            dst = PORTRAITS_DIR / p["character"] / "neutral.jpg"
            save_cropped(shots[neutral_idx], dst, "portrait")
    if save_portraits:
        write_portrait_index(all_patients)


def run_signs(
    editor: Path,
    patients: list[dict],
    skip_render: bool,
    states: set[str] | None = None,
) -> None:
    target_signs = [s for s in SIGNS if not states or s in states]
    include_neutral = not states or "neutral" in states
    if not target_signs and not include_neutral:
        return

    steps = ["hold=1"]
    captures: list[tuple[str, int]] = []
    if include_neutral:
        steps.append("neutral")
        captures.append(("neutral", len(steps) - 1))
    for sign in target_signs:
        if sign == "sweaty":
            steps.extend(["signs=", "-", "signs=sweaty", "-", "-", "-"])
        else:
            steps.extend(["signs=", f"signs={sign}", "-", "-"])
        captures.append((sign, len(steps) - 1))

    suffix = "_patch" if states else ""
    for p in patients:
        shots = run_shots_batch(editor, f"signs_{p['slug']}{suffix}", p, steps, skip_render)
        for name, idx in captures:
            dst = SHOTS_DIR / "signs" / f"{p['slug']}_{name}.jpg"
            save_cropped(shots[idx], dst, "face")


def run_marcus_intensity(
    editor: Path, marcus: dict, skip_render: bool, states: set[str] | None = None
) -> None:
    target_emotions = [e for e in EMOTIONS[1:] if not states or e in states]
    if not target_emotions:
        return
    steps_int = ["hold=1", "neutral"] if not states else ["hold=1"]
    int_captures: list[tuple[str, str, int]] = []
    for e in target_emotions:
        steps_int.extend([f"{e}@0.5", f"{e}@1.5"])
        int_captures.append((e, "0.5", len(steps_int) - 2))
        int_captures.append((e, "1.5", len(steps_int) - 1))
    suffix = "_patch" if states else ""
    shots_int = run_shots_batch(editor, f"marcus_intensity{suffix}", marcus, steps_int, skip_render)
    for e, lvl, idx in int_captures:
        save_cropped(shots_int[idx], SHOTS_DIR / "intensity" / f"trey_{e}_{lvl}.jpg", "shoulders")
    emo_raw_dir = RAW_ROOT / "emotions_trey"
    if emo_raw_dir.is_dir():
        emo_shots = index_raw_shots(emo_raw_dir)
        for idx, e in enumerate(EMOTIONS[1:], start=2):
            if (not states or e in states) and idx in emo_shots:
                save_cropped(
                    emo_shots[idx], SHOTS_DIR / "intensity" / f"trey_{e}_1.0.jpg", "shoulders"
                )


def run_marcus_states(editor: Path, marcus: dict, skip_render: bool) -> None:
    steps_states = [
        "hold=1",
        "neutral",
        "listening",   # 2
        "thinking",    # 3
        "listening",   # 4
        "lookaway",    # 5
        "listening",   # 6
        "discomfort=0",    # 7
        "-",               # 8 -> discomfort 0
        "discomfort=0.5",  # 9
        "-",               # 10 -> discomfort 0.5
        "discomfort=1",    # 11
        "-",               # 12 -> discomfort 1
        "discomfort=0",    # 13
        "-",               # 14
        "-",               # 15
        "pain=0",      # 16
        "pain=3",      # 17
        "pain=6",      # 18
        "wince",       # 19
        "pain=10",     # 20
        "pain=0",      # 21
        "-",           # 22
        "neutral",     # 23
        "cry=1",       # 24
        "-",           # 25
        "-",           # 26 -> crying
    ]
    shots_st = run_shots_batch(editor, "marcus_states", marcus, steps_states, skip_render)
    state_map = [
        (2, SHOTS_DIR / "attention" / "trey_listening.jpg"),
        (3, SHOTS_DIR / "attention" / "trey_thinking.jpg"),
        (5, SHOTS_DIR / "attention" / "trey_lookaway.jpg"),
        (8, SHOTS_DIR / "discomfort" / "trey_discomfort_0.jpg"),
        (10, SHOTS_DIR / "discomfort" / "trey_discomfort_0.5.jpg"),
        (12, SHOTS_DIR / "discomfort" / "trey_discomfort_1.jpg"),
        (16, SHOTS_DIR / "pain" / "trey_pain_0.jpg"),
        (17, SHOTS_DIR / "pain" / "trey_pain_3.jpg"),
        (18, SHOTS_DIR / "pain" / "trey_pain_6.jpg"),
        (19, SHOTS_DIR / "reactions" / "trey_wince.jpg"),
        (20, SHOTS_DIR / "pain" / "trey_pain_10.jpg"),
        (26, SHOTS_DIR / "reactions" / "trey_crying.jpg"),
    ]
    for idx, dst in state_map:
        save_cropped(shots_st[idx], dst, "shoulders")

def run_marcus_sign_half(
    editor: Path, marcus: dict, skip_render: bool, states: set[str] | None = None
) -> None:
    target_signs = [s for s in SIGNS if not states or s in states]
    if not target_signs:
        return
    steps_half = ["hold=1", "neutral"] if not states else ["hold=1"]
    half_captures: list[tuple[str, int]] = []
    for sign in target_signs:
        if sign == "sweaty":
            steps_half.extend(["signs=", "-", "sign=sweaty@0.5", "-", "-", "-"])
        else:
            steps_half.extend(["signs=", f"sign={sign}@0.5", "-", "-"])
        half_captures.append((sign, len(steps_half) - 1))
    suffix = "_patch" if states else ""
    shots_half = run_shots_batch(editor, f"marcus_sign_half{suffix}", marcus, steps_half, skip_render)
    for sign, idx in half_captures:
        save_cropped(
            shots_half[idx], SHOTS_DIR / "sign-strengths" / f"trey_{sign}_0.5.jpg", "face"
        )


def run_marcus_combinations(
    editor: Path, marcus: dict, skip_render: bool, states: set[str] | None = None
) -> None:
    combos = [
        (
            "case_look",
            ["signs=flushed+sweaty", "-", "-", "-", "pain=4", "breathing=fast_shallow", "fear@1"],
            SHOTS_DIR / "marcus" / "trey_case_look.jpg",
        ),
        (
            "pain_attack",
            ["pain=0", "signs=", "-", "signs=sweaty+pale", "-", "-", "-", "pain=8", "breathing=fast_shallow", "fear@1.3"],
            SHOTS_DIR / "combinations" / "trey_pain_attack.jpg",
        ),
        (
            "feverish",
            ["pain=0", "signs=", "-", "signs=flushed+sweaty+tired", "-", "-", "-", "discomfort=0.8", "-", "sad@0.6"],
            SHOTS_DIR / "combinations" / "trey_feverish.jpg",
        ),
        (
            "jaundiced_guarded",
            ["discomfort=0", "signs=", "-", "signs=jaundice+red_eyes", "-", "-", "discomfort=0.5", "-", "anger@0.6"],
            SHOTS_DIR / "combinations" / "trey_jaundiced_guarded.jpg",
        ),
        (
            "breakdown",
            ["discomfort=0", "signs=", "-", "cry=1", "sign=red_eyes@0.5", "-", "-", "sad@1.4"],
            SHOTS_DIR / "combinations" / "trey_breakdown.jpg",
        ),
    ]
    selected = [c for c in combos if not states or c[0] in states]
    if not selected:
        return
    steps_combo = ["hold=1"]
    combo_map: list[tuple[int, Path]] = []
    for _, seq, dst in selected:
        steps_combo.extend(seq)
        combo_map.append((len(steps_combo) - 1, dst))
    suffix = "_patch" if states else ""
    shots_combo = run_shots_batch(
        editor, f"marcus_combinations{suffix}", marcus, steps_combo, skip_render
    )
    for idx, dst in combo_map:
        save_cropped(shots_combo[idx], dst, "shoulders")


def run_room(editor: Path, marcus: dict, skip_render: bool) -> None:
    steps = [
        "hold=1",
        "neutral",
        "look=30:-5",
        "-",
        "look=55:-12",
        "-",
        "look=-45:-5",
        "-",
    ]
    shots = run_shots_batch(editor, "room_views", marcus, steps, skip_render)
    room_map = [
        (3, SHOTS_DIR / "room" / "room_look_30_-5.jpg"),
        (5, SHOTS_DIR / "room" / "room_look_55_-12.jpg"),
        (7, SHOTS_DIR / "room" / "room_look_-45_-5.jpg"),
    ]
    for idx, dst in room_map:
        save_cropped(shots[idx], dst, "room", width=ROOM_WIDTH)


def md_img(rel_to_docs: Path, alt: str, width: int = 160) -> str:
    full = DOCS_DIR / rel_to_docs
    if not full.is_file():
        raise FileNotFoundError(f"Missing screenshot referenced in docs: {full}")
    posix = rel_to_docs.as_posix()
    return f'<img src="{posix}" alt="{alt}" width="{width}">'


def render_table(headers: list[str], rows: list[list[str]]) -> list[str]:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return lines


def generate_docs(patients: list[dict]) -> None:
    """Generate docs/patient-states.md deterministically from the captured JPG files."""
    lines: list[str] = [
        "# Virtual Interview Patient — Visual States & MetaHumans",
        "",
        "Reference gallery of every patient model, facial expression, visible clinical sign, reaction, and consultation-room camera angle supported by `unreal/VIPPatient`.",
        "Regenerate all screenshots, Teacher UI neutral portraits, and this page with `python unreal/capture_docs.py`.",
        "",
        "## Marcus Owusu (`case-108`, panic attack) — Default Demo Patient",
        "",
        "Marcus Owusu (`man-03`, MetaHuman preset **Trey**, age 29, male) is the default documentation patient, shown below in his neutral baseline and as students first meet him (`fear`, `pain=4`, `breathing=fast_shallow`, `signs=flushed+sweaty`).",
        "",
    ]

    # Section 1: Marcus Owusu intro table
    lines.extend(
        render_table(
            ["State", "Preview", "Parameters"],
            [
                [
                    "Neutral baseline",
                    md_img(Path("screenshots/emotions/trey_neutral.jpg"), "Marcus Owusu (Trey) neutral", 220),
                    "`neutral`",
                ],
                [
                    "Opening case look (`case-108`)",
                    md_img(Path("screenshots/marcus/trey_case_look.jpg"), "Marcus Owusu (Trey) case-108 opening look", 220),
                    "`fear@1`, `pain=4`, `breathing=fast_shallow`, `signs=flushed+sweaty`",
                ],
            ],
        )
    )

    # Section 2: All 6 patients - emotions
    lines.extend([
        "",
        "## All Patients — Emotions (Strength 1.0)",
        "",
        "Each turn's `emotion` drives both Epic's audio-to-face solver mood and the FACS expression layer across all six MetaHuman presets.",
        "",
    ])
    for chunk in (EMOTIONS[:6], EMOTIONS[6:]):
        headers = ["Patient"] + [f"`{e}`" for e in chunk]
        rows = []
        for p in patients:
            cells = [f"**{p['label']}**<br>{p['gender']}, age {p['age']}<br>`{p['character']}`"]
            for e in chunk:
                cells.append(
                    md_img(Path(f"screenshots/emotions/{p['slug']}_{e}.jpg"), f"{p['label']} {e}", 140)
                )
            rows.append(cells)
        lines.extend(render_table(headers, rows))
        lines.append("")

    # Section 3: All 6 patients - visible signs
    lines.extend([
        "## All Patients — Visible Signs (Full Strength)",
        "",
        "Visible signs adjust skin tone, roughness, sclera tint and irritation veins, lacrimal wetness, and forehead/cheek decals to convey clinical findings at runtime.",
        "",
    ])
    sign_cols = ["neutral"] + SIGNS
    for chunk in (sign_cols[:5], sign_cols[5:]):
        headers = ["Patient"] + [f"`{s}`" for s in chunk]
        rows = []
        for p in patients:
            cells = [f"**{p['label']}**<br>`{p['character']}`"]
            for s in chunk:
                cells.append(
                    md_img(Path(f"screenshots/signs/{p['slug']}_{s}.jpg"), f"{p['label']} {s}", 150)
                )
            rows.append(cells)
        lines.extend(render_table(headers, rows))
        lines.append("")

    # Section 4: Marcus Owusu - emotion intensity
    lines.extend([
        "## Marcus Owusu (Trey) — Emotion Intensity (`0.5`, `1.0`, `1.5`)",
        "",
        "The engine sends an emotion intensity from `0` to `2`. The face compresses it (`x / (1 + 0.6x)`) so everyday turns stay natural and strong values do not turn into grimaces: `0.5` shows at 38 % of the full expression, `1.0` at 63 %, `1.5` at 79 % and `2.0` at 91 %.",
        "",
    ])
    int_rows = []
    for e in EMOTIONS[1:]:
        int_rows.append([
            f"`{e}`",
            md_img(Path("screenshots/emotions/trey_neutral.jpg"), "Marcus Owusu (Trey) neutral", 150),
            md_img(Path(f"screenshots/intensity/trey_{e}_0.5.jpg"), f"Marcus Owusu (Trey) {e} 0.5", 150),
            md_img(Path(f"screenshots/intensity/trey_{e}_1.0.jpg"), f"Marcus Owusu (Trey) {e} 1.0", 150),
            md_img(Path(f"screenshots/intensity/trey_{e}_1.5.jpg"), f"Marcus Owusu (Trey) {e} 1.5", 150),
        ])
    lines.extend(render_table(["Emotion", "Neutral (`0`)", "Strength `0.5`", "Strength `1.0`", "Strength `1.5`"], int_rows))

    # Section 5: Pain & Wince
    lines.extend([
        "",
        "## Marcus Owusu (Trey) — Pain & Wince",
        "",
        "Pain (`0`–`10`) combines Prkachin–Solomon facial action units for the lasting pain baseline with periodic acute winces from level `3` upward.",
        "",
    ])
    lines.extend(
        render_table(
            ["`pain=0`", "`pain=3`", "`pain=6`", "`pain=10`", "`wince` (peak at `pain=6`)"],
            [[
                md_img(Path("screenshots/pain/trey_pain_0.jpg"), "Marcus Owusu (Trey) pain 0", 160),
                md_img(Path("screenshots/pain/trey_pain_3.jpg"), "Marcus Owusu (Trey) pain 3", 160),
                md_img(Path("screenshots/pain/trey_pain_6.jpg"), "Marcus Owusu (Trey) pain 6", 160),
                md_img(Path("screenshots/pain/trey_pain_10.jpg"), "Marcus Owusu (Trey) pain 10", 160),
                md_img(Path("screenshots/reactions/trey_wince.jpg"), "Marcus Owusu (Trey) wince", 160),
            ]],
        )
    )

    # Section 6: Discomfort
    lines.extend([
        "",
        "## Marcus Owusu (Trey) — Discomfort (`0`, `0.5`, `1`)",
        "",
        "Discomfort expresses unease on sensitive topics by pulling gaze down and aside, raising inner brows slightly, and depressing mouth corners.",
        "",
    ])
    lines.extend(
        render_table(
            ["`discomfort=0`", "`discomfort=0.5`", "`discomfort=1`"],
            [[
                md_img(Path("screenshots/discomfort/trey_discomfort_0.jpg"), "Marcus Owusu (Trey) discomfort 0", 180),
                md_img(Path("screenshots/discomfort/trey_discomfort_0.5.jpg"), "Marcus Owusu (Trey) discomfort 0.5", 180),
                md_img(Path("screenshots/discomfort/trey_discomfort_1.jpg"), "Marcus Owusu (Trey) discomfort 1", 180),
            ]],
        )
    )

    # Section 7: Crying & Attention
    lines.extend([
        "",
        "## Marcus Owusu (Trey) — Attention, Look Away & Crying",
        "",
        "Attention states (`listening`, `thinking`) and transient cues (`lookaway`, `cry=1`) show engagement, cognitive pause, gaze aversion, and tearful breakdown.",
        "",
    ])
    lines.extend(
        render_table(
            ["`listening`", "`thinking`", "`lookaway`", "`cry=1`"],
            [[
                md_img(Path("screenshots/attention/trey_listening.jpg"), "Marcus Owusu (Trey) listening", 170),
                md_img(Path("screenshots/attention/trey_thinking.jpg"), "Marcus Owusu (Trey) thinking", 170),
                md_img(Path("screenshots/attention/trey_lookaway.jpg"), "Marcus Owusu (Trey) lookaway", 170),
                md_img(Path("screenshots/reactions/trey_crying.jpg"), "Marcus Owusu (Trey) crying", 170),
            ]],
        )
    )

    # Section 8: Signs at 0.5 vs 1.0
    lines.extend([
        "",
        "## Marcus Owusu (Trey) — Visible Sign Strength (`0.5` vs. `1.0`)",
        "",
        "Every sign accepts a `0`–`1` strength so symptoms can build gradually during a consultation.",
        "",
    ])
    sign_rows = []
    for s in SIGNS:
        sign_rows.append([
            f"`{s}`",
            md_img(Path("screenshots/signs/trey_neutral.jpg"), "Marcus Owusu (Trey) neutral", 160),
            md_img(Path(f"screenshots/sign-strengths/trey_{s}_0.5.jpg"), f"Marcus Owusu (Trey) {s} 0.5", 160),
            md_img(Path(f"screenshots/signs/trey_{s}.jpg"), f"Marcus Owusu (Trey) {s} 1.0", 160),
        ])
    lines.extend(render_table(["Sign", "Neutral (`0`)", "Half (`0.5`)", "Full (`1.0`)"], sign_rows))

    # Section 9: Combinations
    lines.extend([
        "",
        "## Marcus Owusu (Trey) — Clinical Combinations",
        "",
        "Multiple emotions, pain, discomfort, crying, and visible signs layer simultaneously to depict realistic clinical moments.",
        "",
    ])
    lines.extend(
        render_table(
            ["Scenario", "Preview", "Steps"],
            [
                [
                    "Marcus Owusu opening look (`case-108`)",
                    md_img(Path("screenshots/marcus/trey_case_look.jpg"), "Marcus Owusu opening look", 190),
                    "`fear@1`, `pain=4`, `breathing=fast_shallow`, `signs=flushed+sweaty`",
                ],
                [
                    "Pain attack",
                    md_img(Path("screenshots/combinations/trey_pain_attack.jpg"), "Pain attack combination", 190),
                    "`fear@1.3`, `pain=8`, `breathing=fast_shallow`, `signs=sweaty+pale`",
                ],
                [
                    "Feverish and exhausted",
                    md_img(Path("screenshots/combinations/trey_feverish.jpg"), "Feverish combination", 190),
                    "`sad@0.6`, `discomfort=0.8`, `signs=flushed+sweaty+tired`",
                ],
                [
                    "Jaundiced and guarded",
                    md_img(Path("screenshots/combinations/trey_jaundiced_guarded.jpg"), "Jaundiced and guarded combination", 190),
                    "`anger@0.6`, `discomfort=0.5`, `signs=jaundice+red_eyes`",
                ],
                [
                    "Breaks down in tears",
                    md_img(Path("screenshots/combinations/trey_breakdown.jpg"), "Breaks down in tears combination", 190),
                    "`sad@1.4`, `cry=1`, `sign=red_eyes@0.5`",
                ],
            ],
        )
    )

    # Section 10: Breathing note
    lines.extend([
        "",
        "## Breathing Patterns (Live Movement Only)",
        "",
        "Breathing is continuous chest and shoulder animation in `VIPBody.cpp` and is only visible in live video, not in still screenshots.",
        "",
    ])
    lines.extend(
        render_table(
            ["Pattern", "Rate", "Depth", "Shoulder lift"],
            [
                ["`normal`", "14 / min", "1.0", "0.15"],
                ["`fast_shallow`", "28 / min", "0.55", "0.35"],
                ["`laboured`", "24 / min", "1.6", "1.0"],
                ["`slow_deep`", "9 / min", "1.5", "0.2"],
                ["`sobbing` (auto during `cry>=0.5`)", "22 / min", "1.4", "0.7"],
            ],
        )
    )

    # Section 11: Room views
    lines.extend([
        "",
        "## Consultation Room Views",
        "",
        "Turning the camera widens the lens (`65 mm` to `24 mm`) and increases aperture so the doctor can look around the clinic room.",
        "",
    ])
    lines.extend(
        render_table(
            ["`look=30:-5` (Right wall)", "`look=55:-12` (Filing & anatomy)", "`look=-45:-5` (Door & certificates)"],
            [[
                md_img(Path("screenshots/room/room_look_30_-5.jpg"), "Room view look 30:-5", 280),
                md_img(Path("screenshots/room/room_look_55_-12.jpg"), "Room view look 55:-12", 280),
                md_img(Path("screenshots/room/room_look_-45_-5.jpg"), "Room view look -45:-5", 280),
            ]],
        )
    )
    lines.append("")

    DOCS_MD.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {DOCS_MD.relative_to(REPO_ROOT)}")


def report_sizes() -> None:
    total = 0
    count = 0
    for root in (SHOTS_DIR, PORTRAITS_DIR):
        if root.exists():
            for file in root.rglob("*.jpg"):
                total += file.stat().st_size
                count += 1
    print(f"Total generated JPGs: {count} files, {total / (1024 * 1024):.2f} MB")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--only",
        default="emotions,signs,marcus,room,portraits,docs",
        help="Comma-separated groups: emotions,signs,marcus,room,portraits,docs",
    )
    parser.add_argument(
        "--patients",
        default="",
        help="Comma-separated preset names to capture (default: all in patients.json)",
    )
    parser.add_argument(
        "--states",
        default="",
        help="Optional comma-separated state names to re-shoot within a group",
    )
    parser.add_argument(
        "--skip-render",
        action="store_true",
        help="Re-crop from existing Saved/DocShots PNGs and rebuild docs without running Unreal",
    )
    parser.add_argument(
        "--calibrate",
        action="store_true",
        help="Capture one neutral frame for Marcus Owusu (Trey) and print its resolution",
    )
    args = parser.parse_args()

    editor = find_unreal_editor() if not args.skip_render else Path("unused")
    all_patients = load_patients()
    if args.patients:
        wanted = {name.strip().lower() for name in args.patients.split(",") if name.strip()}
        selected_patients = [p for p in all_patients if p["preset"].lower() in wanted]
        if not selected_patients:
            raise RuntimeError(f"No matching patients for --patients={args.patients}")
    else:
        selected_patients = all_patients

    states_filter = (
        {s.strip().lower() for s in args.states.split(",") if s.strip()} if args.states else None
    )
    marcus = next(p for p in all_patients if p["preset"] == "Trey")

    if args.calibrate:
        shots = run_shots_batch(
            editor, "calibrate_trey", marcus, ["hold=1", "neutral"], args.skip_render
        )
        img = Image.open(shots[1])
        print(f"Calibration PNG: {shots[1]} size={img.size}")
        return 0

    groups = {g.strip().lower() for g in args.only.split(",") if g.strip()}
    want_emotions = "emotions" in groups
    want_portraits = "portraits" in groups

    if want_emotions or want_portraits:
        run_emotions(
            editor,
            selected_patients,
            all_patients,
            args.skip_render,
            save_docs=want_emotions,
            save_portraits=want_portraits,
            states=states_filter,
        )
    if "signs" in groups:
        run_signs(editor, selected_patients, args.skip_render, states=states_filter)
    if "marcus" in groups or "marcus_intensity" in groups:
        run_marcus_intensity(editor, marcus, args.skip_render, states=states_filter)
    if "marcus" in groups or "marcus_states" in groups:
        run_marcus_states(editor, marcus, args.skip_render)
    if "marcus" in groups or "marcus_sign_half" in groups:
        run_marcus_sign_half(editor, marcus, args.skip_render, states=states_filter)
    if "marcus" in groups or "marcus_combinations" in groups:
        run_marcus_combinations(editor, marcus, args.skip_render, states=states_filter)
    if "room" in groups:
        run_room(editor, marcus, args.skip_render)
    if "docs" in groups:
        generate_docs(all_patients)

    report_sizes()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
