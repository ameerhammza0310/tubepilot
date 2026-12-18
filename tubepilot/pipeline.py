"""One project = one topic -> long video + thumbnail + Shorts.

Every step saves its result into the project folder, so a run that stops halfway
continues where it left off. `project.json` is what the dashboard will read.
"""
from __future__ import annotations

import json
import logging
import shutil
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path

from .config import LOOKS, Channel, Settings, slugify
from .llm import get_llm
from .media_tools import make_preview, require_ffmpeg
from .qa import run_checks
from .render import LANDSCAPE, PORTRAIT, SCENE_PAUSE, TimelineScene, render_video
from .styles import Style, for_shorts, get_style
from . import human_voice
from .script import VideoScript, write_script
from .stock import Asset, StockLibrary
from . import outro, shorts, thumbnail
from .thumbnail import make_thumbnail
from .tts import NATURAL, Speech, VoiceUnavailable, Word, synthesize
from .animate import render as anim

log = logging.getLogger(__name__)

SHORT_MAX_SECONDS = 58.0
ANIMATED = ("motion", "whiteboard")  # looks drawn by TubePilot itself (no stock footage)
LOOK_NAMES = {"footage": "stock footage", "motion": "motion graphics", "whiteboard": "whiteboard"}


class Project:
    def __init__(self, folder: Path):
        self.dir = folder
        self.file = folder / "project.json"
        self.data = json.loads(self.file.read_text(encoding="utf-8")) if self.file.exists() else {}

    def save(self):
        self.data["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.file)

    def status(self, status: str, detail: str = ""):
        self.data["status"], self.data["detail"] = status, detail
        self.save()
        log.info("[%s] %s %s", self.dir.name, status, detail)


def new_project(settings: Settings, channel: Channel, topic: str, voice_mode: str | None = None,
                look: str | None = None) -> Project:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = settings.data_dir / "projects" / channel.id / f"{stamp}-{slugify(topic, 40)}"
    folder.mkdir(parents=True, exist_ok=True)
    p = Project(folder)
    p.data.update(
        {
            "id": folder.name,
            "channel": channel.id,
            "topic": topic,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "voice_mode": (voice_mode or channel.voice_mode).lower(),
            "look": look if look in LOOKS else channel.video_look,
            "review": "pending",  # pending | approved | rejected (set from the dashboard)
            "outputs": {},
        }
    )
    p.status("created")
    return p


def run_project(project: Project, settings: Settings, channel: Channel, make_shorts: bool = True) -> Project:
    require_ffmpeg()
    t0 = time.time()
    d = project.dir
    work = d / "work"
    seed = zlib.crc32(project.data["id"].encode()) % 10_000
    style = get_style(channel.style)
    project.data["style"] = style.name

    try:
        # 1. Script ---------------------------------------------------------
        script_file = d / "script.json"
        if script_file.exists():
            script = VideoScript.from_dict(json.loads(script_file.read_text(encoding="utf-8")))
        else:
            project.status("writing", "AI is writing the script")
            llm = get_llm(settings)
            project.data["ai"] = llm.name
            from .learn import lessons

            script = write_script(project.data["topic"], channel, llm, lessons(settings.account_id, channel.id))
            script_file.write_text(json.dumps(script.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        project.data["title"] = script.title
        project.data["description"] = _description(script, channel)
        project.data["tags"] = script.tags

        # 2. Voice ------------------------------------------------------------
        if project.data.get("voice_mode") == "human":
            missing = human_voice.missing_scenes(d, len(script.scenes))
            if missing:
                human_voice.write_teleprompter(d, script.scenes)
                project.data["missing_scenes"] = missing
                project.status("needs_voice", f"record {len(missing)} of {len(script.scenes)} scenes (see teleprompter.txt)")
                return project
            project.data.pop("missing_scenes", None)
            project.status("voice", "cleaning your recordings")
            speeches = human_voice.load(d, script.scenes, work / "voice_human")
        else:
            speeches = []
            test_mode = not (settings.gemini_api_key or settings.groq_api_key)
            for i, sc in enumerate(script.scenes):
                project.status("voice", f"scene {i + 1}/{len(script.scenes)}")
                speeches.append(_cached_speech(sc.narration, work / "voice" / f"scene_{i:03d}.wav", channel, allow_robot=test_mode))
            robotic = [i + 1 for i, sp in enumerate(speeches) if sp.engine != NATURAL]
            if robotic and not test_mode:  # quality gate: never mix voices in a real video
                raise RuntimeError(f"Scenes {robotic} do not have the natural voice")
        project.data["voice_engine"] = speeches[0].engine
        project.data["voice_engines"] = sorted({sp.engine for sp in speeches})

        # 3. The long video: stock footage, or a whole animated film ----------
        look = project.data.get("look") or channel.video_look
        if look in ANIMATED and not anim.available():
            log.warning("Animated videos need HyperFrames, which is not ready here; using stock footage")
            project.data["look_note"] = "made with stock footage: the animation engine is not installed on this server"
            look = "footage"
        project.data["look"] = look
        long_mp4 = d / "video.mp4"
        boards, anim_scenes, long_scenes = None, [], []
        if look in ANIMATED:
            anim_scenes = anim.load_scenes(script, speeches)
            boards = anim.storyboard_for(d, anim_scenes, get_llm(settings), look,
                                         progress=lambda m: project.status("editing", m))
            project.data["credits"] = []
            project.data["description"] = _description(script, channel, [])
            project.status("editing", f"{LOOK_NAMES[look]}: drawing the long video")
            # motion graphics carry simple captions (a whiteboard already writes its words on the board)
            long_captions = anim.caption_maker(anim_scenes, LANDSCAPE, anim.simple_captions(style), channel.accent_color) \
                if look == "motion" else None
            info = anim.render_animation(
                look, anim_scenes, long_mp4, work / "long", LANDSCAPE, channel.accent_color, style, boards,
                channel.music_dir, channel.music_volume, seed=seed, sfx_amount=channel.sfx_amount, captions=long_captions,
                progress=lambda m: project.status("editing", f"{LOOK_NAMES[look]}: {m}"),
            )
        else:
            long_scenes = _timeline(script, speeches, StockLibrary(settings, settings.stock_dir, "landscape"), channel, project, "landscape", style)
            project.data["credits"] = _credits(long_scenes)
            project.data["description"] = _description(script, channel, project.data["credits"])
            project.status("editing", "rendering long video")
            info = render_video(
                long_scenes, long_mp4, work / "long", LANDSCAPE, channel.accent_color, style,
                channel.music_dir, channel.music_volume, seed=seed, subscribe=channel.subscribe_prompt, sfx_amount=channel.sfx_amount,
                progress=lambda a, b: project.status("editing", f"long video scene {a}/{b}"),
            )
        project.data["outputs"]["video"] = long_mp4.name
        try:
            project.status("editing", "making a light copy for smooth playback")
            make_preview(long_mp4, d / "preview.mp4")
            project.data["outputs"]["preview"] = "preview.mp4"
        except Exception as e:  # noqa: BLE001 - the player falls back to the full file
            log.warning("Preview failed: %s", e)
        project.data["duration"] = round(info.duration, 1)
        project.data["chapters"] = [{"t": round(t, 1), "title": c} for t, c in info.chapters]
        project.data["description"] = _description(script, channel, project.data["credits"], info.chapters)

        # 4. Thumbnail ----------------------------------------------------------
        project.status("thumbnail")
        project.save()
        clean = work / "long" / f"video_h_{look if look in ANIMATED else style.name}.mp4"  # no captions burned in
        try:
            # Edited again: keep an AI picture already made for this video (only the words may change);
            # a video frame is picked again because the video changed.
            cur = next((v for v in project.data.get("thumbs", []) if v["n"] == project.data.get("thumb_current")), None)
            req = project.data.get("thumb_request") or {}
            if cur and cur.get("source") == "upload":  # the person's own finished thumbnail: keep it
                thumbnail.use_version(d, cur["n"])
            elif cur:  # edited again: keep the words, look and (AI) picture chosen for this video
                thumbnail.remake(d, settings, channel, text=cur.get("text") or script.thumbnail_text,
                                 new_picture=cur.get("source") != "ai", idea=cur.get("idea", ""))
            else:  # first time: the person's own idea, words and look (from New video), else the channel's
                thumbnail.remake(d, settings, channel, text=req.get("text") or script.thumbnail_text,
                                 idea=req.get("idea", ""), look_words=req.get("look_words") or "")
            project.data = Project(d).data  # design() saved its versions into project.json
        except Exception as e:  # noqa: BLE001 - a plain thumbnail is always possible
            log.warning("Thumbnail designer failed, using a plain one: %s", e)
            thumb = make_thumbnail(clean if clean.exists() else long_mp4, script.thumbnail_text, d / "thumbnail.jpg",
                                   channel.accent_color, look=thumbnail.channel_look(channel))
            project.data["outputs"]["thumbnail"] = thumb.name

        # 5. Shorts -------------------------------------------------------------
        # Each Short gets its own narration (hook, context, payoff) so it makes sense without the long video,
        # is made in the same look, and ends on "Watch the full video" with the long video's thumbnail.
        if make_shorts and script.shorts:
            stock_v = StockLibrary(settings, settings.stock_dir, "portrait") if look not in ANIMATED else None
            short_style = for_shorts(style)
            test_mode = not (settings.gemini_api_key or settings.groq_api_key)
            own_voice = project.data.get("voice_mode") == "human"  # their recordings: Shorts are cut from them
            llm_s = None if own_voice else get_llm(settings)
            thumb_file = d / (project.data["outputs"].get("thumbnail") or "thumbnail.jpg")
            shorts_out = []
            for k, pick in enumerate(script.shorts[: channel.shorts_per_video]):
                out = d / f"short_{k + 1}.mp4"
                sdir = work / f"short_{k + 1}"
                sdir.mkdir(parents=True, exist_ok=True)
                raw = sdir / "short_raw.mp4"
                s_seed = seed + k + 1
                project.status("shorts", f"short {k + 1}: writing it")
                plan = shorts.planned(d, k, llm_s, script, pick, channel.language) if llm_s else None
                title, hook = pick.title, pick.hook
                if plan:
                    title, hook = plan.title or pick.title, plan.hook or pick.hook
                    s_speeches = []
                    for i, sc in enumerate(plan.scenes):
                        project.status("shorts", f"short {k + 1}: voice {i + 1}/{len(plan.scenes)}")
                        s_speeches.append(_cached_speech(sc.narration, work / f"voice_short_{k + 1}" / f"scene_{i:03d}.wav", channel,
                                                         allow_robot=test_mode))
                    keep = shorts.fit(plan.scenes, s_speeches, SHORT_MAX_SECONDS - outro.SECONDS, SCENE_PAUSE)
                    s_script = VideoScript(script.topic, title, "", "", [], [plan.scenes[i] for i in keep])
                    s_speeches = [s_speeches[i] for i in keep]
                    span = "its own story"
                else:  # no AI (or their own voice): the Short is cut from the long video
                    idx = _fit_short(pick.start, pick.end, speeches, SHORT_MAX_SECONDS - outro.SECONDS)
                    s_script = VideoScript(script.topic, title, "", "", [], [script.scenes[i] for i in idx])
                    s_speeches = [speeches[i] for i in idx]
                    span = f"scenes {idx[0] + 1}-{idx[-1] + 1}"
                project.status("shorts", f"short {k + 1}: {span}")
                if look in ANIMATED:
                    s_scenes = anim.load_scenes(s_script, s_speeches)
                    if plan:
                        s_boards = anim.storyboard_for(d, s_scenes, get_llm(settings), look, name=f"storyboard_{look}_short{k + 1}.json",
                                                       progress=lambda m, k=k: project.status("shorts", f"short {k + 1}: {m}"))
                        s_boards = anim.short_boards(s_boards, list(range(len(s_boards))), hook)
                    else:
                        s_boards = anim.short_boards(boards, idx, hook)
                    anim.render_animation(
                        look, s_scenes, raw, sdir, PORTRAIT, channel.accent_color, short_style, s_boards,
                        channel.music_dir, channel.music_volume, seed=s_seed, sfx_amount=channel.sfx_amount,
                        captions=anim.caption_maker(s_scenes, PORTRAIT, short_style, channel.accent_color),
                        progress=lambda m, k=k: project.status("shorts", f"short {k + 1}: {m}"),
                    )
                else:
                    scenes_v = _timeline(s_script, s_speeches, stock_v, channel, project, "portrait", short_style,
                                         prefix=f"short{k + 1}" if plan else f"s{k}")
                    render_video(
                        scenes_v, raw, sdir, PORTRAIT, channel.accent_color, short_style,
                        channel.music_dir, channel.music_volume, subscribe=False, sfx_amount=channel.sfx_amount,
                        hook_text=hook, seed=s_seed,
                    )
                project.status("shorts", f"short {k + 1}: the full-video ending")
                try:
                    clip = outro.make(thumb_file if thumb_file.exists() else None, project.data.get("title") or script.title,
                                      channel.name, info.duration, channel.accent_color, sdir)
                    outro.attach(raw, clip, out, sdir, channel.music_dir, channel.music_volume, s_seed, short_style.sfx_volume)
                except Exception as e:  # noqa: BLE001 - a Short without its ending is still a Short
                    log.warning("Outro failed for short %d: %s", k + 1, e)
                    shutil.copy2(raw, out)
                entry = {"file": out.name, "title": title, "own_script": bool(plan)}
                if not plan:
                    entry["scenes"] = [idx[0], idx[-1]]
                shorts_out.append(entry)
            project.data["outputs"]["shorts"] = shorts_out

        try:
            project.data["checks"] = run_checks(script, speeches, long_scenes, channel, info.duration, project.data.get("voice_mode", "ai"))
        except Exception as e:  # noqa: BLE001 - checks must never break a finished video
            log.warning("Quality checks failed: %s", e)
        project.data["render_seconds"] = round(time.time() - t0)
        project.status("ready", "waiting for your review")
    except VoiceUnavailable:
        raise  # the worker puts it back in the queue to try later
    except Exception as e:
        project.status("failed", f"{type(e).__name__}: {e}")
        raise
    return project


# ------------------------------------------------------------------ helpers
def _cached_speech(text: str, wav: Path, ch: Channel, allow_robot: bool = False) -> Speech:
    meta = wav.with_suffix(".json")
    if wav.exists() and meta.exists():
        m = json.loads(meta.read_text(encoding="utf-8"))
        # Reuse only if it is the same text and voice; a robot-voice take is always redone.
        same = m.get("text") == text and m.get("voice", ch.voice) == ch.voice and m.get("rate", ch.voice_rate) == ch.voice_rate
        if same and (m["engine"] == NATURAL or allow_robot):
            return Speech(wav, m["duration"], [Word(**w) for w in m["words"]], m["engine"])
    sp = synthesize(text, wav, ch.voice, ch.voice_rate, allow_robot=allow_robot)
    meta.write_text(
        json.dumps({"text": text, "voice": ch.voice, "rate": ch.voice_rate, "duration": sp.duration, "engine": sp.engine,
                    "words": [w.__dict__ for w in sp.words]}),
        encoding="utf-8",
    )
    return sp


def _timeline(script, speeches, stock: StockLibrary, ch: Channel, project: Project, orient: str, style: Style, prefix: str = "") -> list[TimelineScene]:
    """Find footage for every scene (cached in the project so re-runs reuse the same clips)."""
    cache_file = project.dir / f"footage_{orient}{('_' + prefix) if prefix else ''}.json"
    cache = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
    out = []
    for i, (sc, sp) in enumerate(zip(script.scenes, speeches)):
        dur = sp.duration + SCENE_PAUSE
        # Unique clips per scene; fast styles reuse a clip at different moments.
        need = min(4, max(1, round(dur / max(style.shot_seconds, 3.0))))
        key = f"{i}:{sc.narration[:40]}"
        if key in cache and all(Path(a["path"]).exists() for a in cache[key]):
            assets = [Asset(**a) for a in cache[key]]
        else:
            project.status("footage", f"{orient} scene {i + 1}/{len(script.scenes)}")
            assets = []
            queries = sc.visuals or [script.topic]
            for q in range(need):
                assets += stock.find(queries[q % len(queries)], 1, ch.accent_color)
            cache[key] = [a.to_dict() for a in assets]
            cache_file.write_text(json.dumps(cache, indent=1), encoding="utf-8")
        out.append(TimelineScene(sp.path, sp.duration, sp.words, assets, sc.on_screen, sc.chapter, sc.graphic, sc.emphasis))
    return out


def _fit_short(start: int, end: int, speeches: list[Speech], limit: float = SHORT_MAX_SECONDS) -> list[int]:
    idx = list(range(start, end + 1))
    while len(idx) > 1 and sum(speeches[i].duration + SCENE_PAUSE for i in idx) > limit:
        idx.pop()
    return idx


def _credits(scenes: list[TimelineScene]) -> list[dict]:
    seen, out = set(), []
    for s in scenes:
        for a in s.assets:
            if a.source != "generated" and a.page_url not in seen:
                seen.add(a.page_url)
                out.append({"source": a.source, "url": a.page_url, "author": a.author})
    return out


def _description(script: VideoScript, ch: Channel, credits: list[dict] | None = None, chapters=None) -> str:
    parts = [script.description.strip()]
    # YouTube chapters need: first at 0:00, at least 3, each at least 10 s long.
    if chapters and len(chapters) >= 3 and all(b[0] - a[0] >= 10 for a, b in zip(chapters, chapters[1:])):
        parts.append("\n".join(f"{int(t // 60)}:{int(t % 60):02d} {c}" for t, c in chapters))
    if ch.description_footer:
        parts.append(ch.description_footer.strip())
    if credits:
        sources = sorted({c["source"].capitalize() for c in credits})
        parts.append("Footage: " + ", ".join(sources) + ".")
    return "\n\n".join(p for p in parts if p)
