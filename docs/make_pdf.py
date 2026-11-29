"""Build docs/Anamios.pdf from the README and the docs pages.

    python3 docs/make_pdf.py

Needs the Python package `markdown` and Google Chrome (used headless to print the page).
Placeholders in HTML comments (screenshots or videos still to add) are left out.
Links between pages point to the GitHub repository, images are embedded from docs/.
"""
from __future__ import annotations

import base64
import mimetypes
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/superc0mputer/anamios-hackaTUM-2026"
PAGES = [
    "README.md",
    "docs/student.md",
    "docs/teacher.md",
    "docs/patient-mind.md",
    "docs/voice.md",
    "docs/face.md",
    "docs/cases.md",
    "docs/how-it-works.md",
    "docs/ai-on-campus.md",
]
OUT = ROOT / "docs" / "Anamios.pdf"
CHROME = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    shutil.which("google-chrome") or "",
    shutil.which("chromium") or "",
]

CSS = """
@page { size: A4; margin: 16mm 15mm; }
body { font: 10.5pt/1.5 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; color: #1c2733; }
h1 { font-size: 22pt; color: #16335e; margin: 0 0 8pt; }
h2 { font-size: 14pt; color: #16335e; margin: 18pt 0 6pt; break-after: avoid; }
h3 { font-size: 12pt; margin: 14pt 0 4pt; break-after: avoid; }
section { break-before: page; }
section:first-child { break-before: auto; }
p, li { orphans: 3; widows: 3; }
a { color: #1d6fa8; text-decoration: none; }
img { max-width: 100%; height: auto; border-radius: 6px; }
p > img:only-child, section > img { display: block; margin: 8pt auto; }
table { border-collapse: collapse; width: 100%; margin: 8pt 0; font-size: 9.5pt; break-inside: auto; }
tr { break-inside: avoid; }
th, td { border: 1px solid #d5dde6; padding: 4pt 6pt; vertical-align: top; text-align: left; }
th { background: #eef3f8; }
td img { border-radius: 4px; }
code { font: 9pt Menlo, Consolas, monospace; background: #f1f4f7; padding: 0 3pt; border-radius: 3px; }
pre code { background: none; padding: 0; }
.mermaid { text-align: center; margin: 10pt 0; }
.mermaid svg { max-height: 150mm; width: auto !important; max-width: 100%; }
hr { display: none; }
.cover { text-align: center; padding-top: 60mm; }
.cover img { width: 45mm; border-radius: 10mm; }
.cover h1 { font-size: 30pt; margin-top: 10mm; }
.cover p { font-size: 13pt; color: #44515e; }
"""


def embed(src: str, page: Path) -> str:
    if src.startswith(("http://", "https://", "data:")):
        return src
    path = (page.parent / src).resolve()
    if not path.is_file():
        return src
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def fix_link(href: str, page: Path) -> str:
    if href.startswith(("http://", "https://", "mailto:", "#")):
        return href
    path, _, anchor = href.partition("#")
    target = (page.parent / path).resolve()
    rel = target.relative_to(ROOT).as_posix()
    kind = "tree" if target.is_dir() else "blob"
    url = f"{REPO}/{kind}/main/{rel}"
    return url + (f"#{anchor}" if anchor else "")


def page_html(rel: str) -> str:
    page = ROOT / rel
    text = page.read_text(encoding="utf-8")
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)                      # placeholders
    text = re.sub(r"^\[← Back to the overview\].*$", "", text, flags=re.M)   # page navigation
    text = re.sub(r"^Next: .*$", "", text, flags=re.M)
    text = re.sub(r"^\[← Back to the overview\]\(.*?\)\s*·.*$", "", text, flags=re.M)
    if rel == "README.md":                                                   # cover page instead of the header
        text = re.sub(r"\A.*?^---\s*$", "", text, count=1, flags=re.S | re.M)
        text = re.sub(r"^## For developers.*\Z", "", text, flags=re.S | re.M)
        text = re.sub(r"^.*Everything as one PDF.*\n", "", text, flags=re.M)
    text = re.sub(r"```mermaid\n(.*?)```", lambda m: '<div class="mermaid">\n' + m.group(1).replace('flowchart LR', 'flowchart TB') + '</div>', text, flags=re.S)
    html = markdown.markdown(text, extensions=["tables", "attr_list", "md_in_html", "sane_lists"])
    html = re.sub(r'src="([^"]+)"', lambda m: f'src="{embed(m.group(1), page)}"', html)
    html = re.sub(r'href="([^"]+)"', lambda m: f'href="{fix_link(m.group(1), page)}"', html)
    return f"<section>{html}</section>"


def main() -> int:
    chrome = next((c for c in CHROME if c and Path(c).exists()), None)
    if not chrome:
        print("Google Chrome not found", file=sys.stderr)
        return 1
    logo = embed("teacher-ui/static/assets/logo.png", ROOT / "README.md")
    cover = (
        f'<section class="cover"><img src="{logo}" alt=""><h1>Anamios</h1>'
        "<p><b>Virtual Interview Patient</b></p>"
        "<p>A patient you can talk to, any time, who answers like a real person.</p>"
        '<p>HackaTUM 2026 · Avelios challenge · Reply challenge "AI on Campus"</p>'
        f'<p><a href="{REPO}">{REPO.removeprefix("https://")}</a></p></section>'
    )
    body = cover + "".join(page_html(p) for p in PAGES)
    doc = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Anamios</title>'
        f"<style>{CSS}</style>"
        '<script src="https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js"></script>'
        "<script>mermaid.initialize({startOnLoad:true, theme:'neutral'});</script>"
        f"</head><body>{body}</body></html>"
    )
    with tempfile.TemporaryDirectory() as tmp:
        html = Path(tmp) / "anamios.html"
        html.write_text(doc, encoding="utf-8")
        subprocess.run(
            [chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
             "--virtual-time-budget=15000", f"--print-to-pdf={OUT}", html.as_uri()],
            check=True, capture_output=True,
        )
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
