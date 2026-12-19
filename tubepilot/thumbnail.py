"""Thumbnails: a background (an AI image or the best frame of the video) + big bold text.

The look is set per channel ("thumbnail style": a description in plain words, text position, text
colour, and whether to use AI images) and can be changed per video with an idea ("a burning dollar
bill on a dark table"). Every version is kept in thumbs/, so the owner can switch back to any of them;
the background of each version is kept too, so changing only the words never redraws the picture.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageStat

from .config import FONT_DIR, hex_to_rgb
from .media_tools import probe_duration

log = logging.getLogger(__name__)
SIZE = (1280, 720)
LAYOUTS = ("top-left", "top", "top-right", "left", "center", "right", "bottom-left", "bottom", "bottom-right", "none")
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


PICTURE_SHOTS = ("icons", "flow", "mindmap", "cycle", "compare", "bars", "trend", "timeline")


def _picture_moments(video: Path, samples: int) -> list[float]:
    """For an animated video: moments when a picture (not a title or a quote) is fully on screen,
    so the thumbnail's words never sit on top of other words."""
    import json

    clock = video.with_name(video.name.replace("video_", "clock_", 1)).with_suffix(".json")
    try:
        shots = json.loads(clock.read_text()).get("shots", [])
    except (OSError, ValueError):
        return []
    out = []
    for sh in shots:
        if sh.get("shape") in PICTURE_SHOTS:
            t = max(sh.get("times") or [sh["start"]]) + 1.0
            if t < sh["end"] - 0.3:
                out.append(t)
    step = max(1, len(out) // samples)
    return out[::step][:samples]


def frame_background(video: Path, samples: int = 12, skip: int = 0) -> Image.Image:
    """The most striking frame of the video (skip=n picks the n-th best, for 'try another frame')."""
    dur = probe_duration(video)
    moments = _picture_moments(video, samples) or [dur * (i + 0.5) / samples for i in range(samples)]
    frames = [f for f in (_frame(video, t) for t in moments) if f]
    if not frames:
        return Image.new("RGB", SIZE, (20, 16, 18))
    ranked = sorted(frames, key=_score, reverse=True)
    return ranked[skip % len(ranked)].resize(SIZE, Image.LANCZOS)


# ------------------------------------------------------------------ text on top
POSITIONS = ("top-left", "top", "top-right", "left", "center", "right", "bottom-left", "bottom", "bottom-right", "none")
FONTS = {"anton": [FONT_DIR / "Anton-Regular.ttf"],
         "poppins": [FONT_DIR / "Poppins-Bold.ttf"],
         "serif": [Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"), FONT_DIR / "Poppins-Bold.ttf"]}
EFFECTS = ("outline", "box", "glow", "shadow", "plain")
SIZES = {"auto": 210, "small": 96, "medium": 140, "large": 210}
DEFAULT_LOOK = {"position": "left", "font": "anton", "effect": "outline", "size": "auto", "case": "upper",
                "text_color": "#FFFFFF", "accent_color": "#FFD400", "box_color": "#111111", "tilt": 0, "bar": True}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def normalize_look(look: dict | None, base: dict | None = None) -> dict:
    """A complete, safe look: unknown keys dropped, bad values replaced by the base/default ones."""
    out = dict(DEFAULT_LOOK)
    for src in (base or {}, look or {}):
        if not isinstance(src, dict):
            continue
        for k, v in src.items():
            if k == "position" and v in POSITIONS:
                out[k] = v
            elif k == "font" and v in FONTS:
                out[k] = v
            elif k == "effect" and v in EFFECTS:
                out[k] = v
            elif k == "size" and v in SIZES:
                out[k] = v
            elif k == "case" and v in ("upper", "normal"):
                out[k] = v
            elif k in ("text_color", "accent_color", "box_color") and isinstance(v, str) and _HEX.match(v):
                out[k] = v.upper()
            elif k == "tilt":
                try:
                    out[k] = max(-8, min(8, int(float(v))))
                except (TypeError, ValueError):
                    pass
            elif k == "bar":
                out[k] = bool(v)
    return out


def channel_look(ch) -> dict:
    """The channel's default text look (older channels only have a position and a text colour)."""
    base = {"position": ch.thumb_layout if ch.thumb_layout in POSITIONS else "left",
            "text_color": ch.thumb_text_color or "#FFFFFF", "accent_color": ch.accent_color or "#FFD400"}
    return normalize_look(getattr(ch, "thumb_look", None) or {}, base)


_COLOURS = {"white": "#FFFFFF", "black": "#111111", "yellow": "#FFD400", "gold": "#F5B700", "red": "#FF2D2D",
            "orange": "#FF7A00", "green": "#22C55E", "blue": "#2F80FF", "cyan": "#22D3EE", "pink": "#FF4FA3",
            "purple": "#9B5CFF", "grey": "#B0B0B0", "gray": "#B0B0B0"}


def _look_by_keywords(words: str, base: dict) -> dict:
    w = " " + words.lower().replace("-", " ") + " "
    out = dict(base)
    for pos in sorted(POSITIONS, key=len, reverse=True):
        if " " + pos.replace("-", " ") + " " in w:
            out["position"] = pos
            break
    else:
        if " middle " in w or " centre " in w:
            out["position"] = "center"
    if any(k in w for k in (" serif ", " elegant ", " classic ", " newspaper ")):
        out["font"] = "serif"
    elif any(k in w for k in (" modern ", " clean ", " rounded ", " poppins ")):
        out["font"] = "poppins"
    elif any(k in w for k in (" condensed ", " tall ", " anton ", " impact ")):
        out["font"] = "anton"
    for eff, keys in (("box", (" box", " banner", " label", " sticker", " background behind")), ("glow", (" glow", " neon")),
                      ("plain", (" plain", " no outline")), ("shadow", (" shadow",)), ("outline", (" outline", " stroke"))):
        if any(k in w for k in keys):
            out["effect"] = eff
            break
    for sz, keys in (("small", (" small", " little", " subtle")), ("medium", (" medium",)), ("large", (" huge", " big", " large", " giant"))):
        if any(k in w for k in keys):
            out["size"] = sz
            break
    if any(k in w for k in (" lowercase", " normal case", " sentence case", " not capital")):
        out["case"] = "normal"
    elif any(k in w for k in (" capital", " uppercase", " caps")):
        out["case"] = "upper"
    if any(k in w for k in (" tilt", " angled", " slanted", " rotated")):
        out["tilt"] = -4
    found = sorted((c for c in _COLOURS if f" {c} " in w or f" {c}," in w), key=lambda c: w.find(f" {c}"))
    hl = re.search(r"(key ?words?|highlight\w*|important words?|main word)\W+(?:\w+\W+){0,3}?(" + "|".join(_COLOURS) + r")\b", w)
    if hl:
        out["accent_color"] = _COLOURS[hl.group(2)]
        found = [c for c in found if c != hl.group(2)] or found
    if found:
        out["text_color"] = _COLOURS[found[0]]
        if len(found) > 1:
            out["box_color" if out.get("effect") == "box" else "accent_color"] = _COLOURS[found[1]]
    return normalize_look(out)


def look_from_words(llm, words: str, base: dict | None = None) -> dict:
    """Turn a description like 'huge yellow words top right on a black box, slightly tilted' into a look."""
    base = normalize_look(base)
    words = (words or "").strip()[:500]
    if not words:
        return base
    if llm is not None:
        try:
            out = llm.complete_json(f"""Turn this description of YouTube thumbnail TEXT styling into settings.

DESCRIPTION: {words}
CURRENT SETTINGS: {json.dumps(base)}

Allowed values:
  position: {", ".join(POSITIONS)}   (where the text block sits; "none" = no text)
  font: anton (tall condensed bold, classic YouTube), poppins (modern rounded bold), serif (elegant newspaper bold)
  effect: outline (black outline + shadow), box (text on solid coloured boxes), glow (neon glow), shadow (soft drop shadow), plain
  size: auto, small, medium, large
  case: upper, normal
  text_color, accent_color (highlighted words), box_color (box effect background): colours as "#RRGGBB"
  tilt: whole number of degrees from -8 to 8 (negative = rising to the right)
  bar: true/false (small accent bar above the text)
Change only what the description asks for; keep the current value for everything else.
Reply with JSON only: the complete settings object.""", temperature=0.2)
            if isinstance(out, dict):
                return normalize_look(out, base)
        except Exception as e:  # noqa: BLE001 - keyword reading below
            log.warning("Text look from the AI failed: %s", e)
    return _look_by_keywords(words, base)


def _font(size: int, name: str = "anton") -> ImageFont.FreeTypeFont:
    for p in FONTS.get(name, FONTS["anton"]) + FONTS["anton"] + [Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")]:
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default(size)


def _parse(text: str, case: str) -> list[list[tuple[str, bool]]]:
    """Lines of (word, highlighted). *Stars* mark highlighted words; the person's own line breaks are kept."""
    lines = []
    for raw in (text or "").replace("\r", "").split("\n"):
        words, on = [], False
        for tok in raw.split():
            word = tok.strip("*")
            if not word:  # a lone * switches highlighting on/off
                on = not on
                continue
            if tok.startswith("*"):
                on = True
            words.append((word.upper() if case == "upper" else word, on))
            if tok.endswith("*"):
                on = False
        if words:
            lines.append(words)
    return lines


def _luma(rgb) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def compose(base: Image.Image, text: str, accent: str = "#FFD400", layout: str = "left", text_color: str = "#FFFFFF",
            look: dict | None = None) -> Image.Image:
    """Picture + text. `look` (see DEFAULT_LOOK) decides position, font, effect, size, colours and tilt."""
    L = normalize_look(look, {"position": layout if layout in POSITIONS else "left", "text_color": text_color, "accent_color": accent})
    img = base.convert("RGB").resize(SIZE, Image.LANCZOS)
    img = ImageEnhance.Contrast(ImageEnhance.Color(img).enhance(1.2)).enhance(1.08)
    paras = _parse(text, L["case"])
    if L["position"] == "none" or not paras:
        return img
    W, H = SIZE
    pos = L["position"]
    halign = "left" if pos.endswith("left") else "right" if pos.endswith("right") else "center"
    valign = "top" if pos.startswith("top") else "bottom" if pos.startswith("bottom") else "middle"
    margin = 64
    max_w = (W - 2 * margin) if halign == "center" else W * 0.6
    max_h = H - 2 * margin - (40 if L["bar"] else 0)
    if valign != "middle" and halign != "center":
        max_h *= 0.8
    max_h = min(max_h, H * 0.4)  # the words never cover more than about a third of the picture
    if not any(hl for line in paras for _, hl in line) and sum(len(l) for l in paras) > 1:
        # nothing starred: highlight the last line (or the last word of a one-line text)
        if len(paras) > 1 or len(paras[0]) > 2:
            target = paras[-1] if len(paras) > 1 else paras[0][-1:]
            for i, (w_, _) in enumerate(target):
                target[i] = (w_, True)
    measure = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    boxed = L["effect"] == "box"
    gap_k = 1.18 if boxed else 1.04

    def wrap(font) -> list[list[tuple[str, bool]]]:
        out = []
        space = measure.textlength(" ", font=font)
        for para in paras:
            cur, cw = [], 0.0
            for w_, hl in para:
                ww = measure.textlength(w_, font=font)
                if cur and cw + space + ww > max_w:
                    out.append(cur)
                    cur, cw = [], 0.0
                cur.append((w_, hl))
                cw += (space if len(cur) > 1 else 0) + ww
            if cur:
                out.append(cur)
        return out

    size = SIZES[L["size"]]
    while True:
        font = _font(size, L["font"])
        lines = wrap(font)
        widest = max(measure.textlength(" ".join(w_ for w_, _ in ln), font=font) for ln in lines)
        if (widest <= max_w and len(lines) * size * gap_k <= max_h) or size <= 40:
            break
        size -= 6
    top_off = font.getbbox("H")[1]
    cap_h = font.getbbox("H")[3] - top_off
    line_h = size * gap_k
    block_h = (len(lines) - 1) * line_h + cap_h
    space = measure.textlength(" ", font=font)
    widths = [measure.textlength(" ".join(w_ for w_, _ in ln), font=font) for ln in lines]
    block_w = max(widths)
    bar_room = 44 if L["bar"] and not boxed else 0
    if valign == "top":
        y0 = margin + bar_room
    elif valign == "bottom":
        y0 = H - margin - block_h
    else:
        y0 = (H - block_h) / 2 + bar_room / 2
    bx = {"left": margin, "right": W - margin - block_w}.get(halign, (W - block_w) / 2)

    # darken around the text block so it reads on any picture
    if not boxed:
        m = Image.new("L", SIZE, 0)
        ImageDraw.Draw(m).ellipse([bx - 160, y0 - 140, bx + block_w + 160, y0 + block_h + 140], fill=205)
        m = m.filter(ImageFilter.GaussianBlur(90))
        img = Image.composite(Image.new("RGB", SIZE, (6, 5, 8)), img, m)

    main, acc, boxc = hex_to_rgb(L["text_color"]), hex_to_rgb(L["accent_color"]), hex_to_rgb(L["box_color"])
    layer = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    under = Image.new("RGBA", SIZE, (0, 0, 0, 0))  # shadows and glows
    d, du = ImageDraw.Draw(layer), ImageDraw.Draw(under)
    stroke = max(3, size // 26) if L["effect"] == "outline" else (max(1, size // 70) if L["effect"] == "glow" else 0)
    if bar_room:
        bar_x = {"left": bx, "right": bx + block_w - 120}.get(halign, (W - 120) / 2)
        d.rectangle([bar_x, y0 - 40, bar_x + 120, y0 - 26], fill=acc)
    pad_x, pad_y = size * 0.16, size * 0.1
    for i, ln in enumerate(lines):
        y = y0 + i * line_h - top_off
        x = {"left": bx, "right": bx + block_w - widths[i]}.get(halign, (W - widths[i]) / 2)
        if boxed:
            d.rectangle([x - pad_x, y + top_off - pad_y, x + widths[i] + pad_x, y + top_off + cap_h + pad_y], fill=boxc + (240,))
        for w_, hl in ln:
            ww = measure.textlength(w_, font=font)
            colour = main
            if hl:
                if boxed:
                    d.rectangle([x - pad_x * 0.5, y + top_off - pad_y * 0.7, x + ww + pad_x * 0.5, y + top_off + cap_h + pad_y * 0.7], fill=acc + (255,))
                    colour = (17, 17, 17) if _luma(acc) > 150 else (255, 255, 255)
                else:
                    colour = acc
            if L["effect"] in ("outline", "shadow"):
                du.text((x + size * 0.035, y + size * 0.05), w_, font=font, fill=(0, 0, 0, 210))
            elif L["effect"] == "glow":
                du.text((x, y), w_, font=font, fill=acc + (150,), stroke_width=max(3, size // 24), stroke_fill=acc + (150,))
            d.text((x, y), w_, font=font, fill=colour + (255,), stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
            x += ww + space
    if L["effect"] in ("outline", "shadow", "glow"):
        under = under.filter(ImageFilter.GaussianBlur(7 if L["effect"] != "glow" else 16))
    stack = Image.alpha_composite(under, layer)
    if L["tilt"]:
        cx, cy = bx + block_w / 2, y0 + block_h / 2
        stack = stack.rotate(L["tilt"], resample=Image.BICUBIC, center=(cx, cy))
    out = img.convert("RGBA")
    out.alpha_composite(stack)
    return out.convert("RGB")


def make_thumbnail(video: Path, text: str, out: Path, accent: str = "#FFD400", samples: int = 12,
                   layout: str = "left", text_color: str = "#FFFFFF", look: dict | None = None) -> Path:
    """Simple version: best video frame + text (used when nothing else is set up)."""
    img = compose(frame_background(video, samples), text, accent, layout, text_color, look)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "JPEG", quality=92)
    return out


# ------------------------------------------------------------------ AI picture prompt
SPACE = {"left": "Keep the LEFT 45% of the frame dark and simple (empty space for big text); put the subject on the right.",
         "right": "Keep the RIGHT 45% of the frame dark and simple (empty space for big text); put the subject on the left.",
         "bottom": "Keep the bottom third darker and simple (space for big text); subject in the upper part.",
         "center": "Subject can be centred; keep the middle band calm enough for big text over it.",
         "none": "Use the whole frame for the subject."}


def _space(pos: str) -> str:
    if pos in SPACE:
        return SPACE[pos]
    if pos == "none":
        return SPACE["none"]
    v = "upper" if pos.startswith("top") else "lower" if pos.startswith("bottom") else "middle"
    h = "left" if pos.endswith("left") else "right" if pos.endswith("right") else "centre"
    return f"Keep the {v} {h} area of the frame dark and simple (empty space for big text); put the subject away from it."


_FONT_WORDS = {"anton": "a huge, heavy, condensed bold sans-serif (like Impact or Anton)",
               "poppins": "a big, clean, rounded bold geometric sans-serif (like Poppins Bold)",
               "serif": "a big, elegant bold serif"}
_EFFECT_WORDS = {"outline": "with a thick dark outline so it pops off the picture",
                 "box": "on solid colour boxes behind the words",
                 "glow": "with a soft coloured glow around the letters",
                 "shadow": "with a strong drop shadow",
                 "plain": "clean, without outline or box"}
_PLACE_WORDS = {"top-left": "in the top-left area", "top": "across the top", "top-right": "in the top-right area",
                "left": "on the left side", "center": "in the centre", "right": "on the right side",
                "bottom-left": "in the bottom-left area", "bottom": "across the bottom",
                "bottom-right": "in the bottom-right area"}


def words_prompt(scene: str, text: str, look: dict, look_words: str = "", style: str = "") -> str:
    """A prompt asking an AI to draw the whole thumbnail, the words included, exactly as typed.

    `style` is the channel's fixed thumbnail style, repeated in every prompt so all thumbnails match."""
    L = normalize_look(look)
    style_txt = f"\n\nCHANNEL STYLE (the same on every thumbnail of this channel): {style.strip()}" if style.strip() else ""
    lines = _parse(text, L["case"])
    if not lines or L["position"] == "none":
        return (f"Create a professional, eye-catching YouTube thumbnail picture, 16:9. {scene}{style_txt}\n\n"
                "Do not write any text, letters, numbers, logos or watermarks anywhere in the picture.")
    shown = " / ".join(" ".join(w for w, _ in ln) for ln in lines)
    hot = [w for ln in lines for w, h in ln if h]
    hot_txt = (f" Make the word{'s' if len(hot) > 1 else ''} {', '.join(chr(34) + w + chr(34) for w in hot)} stand out "
               f"in {_colour_name(L['accent_color'])} and the other words in {_colour_name(L['text_color'])}." if hot else
               f" Words in {_colour_name(L['text_color'])}, with the most important word in {_colour_name(L['accent_color'])}.")
    box = f" The boxes are {_colour_name(L['box_color'])}." if L["effect"] == "box" else ""
    tilt = " Tilt the text block slightly." if L["tilt"] else ""
    extra = f" How the person wants the words to look: {look_words.strip()}." if look_words.strip() else ""
    return (f"Create a professional, high-click-rate YouTube thumbnail, 16:9, like the best finance and education "
            f"channels. Picture: {scene}\n\n"
            f"Write this headline on the thumbnail, spelled EXACTLY as given, letter for letter, with these line breaks "
            f"(\" / \" = new line): \"{shown}\". Big and readable on a phone, {_PLACE_WORDS.get(L['position'], 'on the left side')}, "
            f"in {_FONT_WORDS[L['font']]}, {_EFFECT_WORDS[L['effect']]}.{hot_txt}{box}{tilt}{extra} Leave the text area "
            f"uncluttered so the words are easy to read, and keep the main subject clear of the words.{style_txt}\n\n"
            "No other text anywhere: no extra words, no numbers, no captions, no logos, no brand names, no watermarks, "
            "no signatures, no UI, no real or famous people. Do not add borders or a frame.")


def picture_prompt(llm, topic: str, title: str, text: str, style: str, idea: str, layout: str, niche: str,
                   ai_words: bool = False) -> str:
    """An image-generator prompt for the thumbnail picture. Uses the AI writer when available.

    ai_words=True: only the scene is described (no rules about text); words_prompt() adds the words."""
    base_rules = ("YouTube thumbnail background, 16:9, photorealistic, ultra sharp, cinematic lighting, bold saturated "
                  "colours, strong contrast, one clear focal subject. Absolutely no text, no letters, no numbers, no words, "
                  "no captions, no signs with writing, no logos, no brand names, no watermarks, no signatures, no UI, "
                  "no real or famous people.")
    if ai_words:
        base_rules = ("Photorealistic or polished 3D, ultra sharp, cinematic lighting, bold saturated colours, strong "
                      "contrast, one clear focal subject.")
    if llm is not None:
        try:
            out = llm.complete_json(f"""Write ONE prompt for an AI image generator that creates the {"PICTURE (the scene)" if ai_words else "BACKGROUND picture"} of a YouTube
thumbnail ({"the headline words are described separately, so describe only the scene, do not mention any text" if ai_words else "big text is added on top later by another tool, so the picture itself must contain NO text"}).

VIDEO TOPIC: {topic}
VIDEO TITLE: {title}
THUMBNAIL TEXT (added later, do not draw it): {text}
CHANNEL NICHE: {niche}
CHANNEL THUMBNAIL STYLE (follow it): {style or "(none given: dramatic, simple, high-contrast)"}
IDEA FOR THIS THUMBNAIL (follow it closely if given): {idea or "(none: invent the most click-worthy honest visual)"}
LAYOUT: {_space(layout)}

Rules: the picture must clearly show what THIS video is about (a viewer should guess the topic from the picture
alone). One striking, instantly readable concrete visual that creates curiosity about the topic (objects, places,
symbols, dramatic situations; faces only of anonymous fictional people with strong emotion). Describe subject,
setting, camera angle, lighting and colours in 40-80 words. Always end with: {base_rules}

Reply with JSON only: {{"prompt": "..."}}""", temperature=0.9)
            p = str(out.get("prompt", "")).strip() if isinstance(out, dict) else ""
            if len(p) > 20:
                return p[:1500]
        except Exception as e:  # noqa: BLE001 - fall back to a template prompt
            log.warning("Thumbnail prompt from the AI failed: %s", e)
    subject = idea or topic
    return f"{subject}. {style + '. ' if style else ''}{_space(layout)} {base_rules}"[:1500]


# ------------------------------------------------------------------ prompt for Gemini / ChatGPT (by hand)
DEFAULT_STYLE = ("Bold, simple, high-contrast YouTube thumbnail like the top finance and education channels: one big "
                 "clear subject, dramatic cinematic lighting, saturated colours, dark uncluttered background.")


def scene_idea(llm, topic: str, title: str, niche: str, style: str) -> str:
    """One concrete picture idea for the topic (AI writer when available)."""
    if llm is not None:
        try:
            out = llm.complete_json(f"""Suggest ONE picture for a YouTube thumbnail.
VIDEO TITLE: {title}
TOPIC: {topic}
CHANNEL NICHE: {niche}
CHANNEL STYLE: {style or DEFAULT_STYLE}
The picture must make the topic obvious at a glance and create curiosity: one striking, concrete visual (objects,
places, symbols, a dramatic situation; people only as anonymous fictional faces with strong emotion). 1-2 sentences,
no text in the picture. Reply with JSON only: {{"picture": "..."}}""", temperature=0.9)
            p = str(out.get("picture", "")).strip() if isinstance(out, dict) else ""
            if len(p) > 15:
                return p[:400]
        except Exception as e:  # noqa: BLE001 - a plain description is used instead
            log.warning("Thumbnail picture idea from the AI failed: %s", e)
    return f"A striking, simple visual that makes this obvious at a glance: {title or topic}."


def _colour_name(hexc: str) -> str:
    """'#FFD400' -> 'yellow (#FFD400)': AI chats follow colour names better than codes."""
    r, g, b = hex_to_rgb(hexc)
    names = {"white": "#FFFFFF", "black": "#111111", "yellow": "#FFD400", "gold": "#F5B700", "red": "#FF2D2D",
             "orange": "#FF7A00", "green": "#22C55E", "blue": "#2F80FF", "cyan": "#22D3EE", "pink": "#FF4FA3",
             "purple": "#9B5CFF", "grey": "#B0B0B0"}
    best = min(names, key=lambda n: sum((a - c) ** 2 for a, c in zip((r, g, b), hex_to_rgb(names[n]))))
    return f"{best} ({hexc.upper()})"


def chat_prompt(ch, *, topic: str, title: str, text: str, idea: str = "", look: dict | None = None) -> str:
    """A ready-to-paste prompt for Gemini (Nano Banana) or ChatGPT that makes the whole thumbnail.

    The channel's style (look and feel + text style) is the same in every prompt, so thumbnails stay consistent."""
    L = normalize_look(look, channel_look(ch))
    lines = _parse(text, L["case"])
    out = ["Create a YouTube thumbnail image.", "",
           "SIZE: 1280 x 720 pixels, 16:9 landscape (wide, horizontal). Fill the whole frame edge to edge, no borders. "
           "Keep the words and the main subject away from the very top and bottom edges.", "",
           f"VIDEO: {title or topic}"]
    if topic and topic != title:
        out.append(f"TOPIC: {topic}")
    out += [f"PICTURE: {idea.strip() or 'a striking, simple visual that makes the topic obvious at a glance.'}", ""]
    if lines and L["position"] != "none":
        shown = " / ".join(" ".join(w for w, _ in ln) for ln in lines)
        hot = [w for ln in lines for w, h in ln if h]
        out.append(f'TEXT ON THE THUMBNAIL (spell exactly like this, "/" = new line): "{shown}"')
        out.append(f"- {_PLACE_WORDS.get(L['position'], 'on the left side').capitalize()}, very big, readable on a small phone screen")
        out.append(f"- Font: {_FONT_WORDS[L['font']]}, {_EFFECT_WORDS[L['effect']]}" +
                   (f" (boxes in {_colour_name(L['box_color'])})" if L["effect"] == "box" else ""))
        out.append(f"- Colours: words in {_colour_name(L['text_color'])}; " +
                   (f"highlight {', '.join(chr(34) + w + chr(34) for w in hot)} in {_colour_name(L['accent_color'])}" if hot
                    else f"the most important word in {_colour_name(L['accent_color'])}"))
        if L["tilt"]:
            out.append("- Tilt the text block slightly")
        if ch.thumb_text_look.strip():
            out.append(f"- Text style notes: {ch.thumb_text_look.strip()}")
    else:
        out.append("TEXT: none. Do not write any words on the picture.")
    out += ["", "CHANNEL STYLE (the same on every thumbnail of this channel, follow it exactly):",
            (ch.thumb_style or "").strip() or DEFAULT_STYLE, "",
            "RULES: one clear focal subject; strong contrast; nothing else written anywhere (no extra words, numbers, "
            "captions, logos, brand names, watermarks or signatures); no real or famous people; no YouTube buttons or "
            "play icons; no frame or border."]
    return "\n".join(out)


def add_upload(d: Path, data: bytes, note: str = "") -> dict:
    """Use a finished thumbnail made elsewhere (Gemini, ChatGPT, Canva...): fitted to 1280x720, kept as a version."""
    from .pipeline import Project

    try:
        img = Image.open(BytesIO(data))
        img.load()
    except Exception:  # noqa: BLE001
        raise ValueError("That file is not a picture TubePilot can read (use JPG, PNG or WEBP)") from None
    if img.width < 320 or img.height < 180:
        raise ValueError("That picture is too small (at least 1280 x 720 is best)")
    from .imagegen import cover

    ratio = img.width / img.height
    img = cover(img.convert("RGB"), SIZE)
    pr = Project(d)
    versions = pr.data.setdefault("thumbs", [])
    _versions_dir(d)
    n = (max((v["n"] for v in versions), default=0)) + 1
    rec = {"n": n, "file": f"thumbs/t_{n}.jpg", "bg": f"thumbs/bg_{n}.jpg", "text": "", "source": "upload",
           "provider": "", "prompt": "", "idea": note.strip()[:400], "words_in_picture": True,
           "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if abs(ratio - 16 / 9) > 0.05:
        rec["note"] = "Your picture was not 16:9, so its edges were trimmed to fit 1280 x 720"
    img.save(d / rec["bg"], "JPEG", quality=92)
    return _finish(d, pr, versions, rec, img)


# ------------------------------------------------------------------ versions
def _versions_dir(d: Path) -> Path:
    v = d / "thumbs"
    v.mkdir(exist_ok=True)
    return v


def design(d: Path, settings, ch, text: str, *, idea: str = "", source: str | None = None, layout: str | None = None,
           text_color: str | None = None, new_picture: bool = True, from_version: int | None = None,
           video: Path | None = None, llm=None, topic: str = "", title: str = "", look: dict | None = None,
           look_words: str = "", ai_words: bool | None = None) -> dict:
    """Make a thumbnail version for project folder `d`, make it the current thumbnail, and return its record.

    new_picture=False reuses the background of version `from_version` (default: the current one), so
    changing only the words or the layout is instant and keeps the same picture.
    """
    from . import imagegen
    from .pipeline import Project

    pr = Project(d)
    versions = pr.data.setdefault("thumbs", [])
    cur = next((v for v in versions if v["n"] == (from_version or pr.data.get("thumb_current"))), versions[-1] if versions else None)
    # the look: channel default <- this video's current version <- described in words <- chosen on screen
    L = channel_look(ch)
    if cur and cur.get("look"):
        L = normalize_look(cur["look"], L)
    if look_words.strip():
        L = look_from_words(llm, look_words, L)
    overrides = dict(look or {})
    if layout:
        overrides["position"] = layout
    if text_color:
        overrides["text_color"] = text_color
    L = normalize_look(overrides, L)
    source = source if source in SOURCES else (ch.thumb_source if ch.thumb_source in SOURCES else "auto")
    _versions_dir(d)
    n = (max((v["n"] for v in versions), default=0)) + 1
    rec = {"n": n, "file": f"thumbs/t_{n}.jpg", "text": " ".join((text or "").split(" ")).strip()[:200], "look": L,
           "look_words": look_words.strip()[:500], "layout": L["position"], "text_color": L["text_color"],
           "idea": idea.strip()[:400], "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    layout = L["position"]

    if ai_words is None:
        ai_words = bool(getattr(ch, "thumb_ai_words", True))
    drawn = _ai_with_words(d, settings, ch, rec, cur, L, new_picture=new_picture, source=source,
                               ai_words=ai_words, llm=llm, topic=topic, title=title, idea=idea, look_words=look_words)
    if drawn is not None:
        return _finish(d, pr, versions, rec, drawn)

    bg = None
    if not new_picture and cur:
        f = d / cur.get("bg", "")
        if cur.get("bg") and f.exists() and not cur.get("words_in_picture"):
            bg = Image.open(f).convert("RGB")
            rec.update(source=cur.get("source"), provider=cur.get("provider"), prompt=cur.get("prompt", ""), bg=cur["bg"])
            if not idea.strip():
                rec["idea"] = cur.get("idea", "")
    if bg is None:
        note = ""
        if source in ("auto", "ai") and imagegen.available(settings):
            prompt = picture_prompt(llm, topic, title, text, ch.thumb_style, idea, layout, ch.niche)
            try:
                bg, provider = imagegen.generate(settings, prompt, SIZE,
                                                 skip=("gemini",) if "_ai_note" in rec else ())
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

    note, why = rec.pop("_ai_note", ""), rec.pop("_ai_why", "")
    if note or why:
        rec["note"] = (note or "The AI could not draw the whole thumbnail") + (f" ({why})" if why else "")
        if rec.get("source") == "footage":
            rec["note"] = rec["note"].replace("on an AI picture", "on a video frame")
    return _finish(d, pr, versions, rec, compose(bg, rec["text"], look=L))


MAX_TRIES = 3  # whole-thumbnail attempts before TubePilot places the words itself


def _shown_words(text: str, case: str) -> str:
    return " ".join(w for ln in _parse(text, case) for w, _ in ln)


def _ai_with_words(d: Path, settings, ch, rec: dict, cur: dict | None, L: dict, *, new_picture: bool, source: str,
                   ai_words: bool, llm, topic: str, title: str, idea: str, look_words: str) -> Image.Image | None:
    """The whole thumbnail drawn by an AI, words included, checked by Gemini and retried when the words are wrong.

    None means: use the normal path (AI picture without words + TubePilot places the words, always spelled right)."""
    from . import imagegen

    engines = imagegen.word_engines(settings)
    if not ai_words or source == "footage" or not engines:
        return None
    redraw = cur and cur.get("words_in_picture") and cur.get("prompt")
    if not new_picture and not redraw:
        return None
    if not new_picture and "gemini" in engines and cur.get("bg") and (d / cur["bg"]).exists():
        # change only the words of an AI-drawn thumbnail: Gemini edits that picture
        try:
            old = Image.open(d / cur["bg"]).convert("RGB")
            prompt = ("Edit this YouTube thumbnail. Keep the picture, composition and colours exactly the same; "
                      "change ONLY the headline text. " + words_prompt("(keep the picture as it is)", rec["text"], L, look_words, ch.thumb_style))
            img = imagegen.cover(imagegen.gemini_image(settings, prompt, image=old), SIZE)
            ok, _ = imagegen.check_words(settings, img, _shown_words(rec["text"], L["case"]))
            if ok:
                rec.update(source="ai", provider="gemini", prompt=cur.get("prompt", ""), idea=rec["idea"] or cur.get("idea", ""))
                return _keep_drawn(d, rec, img)
        except (imagegen.ImageGenError, OSError, ValueError) as e:
            log.info("Gemini edit failed, drawing again: %s", e)
    # a new drawing (for a words-only change: the same scene, new words)
    scene = cur.get("prompt") if not new_picture else picture_prompt(
        llm, topic, title, rec["text"], ch.thumb_style, idea, L["position"], ch.niche, ai_words=True)
    prompt = words_prompt(scene, rec["text"], L, look_words, ch.thumb_style)
    plan = [e for e in engines for _ in range(2 if e in ("gemini", "cf-klein") else 1)]
    drawn = 0
    words = _shown_words(rec["text"], L["case"]) if L["position"] != "none" else ""
    notes, dead = [], set()
    for eng in plan:
        if eng in dead or drawn >= MAX_TRIES:
            continue
        try:
            img = imagegen.draw(settings, eng, prompt, SIZE)
            drawn += 1
        except (imagegen.ImageGenError, requests.RequestException, OSError, ValueError) as e:
            log.warning("Thumbnail from %s failed: %s", eng, e)
            notes.append(str(e)[:140])
            dead.add(eng)
            if "allowance" in str(e) and eng.startswith("cf-"):
                dead.update({"cf-lucid", "cf-klein"})
            continue
        ok, problems = imagegen.check_words(settings, img, words)
        if ok:
            rec.update(source="ai", provider=eng, prompt=scene, check=problems or "ok")
            if not new_picture:
                rec["idea"] = rec["idea"] or cur.get("idea", "")
            return _keep_drawn(d, rec, img)
        log.info("Thumbnail from %s rejected by the check: %s", eng, problems)
        notes.append(f"{eng}: {problems}")
    rec["_ai_note"] = "The AI could not write the words cleanly, so TubePilot placed them on an AI picture"
    rec["_ai_why"] = " | ".join(notes)[:300]
    return None


def _keep_drawn(d: Path, rec: dict, img: Image.Image) -> Image.Image:
    rec["words_in_picture"] = True
    rec["bg"] = f"thumbs/bg_{rec['n']}.jpg"
    img.save(d / rec["bg"], "JPEG", quality=92)
    return img


def _finish(d: Path, pr, versions: list, rec: dict, img: Image.Image) -> dict:
    img.save(d / rec["file"], "JPEG", quality=92)
    shutil.copyfile(d / rec["file"], d / "thumbnail.jpg")
    versions.append(rec)
    # keep the folder small: forget the oldest versions (and their files)
    while len(versions) > MAX_VERSIONS:
        old = versions.pop(0)
        for k in ("file", "bg"):
            if old.get(k) and not any(v.get(k) == old[k] for v in versions):
                (d / old[k]).unlink(missing_ok=True)
    pr.data["thumb_current"] = rec["n"]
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
    clean = list((d / "work" / "long").glob("video_h_*.mp4"))
    if clean:  # the newest one (the video may have been remade in another look)
        return max(clean, key=lambda f: f.stat().st_mtime)
    v = d / "video.mp4"
    return v if v.exists() else None


def remake(d: Path, settings, ch, *, text: str | None = None, idea: str = "", source: str | None = None,
           layout: str | None = None, text_color: str | None = None, new_picture: bool = True,
           from_version: int | None = None, use_ai_writer: bool = True, look: dict | None = None,
           look_words: str = "", ai_words: bool | None = None) -> dict:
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
    if use_ai_writer and (new_picture or not data.get("thumbs") or look_words.strip()):
        try:
            from .llm import get_llm

            llm = get_llm(settings)
            if getattr(llm, "name", "") == "offline":
                llm = None
        except Exception:  # noqa: BLE001 - the template prompt is used instead
            llm = None
    return design(d, settings, ch, text or "", idea=idea, source=source, layout=layout, text_color=text_color,
                  new_picture=new_picture, from_version=from_version, video=clean_video(d), llm=llm,
                  look=look, look_words=look_words, ai_words=ai_words,
                  topic=data.get("topic", script.get("topic", "")), title=data.get("title", script.get("title", "")))


# ------------------------------------------------------------------ quiz thumbnails
BAND = 0.25  # the tagline's strip: a quarter of the picture at most, so the question itself stays the star
BAND_TONES = {"accent": None, "dark": "#141418", "red": "#E02424"}


def quiz_card(frame: Image.Image, tagline: str, accent: str = "#FFD400", band: str = "top", tone: str = "accent",
              crop: tuple = (0.0, 0.04, 1.0, 0.8)) -> Image.Image:
    """A quiz thumbnail: the board with a question not answered yet (the countdown running) and a short
    tagline on a strip at the top or the bottom."""
    W, H = SIZE
    bh = round(H * BAND)
    fw, fh = frame.size
    box = _ink_box(frame, (round(crop[0] * fw), round(crop[1] * fh), round(crop[2] * fw), round(crop[3] * fh)),
                   W / (H - bh))
    pic = frame.crop(box)
    room = (W, H - bh)
    s = min(room[0] / pic.width, room[1] / pic.height)
    pic = pic.resize((max(1, round(pic.width * s)), max(1, round(pic.height * s))), Image.LANCZOS)
    pic = ImageEnhance.Contrast(pic).enhance(1.12)
    img = Image.new("RGB", SIZE, (252, 252, 250))
    py = bh if band == "top" else 0
    img.paste(pic, ((W - pic.width) // 2, py + (room[1] - pic.height) // 2))
    colour = BAND_TONES.get(tone) or accent or "#FFD400"
    fill = hex_to_rgb(colour)
    d = ImageDraw.Draw(img)
    by = 0 if band == "top" else H - bh
    d.rectangle([0, by, W, by + bh], fill=fill)
    dark_text = _luma(fill) > 150
    main = (17, 17, 17) if dark_text else (255, 255, 255)
    hi = (200, 20, 20) if dark_text else hex_to_rgb(accent if _luma(hex_to_rgb(accent)) > 120 else "#FFD400")
    words = (tagline or "").upper().split()
    size = round(bh * 0.66)
    while size > 30:
        font = _font(size)
        if d.textlength(" ".join(words), font=font) <= W * 0.9:
            break
        size -= 4
    font = _font(size)
    total = d.textlength(" ".join(words), font=font)
    space = d.textlength(" ", font=font)
    top_off = font.getbbox("H")[1]
    cap_h = font.getbbox("H")[3] - top_off
    x, y = (W - total) / 2, by + (bh - cap_h) / 2 - top_off
    for i, w in enumerate(words):
        last = i == len(words) - 1 and len(words) > 1
        if not dark_text:
            d.text((x + 3, y + 4), w, font=font, fill=(0, 0, 0))
        d.text((x, y), w, font=font, fill=hi if last else main)
        x += d.textlength(w, font=font) + space
    return img


def _ink_box(frame: Image.Image, within: tuple, ratio: float) -> tuple:
    """The part of the board with writing on it (zoomed in as far as it goes), at the given width/height ratio."""
    g = frame.convert("L").crop(within).point(lambda v: 255 if v < 170 else 0)
    bb = g.getbbox()
    if not bb:
        return within
    x0, y0, x1, y1 = bb[0] + within[0], bb[1] + within[1], bb[2] + within[0], bb[3] + within[1]
    pad = (x1 - x0) * 0.04
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    w, h = x1 - x0, y1 - y0
    if w / h < ratio:  # too tall: widen
        w2 = h * ratio
        x0, x1 = x0 - (w2 - w) / 2, x1 + (w2 - w) / 2
    else:
        h2 = w / ratio
        y0, y1 = y0 - (h2 - h) / 2, y1 + (h2 - h) / 2
    fw, fh = frame.size
    dx = max(0 - x0, 0) - max(x1 - fw, 0)
    dy = max(0 - y0, 0) - max(y1 - fh, 0)
    return (round(max(0, x0 + dx)), round(max(0, y0 + dy)), round(min(fw, x1 + dx)), round(min(fh, y1 + dy)))


QUIZ_VARIANTS = [{"band": "top", "tone": "accent"}, {"band": "bottom", "tone": "dark"}, {"band": "top", "tone": "red"}]


def quiz_versions(d: Path, video: Path, moments: list[float], taglines: list[str], accent: str,
                  variants: list[dict] | None = None) -> list[dict]:
    """Different quiz thumbnails to test against each other: another question, the strip moved, another colour.
    The first becomes the thumbnail. Returns their records."""
    from .pipeline import Project

    pr = Project(d)
    versions = pr.data.setdefault("thumbs", [])
    _versions_dir(d)
    made = []
    variants = variants or QUIZ_VARIANTS
    for k, t in enumerate(moments[: len(variants)]):
        frame = _frame(video, t)
        if frame is None:
            continue
        v = {"band": variants[k]["band"], "tone": variants[k]["tone"]}
        tagline = taglines[k % len(taglines)]
        img = quiz_card(frame, tagline, accent, v["band"], v["tone"])
        n = (max((x["n"] for x in versions), default=0)) + 1
        rec = {"n": n, "file": f"thumbs/t_{n}.jpg", "text": tagline, "source": "quiz", "layout": v["band"],
               "variant": {**v, "moment": round(t, 2)}, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        img.save(d / rec["file"], "JPEG", quality=92)
        versions.append(rec)
        made.append(rec)
    if not made:
        raise ValueError("no frame of the quiz could be read")
    shutil.copyfile(d / made[0]["file"], d / "thumbnail.jpg")
    pr.data["thumb_current"] = made[0]["n"]
    pr.data.setdefault("outputs", {})["thumbnail"] = "thumbnail.jpg"
    pr.save()
    return made


# ------------------------------------------------------------------ versions to test against each other
TEST_POSITIONS = ("top", "bottom", "left", "right")


def make_variants(d: Path, settings, ch, aid: str = "") -> list[int]:
    """Two more thumbnails beside the current one, clearly different: the words somewhere else, and another
    picture. The current one stays live; the thumbnail test (thumbtest.py) shows each on YouTube in turn."""
    from . import thumbtest
    from .pipeline import Project

    data = Project(d).data
    cur = next((v for v in data.get("thumbs", []) if v["n"] == data.get("thumb_current")), None)
    if not cur:
        return []
    made = [cur["n"]]
    spots = [{"position": p, "traits": [f"position:{p}"]} for p in TEST_POSITIONS if p != cur.get("layout")]
    spots = thumbtest.rank(aid, ch.id, spots) if aid else spots
    tries = [
        {"new_picture": False, "layout": spots[0]["position"]},  # the same picture, the words moved
        {"new_picture": True, "layout": spots[1]["position"],  # another picture (a video frame if the first was AI)
         "source": "footage" if cur.get("source") == "ai" else "auto"},
    ]
    for kw in tries:
        try:
            rec = remake(d, settings, ch, text=cur.get("text"), ai_words=False, **kw)
            made.append(rec["n"])
        except Exception as e:  # noqa: BLE001 - fewer versions to test is fine
            log.warning("Thumbnail version for testing failed: %s", e)
    use_version(d, made[0])
    return made
