"""Sound design: a library of sound effects made in code (no downloads, no copyright issues) and a
"sound designer" that decides where a sound belongs and which one.

How an editor thinks, and what the designer does:
- A plain cut needs no sound. Most cuts are silent.
- A sound marks something that happens on screen: a chapter title, a big number, a reveal,
  the subscribe click. Nothing on screen, no sound.
- Never the same sound twice in a row; each sound also comes in slightly different pitches.
- Sounds sit well under the voice and never crowd each other: important moments win, small
  ones are dropped when the video is getting busy.
"""
from __future__ import annotations

import random
import re
import wave
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SR = 48000


# ------------------------------------------------------------------ building blocks
def _n(seconds: float) -> int:
    return max(1, int(seconds * SR))


def _env(n, attack, release):
    """Fast attack then exponential decay (release = decay speed)."""
    a = max(1, int(attack * SR))
    e = np.ones(n)
    e[:a] = np.linspace(0, 1, min(a, n))[: len(e[:a])]
    r = max(1, n - a)
    e[a:] = np.exp(-np.linspace(0, release, r))[: len(e[a:])]
    return e


def _lowpass(x, cutoff):
    """One-pole low-pass with a per-sample cutoff (Hz) array."""
    alpha = 1 - np.exp(-2 * np.pi * np.broadcast_to(np.asarray(cutoff, dtype=float), x.shape) / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):
        acc += alpha[i] * (x[i] - acc)
        y[i] = acc
    return y


def _band(x, lo, hi):
    """Band-pass made of two one-pole low-passes (hi minus lo)."""
    return _lowpass(x, hi) - _lowpass(x, lo)


def _sine(freq, n):
    return np.sin(2 * np.pi * np.cumsum(np.broadcast_to(np.asarray(freq, dtype=float), (n,))) / SR)


def _fade_edges(x, ms=4):
    k = min(len(x) // 2, int(ms / 1000 * SR))
    if k > 1:
        x[:k] *= np.linspace(0, 1, k)
        x[-k:] *= np.linspace(1, 0, k)
    return x


def _norm(x):
    return x / (np.abs(x).max() + 1e-9)


# ------------------------------------------------------------------ the library
def whoosh_soft(seed=1):
    """Slow, airy pass-by: scene changes in calm videos."""
    n = _n(0.85)
    t = np.linspace(0, 1, n)
    shape = np.sin(np.pi * t ** 0.8) ** 2
    x = _band(np.random.default_rng(seed).standard_normal(n), 150 + 300 * shape, 500 + 3000 * shape)
    return _norm(x * shape)


def whoosh_fast(seed=2):
    """Quick, bright swipe: a card sliding in."""
    n = _n(0.32)
    t = np.linspace(0, 1, n)
    shape = np.sin(np.pi * t ** 0.6) ** 2
    x = _band(np.random.default_rng(seed).standard_normal(n), 600 + 1500 * shape, 1500 + 7000 * shape)
    return _norm(x * shape)


def whoosh_deep(seed=3):
    """Low, heavy pass-by with a little body underneath: chapter openers."""
    n = _n(0.9)
    t = np.linspace(0, 1, n)
    shape = np.sin(np.pi * t ** 0.7) ** 2
    x = _band(np.random.default_rng(seed).standard_normal(n), 80 + 100 * shape, 300 + 1400 * shape)
    x = _norm(x) + 0.35 * _sine(55 + 30 * shape, n) * shape
    return _norm(x * shape)


def swell(seed=4):
    """Reversed whoosh that builds into the moment it is placed before (ends at its loudest)."""
    n = _n(0.7)
    t = np.linspace(0, 1, n)
    shape = t ** 2.5
    x = _band(np.random.default_rng(seed).standard_normal(n), 200 + 600 * shape, 600 + 6000 * shape)
    x = _norm(x * shape)
    x[-_n(0.01):] *= np.linspace(1, 0, _n(0.01))
    return x


def riser(seed=5):
    """Tension build: noise and a tone climbing for 1.5 s."""
    n = _n(1.5)
    t = np.linspace(0, 1, n)
    shape = t ** 2
    noise = _band(np.random.default_rng(seed).standard_normal(n), 300 + 1500 * t, 1200 + 8000 * t)
    tone = _sine(180 * 2 ** (2.2 * t), n) + 0.4 * _sine(360 * 2 ** (2.2 * t), n)
    x = (_norm(noise) * 0.8 + tone * 0.25) * shape
    x[-_n(0.02):] *= np.linspace(1, 0, _n(0.02))
    return _norm(x)


def hit_soft(seed=6):
    """A gentle low thump: lands a reveal without shouting."""
    n = _n(0.55)
    tt = np.arange(n) / SR
    x = _sine(48 + 70 * np.exp(-tt * 25), n) * _env(n, 0.003, 7)
    x += _lowpass(np.random.default_rng(seed).standard_normal(n), 900.0) * _env(n, 0.001, 45) * 0.8
    return _norm(x)


def impact(seed=7):
    """Punchy hit with a crack on top: hooks and slammed words."""
    n = _n(0.6)
    tt = np.arange(n) / SR
    x = _sine(42 + 110 * np.exp(-tt * 14), n) * _env(n, 0.001, 8)
    x += _band(np.random.default_rng(seed).standard_normal(n), 400, 5000) * _env(n, 0.0005, 55) * 1.4
    return _norm(x)


def boom(seed=8):
    """Deep cinematic boom with a long tail: big openers only."""
    n = _n(1.8)
    tt = np.arange(n) / SR
    x = _sine(34 + 45 * np.exp(-tt * 3), n) * _env(n, 0.004, 4.5)
    x += _lowpass(np.random.default_rng(seed).standard_normal(n), 350.0) * _env(n, 0.002, 10) * 2.2
    return _norm(x)


def pop(seed=9, base=650, drop=900):
    """Round, bubbly pop (pitch falls fast)."""
    n = _n(0.14)
    tt = np.arange(n) / SR
    x = _sine(base + drop * np.exp(-tt * 40), n) * _env(n, 0.0015, 12)
    x += _band(np.random.default_rng(seed).standard_normal(n), 1500, 6000) * _env(n, 0.0003, 300) * 0.25
    return _norm(x)


def pop_high(seed=10):
    return pop(seed, base=1100, drop=1300)


def pop_low(seed=11):
    return pop(seed, base=330, drop=500)


def blip(seed=12):
    """Two quick rising notes, like an app interface."""
    a, b = _n(0.055), _n(0.08)
    x = np.concatenate([_sine(880, a) * _env(a, 0.002, 4), _sine(1320, b) * _env(b, 0.002, 6)])
    return _norm(x)


def beep(seed=13):
    """Short soft beep."""
    n = _n(0.12)
    x = (_sine(1000, n) + 0.2 * _sine(3000, n)) * _env(n, 0.004, 3)
    return _norm(_fade_edges(x))


def click(seed=14):
    """Mouse click: press and release."""
    rng = np.random.default_rng(seed)

    def one(f):
        k = _n(0.018)
        return (_band(rng.standard_normal(k), 1500, 9000) * 0.6 + _sine(f, k)) * _env(k, 0.0002, 120)

    gap = np.zeros(_n(0.065))
    return _norm(np.concatenate([one(2600), gap, one(3400) * 0.6]))


def keys(seed=15):
    """A few keyboard strokes (typing)."""
    rng = random.Random(seed)
    nrng = np.random.default_rng(seed)
    out = np.zeros(_n(0.9))
    t = 0.0
    while t < 0.75:
        k = _n(0.03)
        f = rng.uniform(1800, 3600)
        stroke = (_band(nrng.standard_normal(k), 800, 7000) + 0.5 * _sine(f, k)) * _env(k, 0.0002, 90) * rng.uniform(0.6, 1.0)
        i = int(t * SR)
        out[i : i + k] += stroke[: len(out) - i]
        t += rng.uniform(0.07, 0.14)
    return _norm(out)


def tick(seed=16):
    n = _n(0.05)
    return _norm(_sine(2400, n) * _env(n, 0.0008, 25))


def ding(seed=17):
    """Soft notification bell."""
    n = _n(1.0)
    x = (_sine(1318, n) + 0.5 * _sine(1976, n) + 0.25 * _sine(2637, n)) * _env(n, 0.003, 6)
    return _norm(x)


def coin(seed=18):
    """'Cha-ching': two bright metallic strikes. Money amounts."""
    n = _n(0.9)
    tt = np.arange(n) / SR

    def strike(scale):
        partials = [(2093, 1.0), (2794, 0.7), (3951, 0.5), (5274, 0.35), (6645, 0.2)]
        return sum(a * np.sin(2 * np.pi * f * scale * tt) for f, a in partials) * _env(n, 0.001, 9)

    x = strike(1.0)
    d = _n(0.09)
    x[d:] += strike(1.19)[: n - d] * 0.9
    x += _band(np.random.default_rng(seed).standard_normal(n), 3000, 12000) * _env(n, 0.0005, 80) * 0.6
    return _norm(x)


def shutter(seed=19):
    """Camera shutter: two clicks with a little mechanism noise."""
    rng = np.random.default_rng(seed)
    k = _n(0.035)
    one = _band(rng.standard_normal(k), 1000, 8000) * _env(k, 0.0003, 60)
    return _norm(np.concatenate([one, np.zeros(_n(0.05)), one * 0.7]))


SOUNDS = {
    "whoosh_soft": whoosh_soft, "whoosh_fast": whoosh_fast, "whoosh_deep": whoosh_deep, "swell": swell,
    "riser": riser, "hit_soft": hit_soft, "impact": impact, "boom": boom, "pop": pop, "pop_high": pop_high,
    "pop_low": pop_low, "blip": blip, "beep": beep, "click": click, "keys": keys, "tick": tick, "ding": ding,
    "coin": coin, "shutter": shutter,
}
# How loud each sound is next to the others (before the style's overall volume). Heavy, low sounds
# carry more energy, so they sit lower; tiny clicks sit higher so they are still heard.
LEVEL = {
    "whoosh_soft": 0.55, "whoosh_fast": 0.5, "whoosh_deep": 0.6, "swell": 0.5, "riser": 0.45, "hit_soft": 0.55,
    "impact": 0.7, "boom": 0.55, "pop": 0.55, "pop_high": 0.45, "pop_low": 0.6, "blip": 0.35, "beep": 0.3,
    "click": 0.6, "keys": 0.4, "tick": 0.6, "ding": 0.4, "coin": 0.4, "shutter": 0.5,
}
PITCHES = (0.92, 1.0, 1.07)  # every sound comes in three slightly different pitches

_CACHE: dict[tuple[str, float], np.ndarray] = {}


def sound(name: str, pitch: float = 1.0) -> np.ndarray:
    key = (name, pitch)
    if key not in _CACHE:
        base = _CACHE.get((name, 1.0))
        if base is None:
            base = _fade_edges(SOUNDS[name]()) * LEVEL.get(name, 0.5)
            _CACHE[(name, 1.0)] = base
        if pitch != 1.0:
            idx = np.arange(0, len(base) - 1, pitch)
            _CACHE[key] = np.interp(idx, np.arange(len(base)), base)
    return _CACHE[key]


# ------------------------------------------------------------------ the sound designer
# For each kind of moment: the ways an editor could score it. Each way is a list of
# (offset in seconds, sound, loudness). None = leave it silent.
CHOICES: dict[str, list] = {
    "hook": [[(0.0, "impact", 1.0)], [(0.0, "boom", 0.9)], [(0.0, "hit_soft", 1.0), (0.0, "whoosh_fast", 0.6)]],
    "chapter": [[(0.0, "whoosh_deep", 0.9)], [(0.0, "boom", 0.8)], [(-0.55, "swell", 0.8), (0.12, "hit_soft", 0.7)],
                [(0.0, "whoosh_soft", 0.9), (0.3, "hit_soft", 0.6)]],
    "money": [[(0.0, "coin", 1.0)], [(0.0, "coin", 0.9)], [(0.0, "pop", 1.0)]],
    "percent": [[(0.0, "blip", 1.0)], [(0.0, "pop_high", 1.0)], [(0.0, "beep", 0.9)]],
    "number": [[(0.0, "pop", 1.0)], [(0.0, "pop_low", 1.0)], [(0.0, "blip", 1.0)]],
    "compare": [[(0.0, "whoosh_fast", 0.8), (0.55, "hit_soft", 0.7)], [(-0.5, "swell", 0.7), (0.2, "hit_soft", 0.7)],
                [(0.0, "whoosh_fast", 0.8), (0.4, "whoosh_fast", 0.6)]],
    "quote": [[(0.15, "keys", 0.7)], [(0.0, "whoosh_soft", 0.6)], None],
    "keyword": [[(0.05, "pop_low", 0.8)], [(0.0, "tick", 0.9)], [(0.0, "whoosh_fast", 0.5)], None, None],
    "word": [[(0.0, "impact", 0.8)], [(0.0, "hit_soft", 0.9)], [(0.0, "pop_high", 0.9)], None],
    "transition": [[(-0.3, "whoosh_soft", 0.7)], [(-0.15, "whoosh_fast", 0.6)], [(-0.55, "swell", 0.55)], None, None],
    "subscribe": [[(1.45, "click", 1.0), (1.55, "ding", 0.8)]],
    "list": [["items"]],  # one soft tick or click per item, worked out below
}
PRIORITY = {"hook": 9, "subscribe": 8, "chapter": 8, "money": 6, "percent": 5, "number": 5, "compare": 5,
            "word": 3, "list": 3, "quote": 2, "keyword": 1, "transition": 1}
# How the amount setting changes things: (lowest priority that may get a sound, seconds between
# sounds in a long video, in a Short, most sounds per minute in a long video, in a Short)
AMOUNTS = {
    "normal": (0, 3.5, 1.8, 7, 16),
    "light": (5, 6.0, 3.5, 4, 8),
    "off": (99, 0, 0, 0, 0),
}
ALWAYS = {"subscribe"}  # the subscribe click is part of its animation (silent only when sounds are off)


@dataclass
class Cue:
    t: float
    kind: str  # a key of CHOICES, or a graphic kind (stat/number) that is mapped to one
    data: dict = field(default_factory=dict)


_MONEY = re.compile(r"[$€£¥₹]|\b(dollars?|euros?|pounds?|rupees?|cents?|yen|bucks|usd|gdp)\b", re.I)


def _meaning(cue: Cue) -> str:
    if cue.kind in ("stat", "number"):
        text = f"{cue.data.get('value', '')} {cue.data.get('label', '')} {cue.data.get('said', '')}"
        if _MONEY.search(text):
            return "money"
        if "%" in text or re.search(r"\bpercent\b", text, re.I):
            return "percent"
        return "number"
    return cue.kind


def design(cues: list[Cue], vertical: bool, amount: str = "normal", seed: int = 0) -> list[tuple[float, str, float, float]]:
    """Choose which moments get a sound and which sound: (time, sound, loudness, pitch)."""
    if amount == "off":
        return []
    min_pri, gap_long, gap_short, per_min_long, per_min_short = AMOUNTS.get(amount, AMOUNTS["normal"])
    gap = gap_short if vertical else gap_long
    per_min = per_min_short if vertical else per_min_long
    rng = random.Random(seed)

    # 1. most important moments first; a moment too close to one already scored stays silent
    order = sorted(cues, key=lambda c: (-PRIORITY.get(_meaning(c), 0), c.t))
    kept: list[tuple[Cue, str]] = []
    for c in order:
        m = _meaning(c)
        if m not in CHOICES:
            continue
        if m not in ALWAYS:
            if PRIORITY.get(m, 0) < min_pri:
                continue
            if any(abs(c.t - k.t) < gap for k, _ in kept):
                continue
            window = sum(1 for k, _ in kept if abs(k.t - c.t) < 30)
            if window >= per_min / 2:  # no more than the limit in any minute around it
                continue
        kept.append((c, m))

    # 2. pick a sound for each, in time order, never the same as the last two
    out: list[tuple[float, str, float, float]] = []
    recent: list[str] = []
    for c, m in sorted(kept, key=lambda x: x[0].t):
        options = CHOICES[m]
        if options == [["items"]]:
            snd = rng.choice(["tick", "click", "pop_high"])
            gap_items = c.data.get("gap", 0.8)
            for i in range(min(4, len(c.data.get("items", [])))):
                out.append((c.t + 0.25 + i * gap_items, snd, 0.7, PITCHES[i % 3]))
            recent = (recent + [snd])[-2:]
            continue
        fresh = [o for o in options if o is None or o[0][1] not in recent] or options
        pick = rng.choice(fresh)
        if pick is None:
            continue
        pitch = rng.choice(PITCHES)
        for dt, snd, gain in pick:
            out.append((c.t + dt, snd, gain, pitch))
        recent = (recent + [pick[0][1]])[-2:]
    return out


def build_track(events, duration: float, out: Path, volume: float = 0.35) -> Path:
    """events: (time, sound) or (time, sound, loudness, pitch)."""
    track = np.zeros(int((duration + 2) * SR))
    for ev in events:
        t, name = ev[0], ev[1]
        gain = ev[2] if len(ev) > 2 else 1.0
        pitch = ev[3] if len(ev) > 3 else 1.0
        s = sound(name, pitch) * gain
        start = max(0, int(t * SR))
        end = min(len(track), start + len(s))
        if end > start:
            track[start:end] += s[: end - start]
    track = np.clip(track * volume, -1, 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((track * 32767).astype("<i2").tobytes())
    return out
