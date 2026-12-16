"""Text to speech with per-word timings (used for captions).

Main engine: edge-tts (free, natural voices, needs internet).
Fallback: espeak-ng (offline, robotic; only so the pipeline never stops).
"""
from __future__ import annotations

import asyncio
import logging
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .media_tools import probe_duration, run

log = logging.getLogger(__name__)


@dataclass
class Word:
    text: str
    start: float
    end: float


@dataclass
class Speech:
    path: Path  # normalized WAV
    duration: float
    words: list[Word]
    engine: str


def synthesize(text: str, out_wav: Path, voice: str, rate: str = "+0%") -> Speech:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    errors = []
    try:
        return _edge(text, out_wav, voice, rate)
    except Exception as e:  # noqa: BLE001
        errors.append(f"edge-tts: {e}")
        log.warning("edge-tts failed (%s); trying offline voice", e)
    try:
        return _espeak(text, out_wav)
    except Exception as e:  # noqa: BLE001
        errors.append(f"espeak-ng: {e}")
    raise RuntimeError("No voice engine worked:\n" + "\n".join(errors))


def _normalize(src: Path, dst: Path):
    # 48 kHz mono WAV, trimmed of trailing silence differences
    run(["-i", src, "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", dst])


def _edge(text: str, out_wav: Path, voice: str, rate: str) -> Speech:
    import edge_tts

    mp3 = out_wav.with_suffix(".mp3")
    words: list[Word] = []

    async def go():
        try:
            com = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
        except TypeError:  # older edge-tts without the boundary option
            com = edge_tts.Communicate(text, voice, rate=rate)
        with open(mp3, "wb") as f:
            async for chunk in com.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start = chunk["offset"] / 1e7
                    words.append(Word(chunk["text"], start, start + chunk["duration"] / 1e7))

    asyncio.run(asyncio.wait_for(go(), timeout=120))
    if mp3.stat().st_size < 1000:
        raise RuntimeError("empty audio")
    _normalize(mp3, out_wav)
    mp3.unlink(missing_ok=True)
    dur = probe_duration(out_wav)
    if not words:
        words = estimate_words(text, dur)
    return Speech(out_wav, dur, _attach_punctuation(text, words), "edge-tts")


def _espeak(text: str, out_wav: Path) -> Speech:
    exe = shutil.which("espeak-ng") or shutil.which("espeak")
    if not exe:
        raise RuntimeError("espeak-ng not installed")
    raw = out_wav.with_suffix(".raw.wav")
    subprocess.run([exe, "-v", "en-us", "-s", "165", "-w", str(raw), text], check=True, capture_output=True)
    _normalize(raw, out_wav)
    raw.unlink(missing_ok=True)
    dur = probe_duration(out_wav)
    return Speech(out_wav, dur, estimate_words(text, dur), "espeak-ng")


def estimate_words(text: str, duration: float) -> list[Word]:
    """Spread words across the audio by their length (used when the engine gives no timings)."""
    tokens = text.split()
    if not tokens:
        return []
    weights = [len(re.sub(r"\W", "", t)) + 2 + (4 if re.search(r"[.!?,;:]$", t) else 0) for t in tokens]
    total = sum(weights)
    lead, tail = 0.05 * duration, 0.03 * duration
    span = max(0.1, duration - lead - tail)
    t, out = lead, []
    for tok, w in zip(tokens, weights):
        d = span * w / total
        out.append(Word(tok, t, t + d * 0.9))
        t += d
    return out


def _attach_punctuation(text: str, words: list[Word]) -> list[Word]:
    """edge-tts drops punctuation from word boundaries; put it back so captions read naturally."""
    tokens = text.split()
    i = 0
    for w in words:
        core = re.sub(r"\W", "", w.text).lower()
        for j in range(i, min(i + 4, len(tokens))):
            if re.sub(r"\W", "", tokens[j]).lower() == core and core:
                w.text = tokens[j]
                i = j + 1
                break
    return words
