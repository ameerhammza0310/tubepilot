"""Animated videos (TubePilot 2.0): a whiteboard film or a premium motion-graphics film, rendered whole by
HyperFrames. The storyboard and the clock decide every time once; the picture and every sound are built
from those same numbers, so a sound always lands with the thing it belongs to."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .. import motion, sfx
from ..media_tools import FPS, VIDEO_ENC, run
from ..render import RenderInfo, _pick_music
from . import premium, storyboard, timeline, whiteboard

log = logging.getLogger(__name__)

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "anim"
LOOKS = ("whiteboard", "motion")
RENDER_TIMEOUT = 3 * 60 * 60


@dataclass
class AnimScene:
    """What the director and the clock need from one scene of the script."""
    audio: Path
    audio_seconds: float
    words: list  # tts.Word, times relative to the scene's audio
    narration: str
    chapter: str = ""
    graphic: dict = field(default_factory=dict)
    on_screen: str = ""
    emphasis: list[str] = field(default_factory=list)


def available() -> bool:
    return motion.available()


# ------------------------------------------------------------------ the picture
def _page(css: str, body: str, runtime: str, spec: dict, size, duration: float) -> str:
    w, h = size
    return f"""<!doctype html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width={w}, height={h}">
<script src="gsap.min.js"></script>
<style>{css}</style></head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{duration:.3f}" data-width="{w}" data-height="{h}" data-fps="{FPS}">
{body}
</div>
<script>
const SPEC = {json.dumps(spec, separators=(",", ":"))};
{runtime}
</script>
</body></html>
"""


def write_project(look: str, clock: timeline.Clock, size, accent: str, out_dir: Path, seed: int = 0,
                  caption_space: bool = False):
    """Write the HyperFrames project for the film. Returns the sound events."""
    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "assets").mkdir(parents=True)
    engine = premium if look == "motion" else whiteboard
    css, body, runtime, spec, events, files = engine.build(clock, size, accent, seed, caption_space)
    for f in files:
        if f.startswith("fonts:"):
            from ..config import FONT_DIR
            shutil.copy2(FONT_DIR / f[6:], out_dir / "assets" / f[6:])
        elif f.startswith("make:grain"):
            premium.grain_png(out_dir / "assets" / f[5:])
        else:
            shutil.copy2(ASSETS / f, out_dir / "assets" / f)
    gsap = motion.MOTION_DIR / "node_modules" / "gsap" / "dist" / "gsap.min.js"
    shutil.copy2(gsap, out_dir / "gsap.min.js")
    (out_dir / "index.html").write_text(_page(css, body, runtime, spec, size, clock.duration), encoding="utf-8")
    return events


def render_picture(project: Path, out: Path, start: float | None = None, end: float | None = None, draft: bool = False):
    env = {**os.environ, **motion.QUIET_ENV, **motion._browser_env()}
    cmd = [str(motion._bin()), "render", "--format", "mp4", "--fps", str(FPS), "--crf", "19", "--max-bitrate", "12M", "--output", str(out.resolve())]
    if draft:
        cmd += ["--quality", "draft"]
    if start is not None:
        cmd += ["--start", f"{start:.3f}"]
    if end is not None:
        cmd += ["--end", f"{end:.3f}"]
    out.unlink(missing_ok=True)
    p = subprocess.run(cmd, cwd=project, env=env, capture_output=True, text=True, timeout=RENDER_TIMEOUT)
    if p.returncode != 0 or not out.exists():
        tail = re.sub(r"\x1b\[[0-9;]*m", "", (p.stderr or p.stdout or ""))[-2000:]
        raise RuntimeError(f"HyperFrames could not render the animation:\n{tail}")
    return out


# ------------------------------------------------------------------ the sound
def _read_audio(path: Path) -> np.ndarray:
    """Any audio file as 48 kHz mono float."""
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(sfx.SR), "-"],
                       capture_output=True)
    if p.returncode != 0:
        raise RuntimeError(f"cannot read {path.name}: {p.stderr.decode(errors='ignore')[-300:]}")
    return np.frombuffer(p.stdout, dtype="<f4").astype(np.float64)


def narration_track(scenes: list[AnimScene], clock: timeline.Clock, out: Path) -> Path:
    """Every scene's voice placed exactly where the clock says it starts (frame-exact, no drift)."""
    track = np.zeros(int((clock.duration + 0.5) * sfx.SR))
    for sc, t in zip(scenes, clock.speech_starts):
        sfx.place(track, _read_audio(sc.audio), t)
    return sfx.write_wav(track[: int(clock.duration * sfx.SR)], out)


# sounds that feel alike: the ear hears them as the same sound, so they need more room between them
FAMILY = {"whoosh_soft": "air", "whoosh_fast": "air", "whoosh_deep": "air", "swell": "air", "riser": "air",
          "pop": "pop", "pop_high": "pop", "pop_low": "pop", "blip": "pop", "tick": "tick", "click": "tick",
          "hit_soft": "hit", "impact": "hit", "boom": "hit"}
# (fewest seconds between any two sounds, between two of a family, between two whooshes, lowest priority kept)
BUDGET = {"normal": (1.9, 3.5, 8.0, 3), "light": (3.2, 6.0, 14.0, 5)}


def direct_sounds(events: list[tuple], amount: str) -> list[tuple]:
    """Choose which of the sounds the picture asked for are really played. Not every move and not every
    element gets one: the most meaningful win (a chapter opening, money arriving, a number landing), each
    sound gets room around it, alike sounds are spread further apart, and whooshes are rare."""
    if amount not in BUDGET:
        return []
    gap, fam_gap, air_gap, floor = BUDGET[amount]

    def prio(ev):
        return ev[3] if len(ev) > 3 else 5

    kept: list[tuple] = []
    for ev in sorted((ev for ev in events if prio(ev) >= floor), key=lambda ev: (-prio(ev), ev[0])):
        t, fam = ev[0], FAMILY.get(ev[1], ev[1])
        ok = True
        for k in kept:
            dt = abs(k[0] - t)
            kfam = FAMILY.get(k[1], k[1])
            if dt < 0.09 or dt < gap or (kfam == fam and dt < fam_gap) or (fam == kfam == "air" and dt < air_gap):
                ok = False
                break
        if ok:
            kept.append(ev)
    return sorted(kept, key=lambda ev: ev[0])


def effects_track(events, duration: float, out: Path, volume: float, amount: str, seed: int) -> Path:
    """The marker, the page turns and any other sound the engine asked for, at its exact time."""
    track = np.zeros(int((duration + 2) * sfx.SR))
    if amount != "off":
        rng = np.random.default_rng(seed)
        marker = 0.75 if amount == "light" else 1.0
        for ev in events:
            kind, t = ev[1], ev[0]
            if kind == "marker":
                sfx.place(track, sfx.marker_stroke(ev[2], ev[3], rng), t, marker)
            elif kind == "marker_fill":
                sfx.place(track, sfx.marker_fill(ev[2], rng), t, marker)
        # a page turn is a soft whoosh, but it has to win its place like any other sound
        designed = [(ev[0] - 0.3, "whoosh_soft", 0.45, 3, "onset") if ev[1] == "pan" else ev for ev in events]
        # a quiz's countdown ticks and answer ding belong to the format: always played
        always = [ev for ev in designed if len(ev) > 4 and ev[4] == "always" and ev[1] in sfx.SOUNDS]
        kept = direct_sounds([ev for ev in designed if ev[1] in sfx.SOUNDS and ev not in always], amount) + always
        for ev in kept:
            t, name = ev[0], ev[1]
            gain = (ev[2] if len(ev) > 2 else 1.0) * float(rng.uniform(0.88, 1.08))
            snd = sfx.sound(name, float(rng.choice(sfx.PITCHES)))
            if len(ev) > 4 and ev[4] == "peak":  # a whoosh peaks on the move's fastest frame
                t -= sfx.peak_time(snd)
            sfx.place(track, snd, t, gain)
    return sfx.write_wav(track[: int(duration * sfx.SR)], out, volume)


def _mix(picture: Path, narration: Path, effects: Path, out: Path, workdir: Path, music_dir: str, music_volume: float,
         duck: bool, seed: int, ass_file: Path | None = None):
    inputs = ["-i", str(picture.resolve()), "-i", str(narration.resolve()), "-i", str(effects.resolve())]
    music = _pick_music(music_dir, seed)
    if music:
        inputs += ["-stream_loop", "-1", "-i", str(music.resolve())]
        af = ("[1:a]loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000,asplit=2[nar][key];"
              f"[3:a]aresample=48000,aformat=channel_layouts=mono,volume={music_volume * 2.2:.3f},afade=t=in:d=2[m0];")
        af += "[m0][key]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=450[mus];" if duck else "[key]anullsink;[m0]anull[mus];"
        af += "[nar][2:a][mus]amix=inputs=3:duration=first:normalize=0,alimiter=limit=0.95[a]"
    else:
        af = "[1:a]loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000[nar];[nar][2:a]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]"
    if ass_file:
        from ..config import FONT_DIR
        fonts_rel = os.path.relpath(FONT_DIR, workdir).replace("\\", "/")
        graph = f"[0:v]ass={ass_file.name}:fontsdir={fonts_rel}[v];{af}"
        video = ["-map", "[v]", *VIDEO_ENC]
    else:
        graph = af
        video = ["-map", "0:v", "-c:v", "copy"]
    out.parent.mkdir(parents=True, exist_ok=True)
    run([*inputs, "-filter_complex", graph, *video, "-map", "[a]", "-c:a", "aac", "-b:a", "192k", "-ac", "2",
         "-shortest", "-movflags", "+faststart", out.resolve()], cwd=workdir)


# ------------------------------------------------------------------ the whole film
def render_animation(
    look: str,
    scenes: list[AnimScene],
    out: Path,
    workdir: Path,
    size: tuple[int, int],
    accent: str,
    style,
    boards: list[list[dict]],
    music_dir: str = "",
    music_volume: float = 0.08,
    seed: int = 0,
    sfx_amount: str = "normal",
    captions=None,
    progress=None,
) -> RenderInfo:
    """Render a storyboarded film. `captions` is an optional callable(clock) -> .ass text (Shorts)."""
    if not available():
        raise RuntimeError(f"Animated videos need HyperFrames: {motion.status()}")
    workdir.mkdir(parents=True, exist_ok=True)
    W, H = size
    tag = f"{'v' if H > W else 'h'}_{look}"
    clock = timeline.build(scenes, boards, style.chapter_cards, min_shot=1.8 if look == "motion" else timeline.MIN_SHOT)
    if progress:
        progress("drawing the storyboard")
    project = workdir / f"film_{tag}"
    events = write_project(look, clock, size, accent, project, seed, caption_space=captions is not None)
    (workdir / f"clock_{tag}.json").write_text(json.dumps(
        {"duration": clock.duration, "shots": [{"scene": s.scene, "shape": s.shape, "start": s.start, "end": s.end,
                                                "times": s.times} for s in clock.shots]}, indent=1), encoding="utf-8")
    if progress:
        progress(f"rendering {clock.duration / 60:.1f} minutes of animation")
    log.info("Rendering a %.1fs %s film (%d shots) with HyperFrames", clock.duration, look, len(clock.shots))
    picture = render_picture(project, workdir / f"video_{tag}.mp4")
    narration = narration_track(scenes, clock, workdir / f"narration_{tag}.wav")
    effects = effects_track(events, clock.duration, workdir / f"sfx_{tag}.wav", style.sfx_volume, sfx_amount,
                            seed or zlib.crc32(look.encode()))
    ass_file = None
    if captions:
        ass_file = workdir / f"captions_{tag}.ass"
        ass_file.write_text(captions(clock), encoding="utf-8")
    if progress:
        progress("mixing voice, sound and music")
    _mix(picture, narration, effects, out, workdir, music_dir, music_volume, style.music_duck, seed, ass_file)
    log.info("Rendered %s (%.1fs, %s)", out.name, clock.duration, look)
    return RenderInfo(out, clock.duration, clock.chapters)


def load_scenes(script, speeches) -> list[AnimScene]:
    return [AnimScene(sp.path, sp.duration, sp.words, sc.narration, sc.chapter, sc.graphic or {}, sc.on_screen, sc.emphasis)
            for sc, sp in zip(script.scenes, speeches)]


# ------------------------------------------------------------------ storyboards
def storyboard_for(folder: Path, scenes: list[AnimScene], llm, look: str, progress=None, name: str = "") -> list[list[dict]]:
    """The film's storyboard, kept in the project so a remake reuses it (made again if the script or the
    director changed)."""
    path = folder / (name or f"storyboard_{look}.json")
    ver = [storyboard.VERSION, look] + ([storyboard.LOOK_VERSION[look]] if look in storyboard.LOOK_VERSION else [])
    key = hashlib.sha1(json.dumps(ver + [s.narration for s in scenes]).encode()).hexdigest()[:16]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("key") == key:
            boards = [[x for x in (storyboard.clean_shot(sh) for sh in shots) if x] for shots in data["boards"]]
            if len(boards) == len(scenes) and all(boards):
                return boards
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if progress:
        progress("planning every drawing with the voice")
    boards = storyboard.plan(scenes, llm, look)
    path.write_text(json.dumps({"key": key, "look": look, "boards": boards}, indent=1, ensure_ascii=False), encoding="utf-8")
    return boards


def short_boards(boards: list[list[dict]], idx: list[int], hook: str) -> list[list[dict]]:
    """The storyboard for a Short made of scenes idx: no chapter titles, and the hook written first."""
    out = []
    for n, i in enumerate(idx):
        shots = [dict(s) for s in boards[i]]
        if len(shots) > 1 and shots[0]["shape"] == "title" and not shots[0].get("from"):
            shots = shots[1:]  # a chapter title: a Short has no chapters
            shots[0]["from"] = ""
        out.append(shots)
    if hook and out:  # the next shot has no anchor word, so the hook gets a fair share of the first scene
        out[0] = [{"shape": "title", "from": "", "text": hook[:48], "key": "", "hook": True}] + out[0]
    return out


def simple_captions(style):
    """Simple subtitle-line captions for long animated films: the whole line shows and the spoken word turns yellow."""
    import dataclasses

    return dataclasses.replace(style, captions="lower", caption_words=min(style.caption_words, 7) if style.captions == "lower" else 6,
                               caption_upper=False, caption_scale=0.07, caption_box=True,
                               caption_karaoke=True)


def caption_maker(scenes: list[AnimScene], size, style, accent: str):
    """Word-by-word captions, placed under the pictures (the film keeps that strip free for them)."""
    from ..graphics import AssBuilder
    from ..tts import Word

    def make(clock: timeline.Clock) -> str:
        ass = AssBuilder(size[0], size[1], style, accent)
        for sc, t in zip(scenes, clock.speech_starts):
            ass.captions([Word(w.text, w.start + t, w.end + t) for w in sc.words], {e.lower() for e in sc.emphasis})
        return ass.render()

    return make

