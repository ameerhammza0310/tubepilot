"""Thumbnails: a background (an AI image or the best frame of the video) + big bold text.

The look is set per channel ("thumbnail style": a description in plain words, text position, text
colour, and whether to use AI images) and can be changed per video with an idea ("a burning dollar
bill on a dark table"). Every version is kept in thumbs/, so the owner can switch back to any of them;
the background of each version is kept too, so changing only the words never redraws the picture.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
import textwrap
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageStat

from .config import FONT_DIR, hex_to_rgb
from .media_tools import probe_duration

log = logging.getLogger(__name__)
SIZE = (1280, 720)
LAYOUTS = ("left", "right", "center", "bottom", "none")
SOURCES = ("auto", "ai", "footage")
MAX_VERSIONS = 30


# ------------------------------------------------------------------ backgrounds
def _frame(video: Path, t: float) -> Image.Image | None:
    p = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"],
        capture_output=True,
    )
    if p.returncode or not p.stdout:
        return None
    return Image.open(BytesIO(p.stdout)).convert("RGB")


def _score(img: Image.Image) -> float:
    """Prefer colorful, contrasty, not-too-dark frames."""
    small = img.resize((160, 90))
    sat = ImageStat.Stat(small.convert("HSV")).mean[1]
    st = ImageStat.Stat(small.convert("L"))
    contrast, bright = st.stddev[0], st.mean[0]
    return sat * 0.6 + contrast * 1.2 - abs(bright - 120) * 0.5


def frame_background(video: Path, samples: int = 12, skip: int = 0) -> Image.Image:
    """The most striking frame of the video (skip=n picks the n-th best, for 'try another frame')."""
    dur = probe_duration(video)
    frames = [f for f in (_frame(video, dur * (i + 0.5) / samples) for i in range(samples)) if f]
    if not frames:
        return Image.new("RGB", SIZE, (20, 16, 18))
    ranked = sorted(frames, key=_score, reverse=True)
    return ranked[skip % len(ranked)].resize(SIZE, Image.LANCZOS)


# ------------------------------------------------------------------ text on top
def _font(size: int) -> ImageFont.FreeTypeFont:
    for p in (FONT_DIR / "Anton-Regular.ttf", Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")):
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default(size)


def _shade(layout: str) -> Image.Image:
    """Darkening mask behind the text, so it is readable on any picture."""
    w, h = SIZE
    m = Image.new("L", SIZE, 0)
    d = ImageDraw.Draw(m)
    if layout in ("left", "right"):
        for x in range(w):
            k = max(0.0, 1 - x / (w * 0.75))
            d.line([(x if layout == "left" else w - 1 - x, 0), (x if layout == "left" else w - 1 - x, h)], fill=int(215 * k))
    elif layout == "bottom":
        for y in range(h):
            d.line([(0, h - 1 - y), (w, h - 1 - y)], fill=int(225 * max(0.0, 1 - y / (h * 0.62))))
    elif layout == "center":
        for y in range(h):
            k = 1 - abs(y - h / 2) / (h / 2)
            d.line([(0, y), (w, y)], fill=int(150 * k ** 0.8))
    return m


def compose(base: Image.Image, text: str, accent: str = "#FFD400", layout: str = "left", text_color: str = "#FFFFFF") -> Image.Image:
    layout = layout if layout in LAYOUTS else "left"
    img = base.convert("RGB").resize(SIZE, Image.LANCZOS)
    img = ImageEnhance.Contrast(ImageEnhance.Color(img).enhance(1.25)).enhance(1.1)
    words = (text or "").upper().strip()
    if layout == "none" or not words:
        return img
    img = Image.composite(Image.new("RGB", SIZE, (8, 6, 8)), img, _shade(layout))
    acc, main = hex_to_rgb(accent), hex_to_rgb(text_color or "#FFFFFF")
    draw = ImageDraw.Draw(img)
    wide = layout in ("center", "bottom")
    max_w = SIZE[0] * (0.86 if wide else 0.6)
    lines = textwrap.wrap(words, width=max(8, len(words) // (1 if wide and len(words) < 16 else 2) + 1))[:3]
    size = 190 if len(lines) <= 2 else 150
    font = _font(size)
    while any(draw.textlength(l, font=font) > max_w for l in lines) and size > 64:
        size -= 8
        font = _font(size)
    # real glyph bounds (the font has space above capitals), so the block sits where it should
    top = font.getbbox("H")[1]
    bottom = (len(lines) - 1) * size * 1.02 + font.getbbox("HG")[3]
    visible = bottom - top
    y = (SIZE[1] - 64 - bottom) if layout == "bottom" else (SIZE[1] - visible) / 2 - top + 20

    def x_for(line: str) -> float:
        tw = draw.textlength(line, font=font)
        return {"left": 64, "right": SIZE[0] - 64 - tw}.get(layout, (SIZE[0] - tw) / 2)

    bar_x = {"left": 64, "right": SIZE[0] - 64 - 120}.get(layout, (SIZE[0] - 120) / 2)
    draw.rectangle([bar_x, y + top - 52, bar_x + 120, y + top - 38], fill=acc)
    for i, line in enumerate(lines):
        color = acc if i == len(lines) - 1 and len(lines) > 1 else main
        x = x_for(line)
        shadow = Image.new("RGBA", SIZE, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).text((x + 6, y + 8), line, font=font, fill=(0, 0, 0, 200))
        blur = shadow.filter(ImageFilter.GaussianBlur(6))
        img.paste(blur, (0, 0), blur)
        draw = ImageDraw.Draw(img)
        draw.text((x, y), line, font=font, fill=color, stroke_width=max(3, size // 28), stroke_fill=(0, 0, 0))
        y += size * 1.02
    return img


def make_thumbnail(video: Path, text: str, out: Path, accent: str = "#FFD400", samples: int = 12,
                   layout: str = "left", text_color: str = "#FFFFFF") -> Path:
    """Simple version: best video frame + text (used when nothing else is set up)."""
    img = compose(frame_background(video, samples), text, accent, layout, text_color)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "JPEG", quality=92)
    return out


# ------------------------------------------------------------------ AI picture prompt
SPACE = {"left": "Keep the LEFT 45% of the frame dark and simple (empty space for big text); put the subject on the right.",
         "right": "Keep the RIGHT 45% of the frame dark and simple (empty space for big text); put the subject on the left.",
         "bottom": "Keep the bottom third darker and simple (space for big text); subject in the upper part.",
         "center": "Subject can be centred; keep the middle band calm enough for big text over it.",
         "none": "Use the whole frame for the subject."}


def picture_prompt(llm, topic: str, title: str, text: str, style: str, idea: str, layout: str, niche: str) -> str:
    """An image-generator prompt for the thumbnail background. Uses the AI writer when available."""
    base_rules = ("YouTube thumbnail background, 16:9, ultra sharp, cinematic lighting, bold saturated colours, strong "
                  "contrast, one clear focal subject, no text, no letters, no words, no logos, no watermarks, "
                  "no real or famous people.")
    if llm is not None:
        try:
            out = llm.complete_json(f"""Write ONE prompt for an AI image generator that creates the BACKGROUND picture of a YouTube
thumbnail (big text is added on top later by another tool, so the picture itself must contain NO text).

VIDEO TOPIC: {topic}
VIDEO TITLE: {title}
THUMBNAIL TEXT (added later, do not draw it): {text}
CHANNEL NICHE: {niche}
CHANNEL THUMBNAIL STYLE (follow it): {style or "(none given: dramatic, simple, high-contrast)"}
IDEA FOR THIS THUMBNAIL (follow it closely if given): {idea or "(none: invent the most click-worthy honest visual)"}
LAYOUT: {SPACE.get(layout, SPACE["left"])}

Rules: one striking, instantly readable concrete visual that creates curiosity about the topic (objects, places,
symbols, dramatic situations; faces only of anonymous fictional people with strong emotion). Describe subject,
setting, camera angle, lighting and colours in 40-80 words. Always end with: {base_rules}

Reply with JSON only: {{"prompt": "..."}}""", temperature=0.9)
            p = str(out.get("prompt", "")).strip() if isinstance(out, dict) else ""
            if len(p) > 20:
                return p[:1500]
        except Exception as e:  # noqa: BLE001 - fall back to a template prompt
            log.warning("Thumbnail prompt from the AI failed: %s", e)
    subject = idea or topic
    return f"{subject}. {style + '. ' if style else ''}{SPACE.get(layout, SPACE['left'])} {base_rules}"[:1500]


# ------------------------------------------------------------------ versions
def _versions_dir(d: Path) -> Path:
    v = d / "thumbs"
    v.mkdir(exist_ok=True)
    return v


def design(d: Path, settings, ch, text: str, *, idea: str = "", source: str | None = None, layout: str | None = None,
           text_color: str | None = None, new_picture: bool = True, from_version: int | None = None,
           video: Path | None = None, llm=None, topic: str = "", title: str = "") -> dict:
    """Make a thumbnail version for project folder `d`, make it the current thumbnail, and return its record.

    new_picture=False reuses the background of version `from_version` (default: the current one), so
    changing only the words or the layout is instant and keeps the same picture.
    """
    from . import imagegen
    from .pipeline import Project

    pr = Project(d)
    versions = pr.data.setdefault("thumbs", [])
    layout = layout if layout in LAYOUTS else (ch.thumb_layout if ch.thumb_layout in LAYOUTS else "left")
    source = source if source in SOURCES else (ch.thumb_source if ch.thumb_source in SOURCES else "auto")
    text_color = text_color or ch.thumb_text_color or "#FFFFFF"
    vdir = _versions_dir(d)
    n = (max((v["n"] for v in versions), default=0)) + 1
    rec = {"n": n, "file": f"thumbs/t_{n}.jpg", "text": (text or "").upper().strip(), "layout": layout,
           "text_color": text_color, "idea": idea.strip()[:400], "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    bg = None
    if not new_picture and versions:
        cur = next((v for v in versions if v["n"] == (from_version or pr.data.get("thumb_current"))), versions[-1])
        f = d / cur.get("bg", "")
        if cur.get("bg") and f.exists():
            bg = Image.open(f).convert("RGB")
            rec.update(source=cur.get("source"), provider=cur.get("provider"), prompt=cur.get("prompt", ""), bg=cur["bg"])
    if bg is None:
        note = ""
        if source in ("auto", "ai") and imagegen.available(settings):
            prompt = picture_prompt(llm, topic, title, text, ch.thumb_style, idea, layout, ch.niche)
            try:
                bg, provider = imagegen.generate(settings, prompt, SIZE)
                rec.update(source="ai", provider=provider, prompt=prompt)
            except imagegen.ImageGenError as e:
                if source == "ai":
                    raise ValueError(f"The AI picture could not be made: {e}") from None
                note = f"AI picture failed, used a video frame instead ({str(e)[:160]})"
        elif source == "ai":
            raise ValueError("AI pictures are not set up: add Cloudflare keys in Settings, or set the AI image service to auto")
        if bg is None:
            if not video or not video.exists():
                raise ValueError("the video is not edited yet, so there is no frame to use")
            used = sum(1 for v in versions if v.get("source") == "footage")
            bg = frame_background(video, skip=used)
            rec.update(source="footage", provider="", prompt="")
        if note:
            rec["note"] = note
        rec["bg"] = f"thumbs/bg_{n}.jpg"
        bg.resize(SIZE, Image.LANCZOS).save(d / rec["bg"], "JPEG", quality=90)

    img = compose(bg, rec["text"], ch.accent_color, layout, text_color)
    img.save(d / rec["file"], "JPEG", quality=92)
    shutil.copyfile(d / rec["file"], d / "thumbnail.jpg")
    versions.append(rec)
    # keep the folder small: forget the oldest versions (and their files)
    while len(versions) > MAX_VERSIONS:
        old = versions.pop(0)
        for k in ("file", "bg"):
            if old.get(k) and not any(v.get(k) == old[k] for v in versions):
                (d / old[k]).unlink(missing_ok=True)
    pr.data["thumb_current"] = n
    pr.data.setdefault("outputs", {})["thumbnail"] = "thumbnail.jpg"
    pr.save()
    return rec


def use_version(d: Path, n: int) -> dict:
    from .pipeline import Project

    pr = Project(d)
    rec = next((v for v in pr.data.get("thumbs", []) if v["n"] == n), None)
    if not rec or not (d / rec["file"]).exists():
        raise ValueError("That thumbnail version no longer exists")
    shutil.copyfile(d / rec["file"], d / "thumbnail.jpg")
    pr.data["thumb_current"] = n
    pr.data.setdefault("outputs", {})["thumbnail"] = "thumbnail.jpg"
    pr.save()
    return rec


def clean_video(d: Path) -> Path | None:
    """The edited long video without burned-in captions (best for frames), else the final video."""
    clean = sorted((d / "work" / "long").glob("video_h_*.mp4"))
    if clean:
        return clean[0]
    v = d / "video.mp4"
    return v if v.exists() else None


def remake(d: Path, settings, ch, *, text: str | None = None, idea: str = "", source: str | None = None,
           layout: str | None = None, text_color: str | None = None, new_picture: bool = True,
           from_version: int | None = None, use_ai_writer: bool = True) -> dict:
    """design() with everything read from the project: topic, title, thumbnail text, the edited video."""
    import json

    from .pipeline import Project

    data = Project(d).data
    script = {}
    if (d / "script.json").exists():
        script = json.loads((d / "script.json").read_text(encoding="utf-8"))
    if text is None:
        cur = next((v for v in data.get("thumbs", []) if v["n"] == data.get("thumb_current")), None)
        text = cur["text"] if cur else script.get("thumbnail_text", "")
    llm = None
    if use_ai_writer and (new_picture or not data.get("thumbs")):
        try:
            from .llm import get_llm

            llm = get_llm(settings)
            if getattr(llm, "name", "") == "offline":
                llm = None
        except Exception:  # noqa: BLE001 - the template prompt is used instead
            llm = None
    return design(d, settings, ch, text or "", idea=idea, source=source, layout=layout, text_color=text_color,
                  new_picture=new_picture, from_version=from_version, video=clean_video(d), llm=llm,
                  topic=data.get("topic", script.get("topic", "")), title=data.get("title", script.get("title", "")))
