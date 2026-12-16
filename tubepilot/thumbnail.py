"""Thumbnail: the most striking frame of the video + big bold text + accent bar."""
from __future__ import annotations

import logging
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageStat

from .config import FONT_DIR, hex_to_rgb
from .media_tools import probe_duration

log = logging.getLogger(__name__)
SIZE = (1280, 720)


def _frame(video: Path, t: float) -> Image.Image | None:
    p = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"],
        capture_output=True,
    )
    if p.returncode or not p.stdout:
        return None
    from io import BytesIO

    return Image.open(BytesIO(p.stdout)).convert("RGB")


def _score(img: Image.Image) -> float:
    """Prefer colorful, contrasty, not-too-dark frames."""
    small = img.resize((160, 90))
    hsv = small.convert("HSV")
    sat = ImageStat.Stat(hsv).mean[1]
    gray = small.convert("L")
    st = ImageStat.Stat(gray)
    contrast, bright = st.stddev[0], st.mean[0]
    return sat * 0.6 + contrast * 1.2 - abs(bright - 120) * 0.5


def _font(size: int) -> ImageFont.FreeTypeFont:
    for p in (FONT_DIR / "Anton-Regular.ttf", Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")):
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default(size)


def make_thumbnail(video: Path, text: str, out: Path, accent: str = "#FFD400", samples: int = 12) -> Path:
    dur = probe_duration(video)
    frames = [f for f in (_frame(video, dur * (i + 0.5) / samples) for i in range(samples)) if f]
    base = max(frames, key=_score) if frames else Image.new("RGB", SIZE, (20, 16, 18))
    img = base.resize(SIZE, Image.LANCZOS)
    img = ImageEnhance.Contrast(ImageEnhance.Color(img).enhance(1.35)).enhance(1.15)

    # Dark gradient on the left so the text pops.
    shade = Image.new("L", SIZE, 0)
    d = ImageDraw.Draw(shade)
    for x in range(SIZE[0]):
        d.line([(x, 0), (x, SIZE[1])], fill=int(215 * max(0.0, 1 - x / (SIZE[0] * 0.75))))
    img = Image.composite(Image.new("RGB", SIZE, (8, 6, 8)), img, shade)

    draw = ImageDraw.Draw(img)
    acc = hex_to_rgb(accent)
    words = (text or "").upper().strip() or "WATCH THIS"
    lines = textwrap.wrap(words, width=max(8, len(words) // 2 + 1))[:3]
    size = 190 if len(lines) <= 2 else 150
    font = _font(size)
    while any(draw.textlength(l, font=font) > SIZE[0] * 0.62 for l in lines) and size > 70:
        size -= 8
        font = _font(size)
    y = (SIZE[1] - len(lines) * size * 1.02) / 2
    x = 64
    draw.rectangle([x, y - 34, x + 120, y - 20], fill=acc)
    for i, line in enumerate(lines):
        color = acc if i == len(lines) - 1 and len(lines) > 1 else (255, 255, 255)
        # soft shadow
        shadow = Image.new("RGBA", SIZE, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).text((x + 6, y + 8), line, font=font, fill=(0, 0, 0, 200))
        img.paste(shadow.filter(ImageFilter.GaussianBlur(6)), (0, 0), shadow.filter(ImageFilter.GaussianBlur(6)))
        draw = ImageDraw.Draw(img)
        draw.text((x, y), line, font=font, fill=color, stroke_width=max(3, size // 28), stroke_fill=(0, 0, 0))
        y += size * 1.02
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "JPEG", quality=92)
    return out
