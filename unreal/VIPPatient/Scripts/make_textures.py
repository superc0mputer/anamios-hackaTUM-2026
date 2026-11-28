"""Draws the doctor's-office decorations as images (our own content, committed in textures/).

Run with any Python that has Pillow: python3 make_textures.py
build_scene.py imports the PNGs; rerun this only to change how they look.
"""
import math
import os
import random
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "textures")
FONT_DIRS = ["/System/Library/Fonts/Supplemental", "/System/Library/Fonts", "C:/Windows/Fonts"]


def font(names, size):
    for folder in FONT_DIRS:
        for name in names:
            path = os.path.join(folder, name)
            if os.path.exists(path):
                return ImageFont.truetype(path, size)
    return ImageFont.load_default()


SERIF = ["Georgia.ttf", "Times New Roman.ttf", "georgia.ttf", "times.ttf"]
SANS = ["Arial.ttf", "Helvetica.ttc", "arial.ttf"]
SANS_BOLD = ["Arial Bold.ttf", "arialbd.ttf", "Arial.ttf"]


def centered(draw, y, text, f, fill, width):
    w = draw.textlength(text, font=f)
    draw.text(((width - w) / 2, y), text, font=f, fill=fill)


def eye_chart():
    w, h = 600, 1000
    img = Image.new("RGB", (w, h), (248, 247, 242))
    d = ImageDraw.Draw(img)
    rows = ["E", "F P", "T O Z", "L P E D", "P E C F D", "E D F C Z P", "F E L O P Z D", "D E F P O T E C"]
    y = 60
    for i, row in enumerate(rows):
        size = int(150 * (0.72 ** i)) + 10
        f = font(SANS_BOLD, size)
        centered(d, y, row, f, (20, 20, 20), w)
        y += size + 22
        d.text((30, y - size // 2 - 10), str(i + 1), font=font(SANS, 18), fill=(150, 30, 30))
    d.line((40, h - 70, w - 40, h - 70), fill=(200, 40, 40), width=3)
    return img


def poster():
    w, h = 700, 1000
    img = Image.new("RGB", (w, h), (236, 244, 247))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, w, 150), fill=(30, 105, 135))
    centered(d, 40, "Healthy Heart", font(SANS_BOLD, 64), (255, 255, 255), w)
    # a simple heart
    cx, cy, s = w // 2, 360, 150
    d.ellipse((cx - s, cy - s // 1.4, cx, cy + s // 3), fill=(205, 60, 70))
    d.ellipse((cx, cy - s // 1.4, cx + s, cy + s // 3), fill=(205, 60, 70))
    d.polygon([(cx - s + 8, cy + 10), (cx + s - 8, cy + 10), (cx, cy + s + 60)], fill=(205, 60, 70))
    d.line([(cx - 120, cy + 20), (cx - 50, cy + 20), (cx - 25, cy - 40), (cx + 5, cy + 70), (cx + 30, cy + 20), (cx + 120, cy + 20)],
           fill=(255, 255, 255), width=8)
    tips = ["Move 30 minutes a day", "Eat more vegetables", "Know your blood pressure", "Do not smoke", "Sleep 7 to 8 hours"]
    y = 600
    for tip in tips:
        d.ellipse((90, y + 8, 114, y + 32), fill=(30, 105, 135))
        d.text((135, y), tip, font=font(SANS, 34), fill=(30, 50, 60))
        y += 70
    return img


def clock_face():
    s = 512
    img = Image.new("RGB", (s, s), (250, 250, 250))
    d = ImageDraw.Draw(img)
    c = s // 2
    d.ellipse((8, 8, s - 8, s - 8), outline=(40, 40, 40), width=14)
    for k in range(60):
        a = 2 * math.pi * k / 60
        r1 = c - 30 if k % 5 == 0 else c - 22
        d.line((c + r1 * math.sin(a), c - r1 * math.cos(a), c + (c - 14) * math.sin(a), c - (c - 14) * math.cos(a)),
               fill=(40, 40, 40), width=8 if k % 5 == 0 else 3)
    f = font(SANS, 44)
    for n in range(1, 13):
        a = 2 * math.pi * n / 12
        tx, ty = c + (c - 80) * math.sin(a), c - (c - 80) * math.cos(a)
        t = str(n)
        d.text((tx - d.textlength(t, font=f) / 2, ty - 26), t, font=f, fill=(30, 30, 30))
    for angle, length, width in ((310, 0.5, 14), (60, 0.72, 9)):  # ten past ten
        a = math.radians(angle)
        d.line((c, c, c + length * c * math.sin(a), c - length * c * math.cos(a)), fill=(25, 25, 25), width=width)
    d.ellipse((c - 14, c - 14, c + 14, c + 14), fill=(180, 40, 40))
    return img


def window_view():
    w, h = 1024, 1024
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):  # sky: pale blue to almost white near the horizon
        t = y / h
        d.line((0, y, w, y), fill=(int(170 + 70 * t), int(200 + 45 * t), int(235 + 15 * t)))
    rng = random.Random(4)
    for _ in range(9):  # distant buildings
        x = rng.randint(-50, w)
        bw, bh = rng.randint(120, 260), rng.randint(150, 420)
        tone = rng.randint(185, 215)
        d.rectangle((x, h - bh, x + bw, h), fill=(tone, tone + 5, tone + 12))
    for _ in range(40):  # trees in front
        x, r = rng.randint(0, w), rng.randint(60, 140)
        y = h - rng.randint(0, 160)
        g = rng.randint(90, 130)
        d.ellipse((x - r, y - r, x + r, y + r), fill=(g - 40, g + 20, g - 50))
    return img.filter(ImageFilter.GaussianBlur(10))


def diploma(title="Doctor of Medicine", seed=1):
    """A framed certificate for the wall beside the door (a made-up faculty, no real institution)."""
    w, h = 700, 500
    img = Image.new("RGB", (w, h), (246, 241, 226))
    d = ImageDraw.Draw(img)
    d.rectangle([18, 18, w - 18, h - 18], outline=(150, 120, 60), width=6)
    d.rectangle([32, 32, w - 32, h - 32], outline=(190, 165, 110), width=2)
    centered(d, 70, "Faculty of Medicine", font(SERIF, 34), (60, 50, 40), w)
    centered(d, 150, "This certifies that the holder has completed", font(SERIF, 22), (90, 80, 70), w)
    centered(d, 185, "the course of study and is awarded the degree of", font(SERIF, 22), (90, 80, 70), w)
    centered(d, 245, title, font(SERIF, 46), (40, 35, 30), w)
    rng = random.Random(seed)
    for x0 in (120, 430):
        pts = [(x0 + i * 9, 400 + rng.randint(-8, 8)) for i in range(17)]
        d.line(pts, fill=(40, 50, 90), width=2)
        d.line([x0 - 10, 420, x0 + 160, 420], fill=(120, 110, 100), width=1)
    d.ellipse([w / 2 - 38, 360, w / 2 + 38, 436], fill=(170, 40, 40))
    return img


def anatomy():
    """A simple anatomy chart: lungs, airways and the heart, drawn with shapes."""
    w, h = 600, 840
    img = Image.new("RGB", (w, h), (250, 250, 247))
    d = ImageDraw.Draw(img)
    centered(d, 30, "The Heart and Lungs", font(SANS_BOLD, 40), (30, 60, 90), w)
    d.rectangle([0, 0, w, 12], fill=(30, 90, 140))
    lung = (226, 140, 140)
    d.ellipse([110, 210, 285, 640], fill=lung, outline=(170, 80, 80), width=4)
    d.ellipse([315, 210, 490, 640], fill=lung, outline=(170, 80, 80), width=4)
    d.rectangle([288, 110, 312, 300], fill=(210, 210, 205), outline=(150, 150, 145), width=2)
    d.line([300, 300, 220, 380], fill=(150, 150, 145), width=14)
    d.line([300, 300, 380, 380], fill=(150, 150, 145), width=14)
    for side in (-1, 1):
        for i in range(5):
            x = 300 + side * (90 + i * 12)
            d.line([300 + side * 80, 380, x, 430 + i * 35], fill=(190, 110, 110), width=4)
    d.ellipse([255, 420, 380, 560], fill=(190, 50, 55), outline=(130, 30, 35), width=4)
    d.polygon([(318, 545), (300, 600), (345, 560)], fill=(190, 50, 55))
    f = font(SANS, 22)
    for y, text in ((690, "1  Trachea"), (720, "2  Bronchi"), (750, "3  Lungs"), (780, "4  Heart")):
        d.text((150, y), text, font=f, fill=(50, 60, 70))
    return img


def hand_hygiene():
    """A hand-washing reminder poster (generic, no organisation's design)."""
    w, h = 560, 800
    img = Image.new("RGB", (w, h), (232, 244, 248))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, 150], fill=(20, 120, 150))
    centered(d, 40, "Clean hands", font(SANS_BOLD, 56), (255, 255, 255), w)
    centered(d, 175, "protect every patient", font(SANS, 30), (20, 80, 100), w)
    steps = ["Wet hands", "Apply soap", "Palm to palm", "Between fingers", "Backs of hands", "Thumbs", "Rinse and dry"]
    f = font(SANS, 26)
    for i, text in enumerate(steps):
        y = 250 + i * 72
        d.ellipse([60, y, 112, y + 52], fill=(20, 120, 150))
        centered_num = str(i + 1)
        tw = d.textlength(centered_num, font=f)
        d.text((86 - tw / 2, y + 10), centered_num, font=f, fill=(255, 255, 255))
        d.text((140, y + 10), text, font=f, fill=(30, 50, 60))
    return img


# ---------------------------------------------------------------- sweat and tears (decals on the face)

def _normal_and_mask(height, mask, strength):
    """A tangent-space normal map (RGB) from a height field, and the mask as a grey image."""
    import numpy as np
    gy, gx = np.gradient(height)
    nx, ny, nz = -gx * strength, gy * strength, np.ones_like(height)  # green up, as Unreal expects
    length = np.sqrt(nx * nx + ny * ny + nz * nz)
    rgb = np.stack([nx / length, ny / length, nz / length], axis=-1) * 0.5 + 0.5
    normal = Image.fromarray((rgb * 255).astype("uint8"), "RGB")
    grey = Image.fromarray((np.clip(mask, 0, 1) * 255).astype("uint8"), "L")
    return normal, grey


def _edge_fade(w, h, power=2.5):
    """1 in the middle, 0 at the borders, so a decal has no visible box edge."""
    import numpy as np
    x = np.linspace(-1, 1, w)[None, :]
    y = np.linspace(-1, 1, h)[:, None]
    return np.clip(1 - (np.abs(x) ** power + np.abs(y) ** power), 0, 1)


def sweat_beads(w=512, h=256, count=420, seed=7):
    """Beads of sweat: many small domes, a few larger ones, fewer towards the edges."""
    import numpy as np
    rng = random.Random(seed)
    height = np.zeros((h, w))
    yy, xx = np.mgrid[0:h, 0:w]
    fade = _edge_fade(w, h)
    placed = 0
    while placed < count:
        cx, cy = rng.uniform(0, w), rng.uniform(0, h)
        if rng.random() > fade[int(cy), int(cx)]:
            continue
        r = rng.choice([1.6, 2.0, 2.4, 2.8, 3.2, 4.0, 5.5]) * (w / 512)
        d2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / (r * r)
        dome = np.sqrt(np.clip(1 - d2, 0, 1))
        height = np.maximum(height, dome * r)
        placed += 1
    mask = np.clip(height * 1.2, 0, 1) * np.clip(fade * 1.6, 0, 1)
    return _normal_and_mask(height, mask, 0.9)


def tear_track(w=128, h=512, seed=3):
    """A wet track running down from the top, thinning out (nearly straight: a winding track with a drop
    at its end read as a scar on the cheek)."""
    import numpy as np
    rng = random.Random(seed)
    height = np.zeros((h, w))
    yy, xx = np.mgrid[0:h, 0:w]
    phase = rng.uniform(0, 6.28)
    for y in range(0, int(h * 0.82)):
        t = y / h
        cx = w * 0.5 + math.sin(t * 4 + phase) * w * 0.015 + t * w * 0.02
        width = (w * 0.05) * (1 - 0.7 * t) + 1.0
        row = np.sqrt(np.clip(1 - ((xx[y] - cx) / width) ** 2, 0, 1)) * width * 0.35
        height[y] = np.maximum(height[y], row)
    top = np.clip(yy / (h * 0.08), 0, 1)  # starts softly at the lower lid
    bottom = np.clip((h * 0.82 - yy) / (h * 0.3), 0, 1)  # and fades out instead of ending in a drop
    mask = np.clip(height * 1.5, 0, 1) * top * bottom
    return _normal_and_mask(height, mask, 0.7)


def soft_spot(size=256):
    """A soft round patch for colour decals (cheeks, nose, lips, under the eyes): 1 in the middle, 0 at the edge."""
    import numpy as np
    yy, xx = np.mgrid[0:size, 0:size]
    r = np.hypot((xx - size / 2 + 0.5) / (size / 2), (yy - size / 2 + 0.5) / (size / 2))
    mask = np.clip(1 - r, 0, 1) ** 1.6
    return Image.fromarray((mask / mask.max() * 255).astype("uint8"), "L")


def eye_ring(size=256):
    """Round the eye: strongest on the lid margins, weaker over the eye itself (so the iris keeps its colour)."""
    import numpy as np
    yy, xx = np.mgrid[0:size, 0:size]
    r = np.hypot((xx - size / 2 + 0.5) / (size / 2), (yy - size / 2 + 0.5) / (size / 2))
    ring = np.exp(-((r - 0.42) / 0.2) ** 2)
    centre = 0.35 * np.clip(1 - r / 0.42, 0, 1)
    mask = np.maximum(ring, centre) * np.clip((1 - r) / 0.25, 0, 1)
    return Image.fromarray((mask / mask.max() * 255).astype("uint8"), "L")


def main():
    os.makedirs(OUT, exist_ok=True)
    sweat_normal, sweat_mask = sweat_beads()
    tear_normal, tear_mask = tear_track()
    images = {
        "T_EyeChart": eye_chart(),
        "T_Poster": poster(),
        "T_Clock": clock_face(),
        "T_WindowView": window_view(),
        "T_Diploma": diploma(),
        "T_Diploma2": diploma("Specialist in General Practice", seed=2),
        "T_Anatomy": anatomy(),
        "T_HandHygiene": hand_hygiene(),
        "T_SweatNormal": sweat_normal,
        "T_SweatMask": sweat_mask,
        "T_TearNormal": tear_normal,
        "T_TearMask": tear_mask,
        "T_SoftSpot": soft_spot(),
        "T_EyeRing": eye_ring(),
    }
    wanted = set(sys.argv[1:])  # python3 make_textures.py T_SoftSpot: only these (the others stay as committed)
    if wanted:
        images = {name: image for name, image in images.items() if name in wanted}
    for name, image in images.items():
        image.save(os.path.join(OUT, name + ".png"), optimize=True)
        print("wrote", name)


if __name__ == "__main__":
    main()
