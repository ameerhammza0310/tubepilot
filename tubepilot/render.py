"""The video editor: stock clips + narration + captions + music -> finished MP4 (FFmpeg)."""
from __future__ import annotations

import logging
import os
import random
from dataclasses import dataclass
from pathlib import Path

from .captions import Overlay, build_ass
from .config import FONT_DIR
from .media_tools import FPS, VIDEO_ENC, probe_duration, run
from .stock import Asset
from .tts import Word

log = logging.getLogger(__name__)

SCENE_PAUSE = 0.35  # seconds of breathing room after each scene
LANDSCAPE = (1920, 1080)
PORTRAIT = (1080, 1920)


@dataclass
class TimelineScene:
    audio: Path
    duration: float  # audio duration + pause
    words: list[Word]  # timings relative to scene start
    assets: list[Asset]
    on_screen: str = ""


def render_segment(asset: Asset, duration: float, size: tuple[int, int], out: Path, seed: int = 0):
    w, h = size
    cover = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
    if asset.kind == "video":
        try:
            src_dur = probe_duration(Path(asset.path))
        except Exception:  # noqa: BLE001
            src_dur = 0
        start = 0.0
        if src_dur > duration + 1:
            start = random.Random(seed).uniform(0, min(src_dur - duration - 0.5, src_dur * 0.5))
        run([
            "-ss", f"{start:.2f}", "-stream_loop", "-1", "-i", asset.path, "-t", f"{duration:.3f}",
            "-vf", f"{cover},fps={FPS},setsar=1,eq=saturation=1.05", "-an", *VIDEO_ENC, out,
        ])
    else:
        # Slow pan across a slightly enlarged still image (Ken Burns style).
        bw, bh = int(w * 1.12) // 2 * 2, int(h * 1.12) // 2 * 2
        direction = 1 if seed % 2 == 0 else -1
        x_expr = f"(in_w-out_w)*t/{duration:.3f}" if direction == 1 else f"(in_w-out_w)*(1-t/{duration:.3f})"
        run([
            "-loop", "1", "-framerate", str(FPS), "-i", asset.path, "-t", f"{duration:.3f}",
            "-vf", f"scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},crop={w}:{h}:x='{x_expr}':y='(in_h-out_h)/2',setsar=1",
            "-an", *VIDEO_ENC, out,
        ])


def _concat(files: list[Path], out: Path, workdir: Path, name: str):
    lst = workdir / f"{name}.txt"
    lst.write_text("".join(f"file '{f.resolve().as_posix()}'\n" for f in files), encoding="utf-8")
    run(["-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out])


def _silence(path: Path, seconds: float):
    if not path.exists():
        run(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", f"{seconds:.3f}", "-c:a", "pcm_s16le", path])


def _pick_music(music_dir: str, seed: int) -> Path | None:
    if not music_dir:
        return None
    d = Path(music_dir)
    if not d.is_absolute():
        d = Path(__file__).resolve().parent.parent / d
    tracks = sorted(p for p in d.glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg"))
    return random.Random(seed).choice(tracks) if tracks else None


def render_video(
    scenes: list[TimelineScene],
    out: Path,
    workdir: Path,
    size: tuple[int, int],
    accent: str,
    font: str,
    seconds_per_visual: float,
    music_dir: str = "",
    music_volume: float = 0.08,
    hook_text: str = "",
    seed: int = 0,
    progress=None,
) -> Path:
    """Render a list of scenes into one finished video."""
    workdir.mkdir(parents=True, exist_ok=True)
    vertical = size[1] > size[0]
    tag = "v" if vertical else "h"
    segments: list[Path] = []
    words: list[Word] = []
    overlays: list[Overlay] = []
    audio_parts: list[Path] = []
    pause = workdir / "pause.wav"
    _silence(pause, SCENE_PAUSE)

    t = 0.0
    total = len(scenes)
    for si, sc in enumerate(scenes):
        n_vis = max(1, round(sc.duration / seconds_per_visual))
        assets = [sc.assets[i % len(sc.assets)] for i in range(n_vis)]
        # Split the scene's time across its visuals.
        cuts = [sc.duration * i / n_vis for i in range(n_vis + 1)]
        for vi, asset in enumerate(assets):
            seg_dur = round((cuts[vi + 1] - cuts[vi]) * FPS) / FPS
            seg = workdir / f"seg_{tag}_{si:03d}_{vi}.mp4"
            if not seg.exists():
                render_segment(asset, seg_dur, size, seg, seed=seed + si * 7 + vi)
            segments.append(seg)
        words += [Word(w.text, w.start + t, w.end + t) for w in sc.words]
        if sc.on_screen:
            overlays.append(Overlay(sc.on_screen, t + 0.2, t + min(3.0, sc.duration - 0.2)))
        audio_parts += [sc.audio, pause]
        t += sc.duration
        if progress:
            progress(si + 1, total)

    if hook_text:
        overlays = [o for o in overlays if o.start > 2.6]  # the hook owns the first seconds
        overlays.insert(0, Overlay(hook_text, 0.0, 2.6))

    silent = workdir / f"video_{tag}.mp4"
    narration = workdir / f"narration_{tag}.wav"
    _concat(segments, silent, workdir, f"segments_{tag}")
    _concat(audio_parts, narration, workdir, f"audio_{tag}")

    ass = workdir / f"captions_{tag}.ass"
    ass.write_text(build_ass(words, size[0], size[1], accent, font, vertical, overlays), encoding="utf-8")

    fonts_rel = os.path.relpath(FONT_DIR, workdir).replace("\\", "/")
    inputs = ["-i", silent.name, "-i", narration.name]
    afilter = "[1:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[nar]"
    amap = "[nar]"
    music = _pick_music(music_dir, seed)
    if music:
        inputs += ["-stream_loop", "-1", "-i", str(music.resolve())]
        afilter += (
            f";[2:a]aresample=48000,volume={music_volume},afade=t=in:d=2[mus]"
            ";[nar][mus]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[mix]"
        )
        amap = "[mix]"
    vfilter = f"[0:v]ass={ass.name}:fontsdir={fonts_rel}[v]"
    out.parent.mkdir(parents=True, exist_ok=True)
    run(
        [*inputs, "-filter_complex", f"{vfilter};{afilter}", "-map", "[v]", "-map", amap,
         *VIDEO_ENC, "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", out.resolve()],
        cwd=workdir,
    )
    log.info("Rendered %s (%.1fs)", out.name, t)
    return out
