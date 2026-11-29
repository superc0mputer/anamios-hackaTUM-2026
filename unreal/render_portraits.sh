#!/usr/bin/env bash
# Renders a portrait of every patient in Scripts/patients.json for the teacher UI, one per
# starting mood, so teachers see the MetaHuman the student will meet.
#   unreal/render_portraits.sh            all patients
#   unreal/render_portraits.sh man-02     only these characters
# Output: teacher-ui/static/patients/<character>/<mood>.jpg and index.json (committed to the
# repo; Epic's MetaHuman assets under Content/ remain untracked). Needs a built project
# (unreal/build.sh) and Pillow. On Windows (or for docs screenshots), see unreal/capture_docs.py.
# Opens one game window per patient for about a minute; do not run another Unreal process meanwhile.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
project_dir="$here/VIPPatient"
out="$here/../teacher-ui/static/patients"
UE_ROOT="${UE_ROOT:-/Users/Shared/Epic Games/UE_5.8}"
editor="$UE_ROOT/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor"
moods=(neutral happy sad fear disgust anger surprise)

[ -x "$editor" ] || { echo "ERROR: no Unreal editor at $editor (set UE_ROOT)" >&2; exit 1; }
python3 -c "import PIL" 2>/dev/null || { echo "ERROR: needs Pillow (python3 -m pip install pillow)" >&2; exit 1; }
if pgrep -f "UnrealEditor.*VIPPatient" >/dev/null; then
  echo "ERROR: another VIPPatient Unreal process is running; close it first" >&2
  exit 1
fi

steps="neutral"
for mood in "${moods[@]:1}"; do steps="$steps,$mood@1"; done
work="$project_dir/Saved/Portraits"
mkdir -p "$out" "$work"

patients=$(python3 -c '
import json, sys
wanted = set(sys.argv[2:])
for p in json.load(open(sys.argv[1]))["patients"]:
    if not wanted or p["character"] in wanted:
        print(p["character"], p["gender"], p["age"])
' "$project_dir/Scripts/patients.json" "$@")

while read -r character gender age; do
  [ -n "$character" ] || continue
  echo "== $character ($gender, $age)"
  rm -rf "${work:?}/$character"
  log="$work/$character.log"
  "$editor" "$project_dir/VIPPatient.uproject" -game -windowed -resx=1280 -resy=720 \
    -VIPGender="$gender" -VIPAge="$age" -VIPShots="$steps" -VIPShotDir="$work/$character" \
    -stdout -FullStdOutLogOutput > "$log" 2>&1 || true
  grep -q "VIP: SHOTS DONE" "$log" || { echo "ERROR: no shots for $character, see $log" >&2; exit 1; }
  python3 - "$work/$character" "$out/$character" "${moods[@]}" <<'EOF'
import glob, os, sys
from PIL import Image
src, dst, moods = sys.argv[1], sys.argv[2], sys.argv[3:]
os.makedirs(dst, exist_ok=True)
shots = sorted(glob.glob(os.path.join(src, "*.png")))
assert len(shots) == len(moods), (len(shots), moods)
for mood, shot in zip(moods, shots):
    image = Image.open(shot).convert("RGB")
    w, h = image.size
    # The camera follows the head, so the face sits in the upper middle: crop a 4:5 portrait.
    ch = round(h * 0.97)
    cw = round(ch * 4 / 5)
    left, top = (w - cw) // 2, round(h * 0.03)
    image.crop((left, top, left + cw, top + ch)).resize((480, 600), Image.LANCZOS).save(
        os.path.join(dst, mood + ".jpg"), quality=86, optimize=True, progressive=True)
print("  wrote", len(moods), "portraits to", dst)
EOF
done <<< "$patients"

# What the UI needs to pick the same patient as Unreal (VIPPatients::Choose).
python3 - "$project_dir/Scripts/patients.json" "$out" "${moods[@]}" <<'EOF'
import json, os, sys
source, out, moods = sys.argv[1], sys.argv[2], sys.argv[3:]
data = json.load(open(source))
patients = []
for p in data["patients"]:
    folder = os.path.join(out, p["character"])
    rendered = [m for m in moods if os.path.exists(os.path.join(folder, m + ".jpg"))]
    patients.append({"character": p["character"], "gender": p["gender"], "age": p["age"], "moods": rendered})
json.dump({"age_tolerance": 15, "patients": patients}, open(os.path.join(out, "index.json"), "w"), indent=2)
print("index:", os.path.join(out, "index.json"))
EOF
