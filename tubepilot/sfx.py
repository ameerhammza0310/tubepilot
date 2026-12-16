"""Sound effects, synthesised in code (no downloads, no copyright issues).

Builds one WAV track the same length as the video with every whoosh/pop/boom placed in time.
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 48000


def _env(n, attack, release):
    a = max(1, int(attack * SR))
    e = np.ones(n)
    e[:a] = np.linspace(0, 1, a)
    r = max(1, n - a)
    e[a:] = np.exp(-np.linspace(0, release, r))
    return e


def _lowpass(x, cutoff):
    """One-pole low-pass with a per-sample cutoff (Hz) array."""
    alpha = 1 - np.exp(-2 * np.pi * np.asarray(cutoff) / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):
        acc += alpha[i] * (x[i] - acc)
        y[i] = acc
    return y


def whoosh(length=0.55, seed=1):
    n = int(length * SR)
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal(n)
    t = np.linspace(0, 1, n)
    cutoff = 300 + 5000 * np.sin(np.pi * t) ** 2  # sweep up then down
    x = _lowpass(noise, cutoff)
    x *= np.sin(np.pi * t) ** 1.5
    return x / (np.abs(x).max() + 1e-9) * 0.7


def pop(length=0.16):
    n = int(length * SR)
    t = np.arange(n) / SR
    f = 900 * np.exp(-t * 18) + 220
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.002, 9)
    return x * 0.8


def boom(length=1.4, seed=2):
    n = int(length * SR)
    t = np.arange(n) / SR
    f = 70 * np.exp(-t * 1.5) + 38
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.005, 5)
    rng = np.random.default_rng(seed)
    x += _lowpass(rng.standard_normal(n), np.full(n, 400.0)) * _env(n, 0.002, 14) * 2.5
    return x / (np.abs(x).max() + 1e-9) * 0.9


def tick(length=0.06):
    n = int(length * SR)
    t = np.arange(n) / SR
    return np.sin(2 * np.pi * 2400 * t) * _env(n, 0.001, 25) * 0.5


def swish(length=0.22, seed=3):
    return whoosh(length, seed) * 0.8


def impact(length=0.5, seed=4):
    """A short punchy hit for word slams and hooks."""
    n = int(length * SR)
    t = np.arange(n) / SR
    f = 120 * np.exp(-t * 12) + 45
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.001, 9)
    rng = np.random.default_rng(seed)
    x += _lowpass(rng.standard_normal(n), np.full(n, 2500.0)) * _env(n, 0.001, 40) * 1.6
    return x / (np.abs(x).max() + 1e-9) * 0.85


def click(length=0.05):
    n = int(length * SR)
    t = np.arange(n) / SR
    x = (np.sin(2 * np.pi * 3200 * t) + 0.6 * np.sin(2 * np.pi * 1700 * t)) * _env(n, 0.0005, 60)
    return x * 0.6


def ding(length=0.9):
    """A soft notification bell for the subscribe button."""
    n = int(length * SR)
    t = np.arange(n) / SR
    x = (np.sin(2 * np.pi * 1318 * t) + 0.5 * np.sin(2 * np.pi * 1976 * t) + 0.25 * np.sin(2 * np.pi * 2637 * t)) * _env(n, 0.003, 6)
    return x / (np.abs(x).max() + 1e-9) * 0.45


_CACHE: dict[str, np.ndarray] = {}
SOUNDS = {"whoosh": whoosh, "pop": pop, "boom": boom, "tick": tick, "swish": swish, "impact": impact, "click": click, "ding": ding}


def build_track(events: list[tuple[float, str]], duration: float, out: Path, volume: float = 0.5) -> Path:
    track = np.zeros(int((duration + 2) * SR))
    for t, kind in events:
        if kind not in _CACHE:
            _CACHE[kind] = SOUNDS[kind]()
        s = _CACHE[kind]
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
