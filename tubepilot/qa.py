"""Automatic quality checks after every render.

Each check is {"level": "ok" | "warn" | "bad", "area": ..., "text": ...}. They are shown on the
video page and given to the assistant, so problems are caught (and explained) without anyone
having to watch the whole video first.
"""
from __future__ import annotations

import re
from collections import Counter

from .tts import NATURAL


def _c(level: str, area: str, text: str) -> dict:
    return {"level": level, "area": area, "text": text}


def run_checks(script, speeches, scenes, channel, duration: float, voice_mode: str) -> list[dict]:
    out: list[dict] = []

    # Voice ------------------------------------------------------------------
    if voice_mode == "ai":
        robotic = [i + 1 for i, sp in enumerate(speeches) if sp.engine != NATURAL]
        if robotic:
            out.append(_c("bad", "voice", f"Scenes {robotic} use the backup robot voice (test mode only)."))
        else:
            out.append(_c("ok", "voice", "Every scene has the natural AI voice."))

    # Caption timing ------------------------------------------------------------
    weak = []
    for i, (sc, sp) in enumerate(zip(script.scenes, speeches)):
        n_words = len(re.findall(r"\S+", sc.narration))
        if n_words and len(sp.words) < 0.6 * n_words:
            weak.append(i + 1)
    if weak:
        out.append(_c("warn", "captions", f"Captions in scenes {weak} may drift: word timings were incomplete."))
    else:
        out.append(_c("ok", "captions", "Captions follow the exact word timings of the voice."))

    # Pauses inside the narration ----------------------------------------------
    gaps = []
    for i, sp in enumerate(speeches):
        for a, b in zip(sp.words, sp.words[1:]):
            if b.start - a.end > 1.6:
                gaps.append(i + 1)
                break
    if gaps:
        out.append(_c("warn", "voice", f"Long silences inside scenes {gaps}. Listen to them; re-voicing usually fixes it."))

    # Length ----------------------------------------------------------------------
    target = float(channel.target_minutes) * 60
    if target and not 0.6 * target <= duration <= 1.5 * target:
        out.append(_c("warn", "length", f"The video is {duration / 60:.1f} min; the channel aims for {channel.target_minutes:g} min."))
    else:
        out.append(_c("ok", "length", f"Length {duration / 60:.1f} min fits the channel's target."))

    # Footage -----------------------------------------------------------------------
    assets = [a for s in scenes for a in s.assets]
    if assets:
        generated = sum(a.source == "generated" for a in assets)
        if generated:
            share = generated / len(assets)
            level = "bad" if share > 0.3 else "warn"
            out.append(_c(level, "footage", f"{generated} of {len(assets)} shots have no stock footage (plain animated background). Add a Pixabay/Pexels key or try other search words."))
        repeats = [n for n in Counter(a.path for a in assets if a.source != "generated").values() if n > 2]
        if repeats:
            out.append(_c("warn", "footage", f"{len(repeats)} clips are used more than twice; the video may feel repetitive."))
        if not generated and not repeats:
            out.append(_c("ok", "footage", "Every shot has its own stock footage."))

    # Thumbnail -----------------------------------------------------------------------
    from .script import mentions_topic

    words = len((script.thumbnail_text or "").replace("*", "").split())
    if not words:
        out.append(_c("warn", "thumbnail", "The thumbnail has no text."))
    elif words > 6:
        out.append(_c("warn", "thumbnail", f"Thumbnail text has {words} words; 3-6 read best on a phone."))
    elif not mentions_topic(script.thumbnail_text, script.topic):
        out.append(_c("warn", "thumbnail", f"Thumbnail text \"{script.thumbnail_text}\" does not say what the video is about "
                                            f"({script.topic}). Change it on the Thumbnail tab."))
    else:
        out.append(_c("ok", "thumbnail", f"Thumbnail text: \"{script.thumbnail_text}\"."))

    # Title ---------------------------------------------------------------------------
    if len(script.title) > 70:
        out.append(_c("warn", "title", f"The title is {len(script.title)} characters; YouTube cuts it after about 60-70."))
    return out
