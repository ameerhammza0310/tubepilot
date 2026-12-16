"""The video editor: footage + narration + motion graphics + sound design -> finished MP4 (FFmpeg)."""
from __future__ import annotations

import logging
import os
import random
from dataclasses import dataclass, field
from pathlib import Path

from . import sfx
from .config import FONT_DIR
from .graphics import AssBuilder, Card
from .media_tools import FPS, VIDEO_ENC, probe_duration, run
from .stock import Asset
from .styles import Style
from .tts import Word

log = logging.getLogger(__name__)

SCENE_PAUSE = 0.35  # breathing room after each scene
CHAPTER_LEAD = 1.9  # silent chapter card before a new section
# Scene-to-scene transitions (FFmpeg xfade). Each scene's last shot runs a little longer so the
# next scene can blend in without shifting the voice or captions by a single frame.
TRANSITIONS = {
    "documentary": (("fade", "hblur", "fade", "fadeblack"), 0.6),
    "punchy": (("smoothleft", "zoomin", "slideleft", "smoothup"), 0.35),
}
MAX_TRANSITIONS = 80  # very long videos: keep the final pass light
LANDSCAPE = (1920, 1080)
PORTRAIT = (1080, 1920)


@dataclass
class TimelineScene:
    audio: Path
    audio_seconds: float
    words: list[Word]  # timings relative to the start of the scene's audio
    assets: list[Asset]
    on_screen: str = ""
    chapter: str = ""
    graphic: dict = field(default_factory=dict)
    emphasis: list[str] = field(default_factory=list)


@dataclass
class RenderInfo:
    path: Path
    duration: float
    chapters: list[tuple[float, str]]


def render_segment(asset: Asset, duration: float, size: tuple[int, int], out: Path, style: Style, shot: int, seed: int = 0):
    w, h = size
    rnd = random.Random(seed)
    if style.jump_zoom:
        z0 = 1 + (style.jump_zoom if shot % 2 else 0)
        z1 = z0 + style.zoom
    else:
        z0, z1 = (1.0, 1 + style.zoom) if shot % 2 == 0 else (1 + style.zoom, 1.0)
    frames = max(1, round(duration * FPS))
    vf = [
        f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}",
        f"fps={FPS}",
        # smooth push-in / pull-out
        f"zoompan=z='{z0:.4f}+{z1 - z0:.4f}*on/{frames}':d=1:x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':s={w}x{h}:fps={FPS}",
        "setsar=1",
        style.grade,
    ]
    if style.vignette:
        vf.append("vignette=PI/5")
    vf = ",".join(v for v in vf if v)
    if asset.kind == "video":
        try:
            src_dur = probe_duration(Path(asset.path))
        except Exception:  # noqa: BLE001
            src_dur = 0
        start = rnd.uniform(0, min(src_dur - duration - 0.5, src_dur * 0.5)) if src_dur > duration + 1 else 0.0
        args = ["-ss", f"{start:.2f}", "-stream_loop", "-1", "-i", asset.path]
    else:
        args = ["-loop", "1", "-framerate", str(FPS), "-i", asset.path]
    run([*args, "-t", f"{duration:.3f}", "-vf", vf, "-an", *VIDEO_ENC, out])


def _concat(files: list[Path], out: Path, workdir: Path, name: str):
    lst = workdir / f"{name}.txt"
    lst.write_text("".join(f"file '{f.resolve().as_posix()}'\n" for f in files), encoding="utf-8")
    run(["-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out])


def _silence(path: Path, seconds: float) -> Path:
    if not path.exists():
        run(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", f"{seconds:.3f}", "-c:a", "pcm_s16le", path])
    return path


def _pick_music(music_dir: str, seed: int) -> Path | None:
    if not music_dir:
        return None
    d = Path(music_dir)
    if not d.is_absolute():
        d = Path(__file__).resolve().parent.parent / d
    tracks = sorted(p for p in d.glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg"))
    return random.Random(seed).choice(tracks) if tracks else None


def _card_window(kind: str, t: float, scene_end: float, n_items: int = 0) -> tuple[float, float]:
    length = {"stat": 3.6, "quote": 5.5, "compare": 4.5, "keyword": 2.6, "list": 1.6 + n_items * 1.0}.get(kind, 3.5)
    start = t + 0.35
    return start, min(start + length, scene_end - 0.15)


def render_video(
    scenes: list[TimelineScene],
    out: Path,
    workdir: Path,
    size: tuple[int, int],
    accent: str,
    style: Style,
    music_dir: str = "",
    music_volume: float = 0.08,
    hook_text: str = "",
    seed: int = 0,
    progress=None,
) -> RenderInfo:
    workdir.mkdir(parents=True, exist_ok=True)
    W, H = size
    tag = f"{'v' if H > W else 'h'}_{style.name}"
    ass = AssBuilder(W, H, style, accent)
    pause = _silence(workdir / "pause.wav", SCENE_PAUSE)
    lead = _silence(workdir / "lead.wav", CHAPTER_LEAD)

    kinds, tr = TRANSITIONS.get(style.name, TRANSITIONS["punchy"])
    tr = round(tr * FPS) / FPS
    durs = [(CHAPTER_LEAD if (sc.chapter and style.chapter_cards and i > 0) else 0.0) + sc.audio_seconds + SCENE_PAUSE for i, sc in enumerate(scenes)]
    # blend into the next scene only when both scenes are long enough to show it
    blend = [i + 1 < len(scenes) and durs[i] > 3 * tr and durs[i + 1] > 3 * tr for i in range(len(scenes))]
    if sum(blend) > MAX_TRANSITIONS:
        blend = [False] * len(scenes)
    groups: list[list[Path]] = [[]]  # runs of shots joined by plain cuts; groups are blended together
    group_start: list[float] = [0.0]
    vt = 0.0  # where the picture is (frame-exact)

    segments: list[Path] = []
    audio_parts: list[Path] = []
    events: list[tuple[float, str]] = []
    chapters: list[tuple[float, str]] = []
    shot = 0
    t = 0.0
    chapter_no = 0

    for si, sc in enumerate(scenes):
        has_chapter = bool(sc.chapter) and style.chapter_cards and si > 0
        lead_s = CHAPTER_LEAD if has_chapter else 0.0
        dur = lead_s + sc.audio_seconds + SCENE_PAUSE
        speech_t = t + lead_s

        # --- footage: split the scene into shots
        n_vis = max(1, round(dur / style.shot_seconds))
        cuts = [round(dur * i / n_vis * FPS) / FPS for i in range(n_vis + 1)]
        for vi in range(n_vis):
            asset = sc.assets[vi % len(sc.assets)]
            tail = tr if (blend[si] and vi == n_vis - 1) else 0.0
            seg = workdir / f"seg_{tag}_{si:03d}_{vi}{'t' if tail else ''}.mp4"
            if not seg.exists():
                render_segment(asset, cuts[vi + 1] - cuts[vi] + tail, size, seg, style, shot, seed + si * 7 + vi)
            segments.append(seg)
            groups[-1].append(seg)
            if vi > 0 and style.flash_cuts and vi % 2 == 0:
                events.append((t + cuts[vi] - 0.05, "swish"))
            shot += 1

        # --- audio
        if lead_s:
            audio_parts.append(lead)
        audio_parts += [sc.audio, pause]

        # --- captions
        ass.captions([Word(w.text, w.start + speech_t, w.end + speech_t) for w in sc.words], {e.lower() for e in sc.emphasis})

        # --- chapter card
        if sc.chapter and (si == 0 or has_chapter):
            chapters.append((t, sc.chapter))
        if has_chapter:
            chapter_no += 1
            ass.card(Card("chapter", t, t + lead_s, {"title": sc.chapter, "number": chapter_no}))
            events += [(t, "boom"), (t + 0.05, "whoosh")]

        # --- scene graphic
        scene_end = t + dur
        g = sc.graphic or {}
        kind = g.get("type", "")
        if H > W and kind in ("list", "compare"):
            kind = ""  # too dense for vertical
        if kind in ("stat", "quote", "list", "compare"):
            s0, s1 = _card_window(kind, speech_t, scene_end, len(g.get("items", [])))
            if hook_text and s0 < 2.8:  # let the hook have the screen first, then show the graphic
                s0, s1 = 2.8, min(scene_end - 0.15, 2.8 + (s1 - s0))
            if s1 - s0 > 1.2:
                ass.card(Card(kind, s0, s1, g))
                if kind == "stat":
                    events.append((s0, "pop"))
                elif kind == "list":
                    gap = min(0.9, max(0.35, (s1 - s0 - 1.2) / max(1, len(g.get("items", [])[:4]))))
                    events += [(s0 + 0.2 + i * gap, "tick") for i in range(len(g.get("items", [])[:4]))]
                    events.append((s0, "whoosh"))
                else:
                    events.append((s0, "whoosh"))
        elif sc.on_screen:
            s0, s1 = _card_window("keyword", speech_t, scene_end)
            if hook_text:
                s0 = max(s0, 2.8)
            ass.card(Card("keyword", s0, s1, {"text": sc.on_screen}))
            events.append((s0, "pop"))

        if si > 0 and blend[si - 1]:
            events.append((t - 0.1, "whoosh" if style.flash_cuts else "swish"))
        elif style.flash_cuts and si > 0:
            ass.flash(t)
            events.append((t, "whoosh"))

        vt += cuts[-1]
        if blend[si]:
            groups.append([])
            group_start.append(vt)
        t += dur
        if progress:
            progress(si + 1, len(scenes))

    if hook_text:
        ass.card(Card("hook", 0.0, 2.6, {"text": hook_text}))
        events.append((0.0, "whoosh"))

    silent = workdir / f"video_{tag}.mp4"  # all shots back to back, no text (the thumbnail is taken from it)
    narration = workdir / f"narration_{tag}.wav"
    _concat(segments, silent, workdir, f"segments_{tag}")
    parts = []
    if len(groups) > 1:
        for gi, g in enumerate(groups):
            part = workdir / f"part_{tag}_{gi:03d}.mp4"
            _concat(g, part, workdir, f"part_{tag}_{gi:03d}")
            parts.append(part)
    _concat(audio_parts, narration, workdir, f"audio_{tag}")
    effects = sfx.build_track(events, t, workdir / f"sfx_{tag}.wav", style.sfx_volume)
    ass_file = workdir / f"overlay_{tag}.ass"
    ass_file.write_text(ass.render(), encoding="utf-8")

    fonts_rel = os.path.relpath(FONT_DIR, workdir).replace("\\", "/")
    pics = parts or [silent]
    inputs = [x for f in pics for x in ("-i", f.name)] + ["-i", narration.name, "-i", effects.name]
    n, e = len(pics), len(pics) + 1  # input numbers of the narration and the sound effects
    music = _pick_music(music_dir, seed)
    if music:
        inputs += ["-stream_loop", "-1", "-i", str(music.resolve())]
        afilter = (
            f"[{n}:a]loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000,asplit=2[nar][key];"
            f"[{n + 2}:a]aresample=48000,aformat=channel_layouts=mono,volume={music_volume * 2.2:.3f},afade=t=in:d=2[m0];"
        )
        afilter += "[m0][key]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=450[mus];" if style.music_duck else "[key]anullsink;[m0]anull[mus];"
        afilter += f"[nar][{e}:a][mus]amix=inputs=3:duration=first:normalize=0,alimiter=limit=0.95[a]"
    else:
        afilter = f"[{n}:a]loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000[nar];[nar][{e}:a]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]"
    if parts:
        chain = [f"[{i}:v]settb=AVTB,setpts=PTS-STARTPTS,fps={FPS},format=yuv420p[p{i}]" for i in range(n)]
        cur = "p0"
        for i in range(1, n):
            kind = kinds[(i - 1) % len(kinds)]
            chain.append(f"[{cur}][p{i}]xfade=transition={kind}:duration={tr:.4f}:offset={group_start[i]:.4f}[x{i}]")
            cur = f"x{i}"
        vfilter = ";".join(chain) + f";[{cur}]ass={ass_file.name}:fontsdir={fonts_rel}[v]"
    else:
        vfilter = f"[0:v]ass={ass_file.name}:fontsdir={fonts_rel}[v]"
    out.parent.mkdir(parents=True, exist_ok=True)
    run(
        [*inputs, "-filter_complex", f"{vfilter};{afilter}", "-map", "[v]", "-map", "[a]",
         *VIDEO_ENC, "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-shortest", "-movflags", "+faststart", out.resolve()],
        cwd=workdir,
    )
    log.info("Rendered %s (%.1fs, %s style)", out.name, t, style.name)
    return RenderInfo(out, t, chapters)
