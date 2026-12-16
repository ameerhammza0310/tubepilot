"""Optional human voice-over. AI voice stays the default; this is for when you want your own voice.

How it works:
1. Run with `--voice human` (or `voice_mode: human` in the channel). The engine writes the script and
   stops with status "needs_voice", leaving `teleprompter.txt` in the project folder.
2. Record either one file per scene (`voice_in/scene_001.m4a`, `scene_002.m4a`, ...) or one full take
   (`voice_in/full.m4a`). Any common format works (wav, mp3, m4a, webm, ogg). Phone recordings are fine.
3. Resume the project. Your audio is cleaned (low rumble removed, noise reduced, levels evened out),
   timed word-by-word for captions, and the video is edited around it.

Word timings use faster-whisper (free, runs on the server) when installed; otherwise they are estimated.
A full single take needs faster-whisper to find where each scene starts.
"""
from __future__ import annotations

import difflib
import logging
import re
from pathlib import Path

from .media_tools import probe_duration, run
from .tts import Speech, Word, estimate_words

log = logging.getLogger(__name__)

AUDIO_EXT = (".wav", ".mp3", ".m4a", ".aac", ".webm", ".ogg", ".opus", ".flac", ".mp4")
# Voice clean-up: remove rumble, reduce background noise, gentle compression, trim silence at both ends.
CLEAN = (
    "highpass=f=80,afftdn=nf=-25,"
    "acompressor=threshold=-20dB:ratio=3:attack=5:release=120:makeup=2,"
    "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.1,"
    "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.15,areverse"
)


def input_dir(project_dir: Path) -> Path:
    d = project_dir / "voice_in"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_teleprompter(project_dir: Path, scenes) -> Path:
    lines = [
        "TELEPROMPTER - read each scene in a calm, confident voice. Quiet room, phone close to your mouth.",
        "Save one file per scene in the voice_in folder as scene_001, scene_002, ... (any audio format),",
        "OR read everything in one go and save it as voice_in/full (pause 1 second between scenes).",
        "A small slip is fine: just pause and repeat the sentence; re-record a scene if it is badly off.",
        "",
    ]
    for i, sc in enumerate(scenes, 1):
        head = f"--- SCENE {i:03d}" + (f"  [{sc.beat.upper()}]" if getattr(sc, "beat", "") else "") + (f"  (chapter: {sc.chapter})" if sc.chapter else "")
        lines += [head, sc.narration, ""]
    path = project_dir / "teleprompter.txt"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def _find(folder: Path, stem: str) -> Path | None:
    for ext in AUDIO_EXT:
        p = folder / f"{stem}{ext}"
        if p.exists() and p.stat().st_size > 1000:
            return p
    return None


def missing_scenes(project_dir: Path, n_scenes: int) -> list[int]:
    folder = input_dir(project_dir)
    if _find(folder, "full"):
        return []
    return [i for i in range(1, n_scenes + 1) if not _find(folder, f"scene_{i:03d}")]


def load(project_dir: Path, scenes, work: Path) -> list[Speech]:
    """Clean the recordings and return one Speech per scene (same shape as the AI voice)."""
    folder = input_dir(project_dir)
    work.mkdir(parents=True, exist_ok=True)
    full = _find(folder, "full")
    if full:
        return _split_full_take(full, scenes, work)
    out = []
    for i, sc in enumerate(scenes, 1):
        src = _find(folder, f"scene_{i:03d}")
        wav = work / f"human_{i:03d}.wav"
        if not wav.exists() or wav.stat().st_mtime < src.stat().st_mtime:
            run(["-i", src, "-af", CLEAN, "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", wav])
        dur = probe_duration(wav)
        words = _transcribe(wav)
        words = _match_script(sc.narration, words) if words else estimate_words(sc.narration, dur)
        out.append(Speech(wav, dur, words, "human"))
    return out


# ------------------------------------------------------------------ word timings
_MODEL = None


def whisper_available() -> bool:
    try:
        import faster_whisper  # noqa: F401

        return True
    except ImportError:
        return False


def _transcribe(wav: Path) -> list[Word] | None:
    global _MODEL
    if not whisper_available():
        return None
    from faster_whisper import WhisperModel

    if _MODEL is None:
        _MODEL = WhisperModel("base.en", device="cpu", compute_type="int8")
    segments, _ = _MODEL.transcribe(str(wav), word_timestamps=True, vad_filter=True)
    return [Word(w.word.strip(), w.start, w.end) for seg in segments for w in (seg.words or []) if w.word.strip()]


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", t.lower())


def _match_script(text: str, heard: list[Word]) -> list[Word]:
    """Show the script's exact words (correct spelling) at the times they were actually spoken."""
    script = text.split()
    sm = difflib.SequenceMatcher(a=[_norm(w) for w in script], b=[_norm(w.text) for w in heard], autojunk=False)
    times: dict[int, tuple[float, float]] = {}
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            times[a + k] = (heard[b + k].start, heard[b + k].end)
    if not times:
        return heard
    out, last = [], heard[0].start if heard else 0.0
    for i, w in enumerate(script):
        if i in times:
            s, e = times[i]
        else:  # unmatched: place it right after the previous word
            nxt = next((times[j][0] for j in range(i + 1, len(script)) if j in times), last + 0.4)
            s, e = last, max(last + 0.05, min(nxt, last + 0.4))
        out.append(Word(w, s, e))
        last = e
    return out


def _split_full_take(full: Path, scenes, work: Path) -> list[Speech]:
    work.mkdir(parents=True, exist_ok=True)
    clean = work / "human_full.wav"
    if not clean.exists() or clean.stat().st_mtime < full.stat().st_mtime:
        run(["-i", full, "-af", CLEAN, "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", clean])
    heard = _transcribe(clean)
    if not heard:
        raise RuntimeError(
            "A single full take needs faster-whisper to find where each scene starts. "
            "Install it (pip install faster-whisper) or record one file per scene."
        )
    all_words = " ".join(sc.narration for sc in scenes)
    timed = _match_script(all_words, heard)
    total = probe_duration(clean)
    # first word index of every scene
    starts, k = [], 0
    for sc in scenes:
        starts.append(k)
        k += len(sc.narration.split())
    bounds = [max(0.0, timed[i].start - 0.12) for i in starts] + [total]
    out = []
    for i, sc in enumerate(scenes):
        a, b = bounds[i], max(bounds[i] + 0.3, bounds[i + 1] - 0.05)
        wav = work / f"human_{i + 1:03d}.wav"
        run(["-i", clean, "-af", f"atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.15,areverse", "-c:a", "pcm_s16le", wav])
        n = len(sc.narration.split())
        words = [Word(w.text, w.start - a, w.end - a) for w in timed[starts[i] : starts[i] + n]]
        out.append(Speech(wav, probe_duration(wav), words, "human"))
    return out
