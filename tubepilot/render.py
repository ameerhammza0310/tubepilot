"""The video editor: footage + narration + motion graphics + sound design -> finished MP4 (FFmpeg)."""
from __future__ import annotations

import logging
import os
import random
from dataclasses import dataclass, field
from pathlib import Path

from . import motion, sfx
from .config import FONT_DIR
from .graphics import AssBuilder, Card, parse_number
from .motion import Moment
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
    "storybook": (("fade", "dissolve", "fade", "fadeblack"), 0.8),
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
    if asset.kind == "image" and h > w and _aspect(asset.path) > 1.2:
        # a wide picture in a tall frame: the camera pans slowly across it instead of cutting its sides off
        a, b = (0.12, 0.88) if shot % 2 == 0 else (0.88, 0.12)
        vf = [f"scale=-2:{round(h * 1.04)}", f"crop={w}:{h}:x='(iw-ow)*({a}+({b - a})*t/{max(0.5, duration):.3f})':y='(ih-oh)/2'",
              f"fps={FPS}", "setsar=1", style.grade]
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


def _aspect(path: str) -> float:
    try:
        from PIL import Image

        with Image.open(path) as im:
            return im.width / max(1, im.height)
    except OSError:
        return 1.0


def _pause_score(cur: Word, nxt: Word) -> float:
    """How natural a cut between two words is: sentence ends and breaths are best."""
    gap = nxt.start - cur.end
    end = cur.text.rstrip("\"')]")
    score = 0.0
    if end.endswith((".", "!", "?")):
        score += 3
    elif end.endswith((",", ";", ":", "-")) or cur.text.endswith(("\u2014", "\u2013")):
        score += 2
    if gap >= 0.3:
        score += 2.5
    elif gap >= 0.15:
        score += 1.5
    elif gap >= 0.07:
        score += 0.5
    return score


def shot_cuts(dur: float, words: list[Word], offset: float, target: float, min_len: float) -> list[float]:
    """Where to cut a scene into shots: on natural pauses in the voice, never in the middle of a
    word, about every `target` seconds. `offset` is where the speech starts inside the scene."""
    def frame(x):
        return round(x * FPS) / FPS

    if dur < target * 1.5 or len(words) < 2:
        n = max(1, round(dur / target))
        return [frame(dur * i / n) for i in range(n + 1)]
    spots = []  # (time, score) between every pair of words
    for a, b in zip(words, words[1:]):
        spots.append((offset + (a.end + max(a.end, b.start)) / 2, _pause_score(a, b)))
    cuts, last = [0.0], 0.0
    max_len = target * 1.5
    while dur - last > max_len:
        window = [(x, sc) for x, sc in spots if last + min_len <= x <= min(last + max_len, dur - min_len)]
        if not window:
            break
        # best pause, preferring one near the ideal length
        x, _ = max(window, key=lambda w: w[1] - abs(w[0] - (last + target)) / target * 1.5)
        cuts.append(frame(x))
        last = cuts[-1]
    cuts.append(frame(dur))
    return cuts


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


_SCALE = {"thousand": "K", "million": " million", "billion": " billion", "trillion": " trillion", "percent": "%", "per": None}


def _spoken_number(words: list[Word], i: int) -> str:
    """'600%', '$2.5 trillion', '40%' ('40 percent') when words[i] starts a number worth showing."""
    tok = words[i].text.strip(".,!?;:\"'()")
    if not any(c.isdigit() for c in tok):
        return ""
    nxt = words[i + 1].text.strip(".,!?;:\"'()").lower() if i + 1 < len(words) else ""
    if nxt == "percent":
        tok += "%"
    elif _SCALE.get(nxt):
        tok += _SCALE[nxt]
    n = parse_number(tok)
    if not n or (n.value < 10 and not (n.prefix or n.suffix.strip())):
        return ""  # small bare numbers ("3 reasons") are not worth a graphic
    return tok


def _fallback_card(ass: AssBuilder, m: Moment):
    """Built-in FFmpeg graphics when HyperFrames is not available."""
    if m.kind in ("number", "word"):
        ass.card(Card("keyword", m.start, m.end, {"text": m.data.get("value") or m.data.get("text", "")}))
    elif m.kind == "subscribe":
        ass.subscribe(m.start, m.end)
    else:
        ass.card(Card(m.kind, m.start, m.end, m.data))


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
    subscribe: bool = True,
    sfx_amount: str = "normal",
) -> RenderInfo:
    workdir.mkdir(parents=True, exist_ok=True)
    W, H = size
    vertical = H > W
    rich = motion.available()  # HyperFrames motion graphics (else the built-in FFmpeg ones)
    moments: list[Moment] = []
    busy: list[tuple[float, float]] = []  # when a graphic is already on screen

    def free(a: float, b: float) -> bool:
        return all(b <= x or a >= y for x, y in busy)

    full: list[tuple[float, float]] = []  # chapter cards and hooks: nothing else on top

    def add(kind: str, a: float, b: float, data: dict | None = None):
        moments.append(Moment(kind, a, b, data or {}))
        if kind != "subscribe":
            busy.append((a - 0.2, b + 0.2))
        if kind in ("chapter", "hook"):
            full.append((a - 0.3, b + 0.3))

    last_pop = -99.0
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
    cues: list[sfx.Cue] = []
    chapters: list[tuple[float, str]] = []
    shot = 0
    t = 0.0
    chapter_no = 0

    for si, sc in enumerate(scenes):
        has_chapter = bool(sc.chapter) and style.chapter_cards and si > 0
        lead_s = CHAPTER_LEAD if has_chapter else 0.0
        dur = lead_s + sc.audio_seconds + SCENE_PAUSE
        speech_t = t + lead_s

        # --- footage: split the scene into shots, cutting where the voice pauses
        cuts = shot_cuts(dur, sc.words, lead_s, style.shot_seconds, min(1.0, style.shot_seconds * 0.55))
        n_vis = len(cuts) - 1
        for vi in range(n_vis):
            asset = sc.assets[vi % len(sc.assets)]
            tail = tr if (blend[si] and vi == n_vis - 1) else 0.0
            seg = workdir / f"seg_{tag}_{si:03d}_{vi}_{round(cuts[vi] * FPS)}{'t' if tail else ''}.mp4"
            if not seg.exists():
                render_segment(asset, cuts[vi + 1] - cuts[vi] + tail, size, seg, style, shot, seed + si * 7 + vi)
            segments.append(seg)
            groups[-1].append(seg)
            shot += 1  # a plain cut: no sound, no flash (that is how editors cut)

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
            add("chapter", t, t + lead_s, {"title": sc.chapter, "number": chapter_no})

        # --- scene graphic
        scene_end = t + dur
        g = sc.graphic or {}
        kind = g.get("type", "")
        if vertical and not rich and kind in ("list", "compare"):
            kind = ""  # too dense for vertical with the built-in graphics
        if kind in ("stat", "quote", "list", "compare"):
            s0, s1 = _card_window(kind, speech_t, scene_end, len(g.get("items", [])))
            if hook_text and s0 < 2.8:  # let the hook have the screen first, then show the graphic
                s0, s1 = 2.8, min(scene_end - 0.15, 2.8 + (s1 - s0))
            if s1 - s0 > 1.2:
                data = dict(g)
                if kind == "list":
                    data["gap"] = min(0.9, max(0.35, (s1 - s0 - 1.2) / max(1, len(g.get("items", [])[:4]))))
                add(kind, s0, s1, data)
        elif sc.on_screen:
            s0, s1 = _card_window("keyword", speech_t, scene_end)
            if hook_text:
                s0 = max(s0, 2.8)
            add("keyword", s0, s1, {"text": sc.on_screen})

        # --- numbers pop up the moment they are spoken; Shorts also slam a key word per scene
        gap_needed = 3.0 if vertical else 9.0
        for wi, w in enumerate(sc.words if style.pops else []):
            value = _spoken_number(sc.words, wi)
            a = speech_t + w.start
            if value and a - last_pop >= gap_needed and free(a, a + motion.LENGTH["number"]) and a > (2.8 if hook_text else 0):
                said = " ".join(x.text for x in sc.words[max(0, wi - 1): wi + 3])
                add("number", a, min(a + motion.LENGTH["number"], scene_end - 0.1), {"value": value, "said": said})
                last_pop = a
                break
        if vertical and sc.emphasis and style.pops:
            keys = {e.lower() for e in sc.emphasis}
            for w in sc.words:
                core = w.text.strip(".,!?;:\"'()").lower()
                a = speech_t + w.start
                if core in keys and len(core) >= 3 and not any(ch.isdigit() for ch in core) and a - last_pop >= 2.2 \
                        and a > (2.8 if hook_text else 0) and free(a, a + motion.LENGTH["word"]):
                    add("word", a, a + motion.LENGTH["word"], {"text": core, "tilt": -4 if si % 2 else 4})
                    last_pop = a
                    break

        # a new scene is a new thought: it may get a soft whoosh (the sound designer decides)
        if si > 0 and blend[si - 1]:
            cues.append(sfx.Cue(t, "transition", {"mid": tr / 2}))  # the blend is fastest half way through
        elif style.flash_cuts and si > 0 and not has_chapter:
            ass.flash(t)
            cues.append(sfx.Cue(t, "transition"))

        vt += cuts[-1]
        if blend[si]:
            groups.append([])
            group_start.append(vt)
        t += dur
        if progress:
            progress(si + 1, len(scenes))

    if hook_text:
        add("hook", 0.0, 2.6, {"text": hook_text})

    # --- the subscribe button (never spoken: a small animated graphic instead)
    if subscribe and t > 12:
        sub_len = motion.LENGTH["subscribe"]
        spots = [t - sub_len - 0.6] if vertical else [t * 0.3, t - sub_len - 1.0]
        for want in spots:
            for k in range(0, 40):  # nudge later until it does not cover another graphic
                a = want + k * 0.5
                if a + sub_len < t - 0.3 and all(a + sub_len <= x or a >= y for x, y in full):
                    add("subscribe", a, a + sub_len)
                    break

    overlay = motion.render_overlay(moments, size, accent, workdir) if rich else None
    if not overlay:
        for m in moments:
            _fallback_card(ass, m)
    cues += [sfx.Cue(m.start, m.kind, m.data) for m in moments]
    events = sfx.design(cues, vertical, sfx_amount, seed)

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
        vfilter = ";".join(chain) + ";"
        base = cur
    else:
        vfilter, base = "", "0:v"
    if overlay:
        k = sum(1 for x in inputs if x == "-i")
        inputs += ["-c:v", "libvpx-vp9", "-i", overlay.path.name]  # this decoder keeps the transparency
        vfilter += f"[{k}:v]setpts='{overlay.setpts}'[mg];[{base}][mg]overlay=eof_action=pass:format=auto[ov];"
        base = "ov"
    vfilter += f"[{base}]ass={ass_file.name}:fontsdir={fonts_rel}[v]"
    out.parent.mkdir(parents=True, exist_ok=True)
    run(
        [*inputs, "-filter_complex", f"{vfilter};{afilter}", "-map", "[v]", "-map", "[a]",
         *VIDEO_ENC, "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-shortest", "-movflags", "+faststart", out.resolve()],
        cwd=workdir,
    )
    log.info("Rendered %s (%.1fs, %s style)", out.name, t, style.name)
    return RenderInfo(out, t, chapters)
