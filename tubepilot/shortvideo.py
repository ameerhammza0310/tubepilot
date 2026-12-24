"""A Short made on its own (a channel's daily Shorts, or a Shorts-only channel): its own topic and script,
in the look that suits it, with no long video behind it."""
from __future__ import annotations

import json
import logging
import time
import zlib

from . import editorial, shorts
from .animate import render as anim
from .config import Channel, Settings
from .llm import get_llm
from .media_tools import require_ffmpeg
from .render import PORTRAIT, SCENE_PAUSE, render_video
from .stock import StockLibrary
from .styles import for_shorts, get_style
from .tts import NATURAL, VoiceUnavailable

log = logging.getLogger(__name__)
LIMIT = 58.0


def run(project, settings: Settings, channel: Channel):
    from .pipeline import ANIMATED, LOOK_NAMES, _cached_speech, _timeline, resolve_look

    require_ffmpeg()
    t0 = time.time()
    d = project.dir
    work = d / "work"
    seed = zlib.crc32(project.data["id"].encode()) % 10_000
    style = for_shorts(get_style(channel.style))
    test_mode = not (settings.gemini_api_key or settings.groq_api_key)
    try:
        f = d / "short_script.json"
        if f.exists():
            raw = json.loads(f.read_text(encoding="utf-8"))
            plan, meta = shorts.ShortScript.from_dict(raw), raw.get("meta", {})
        else:
            project.status("writing", "AI is writing the Short")
            from .learn import lessons

            llm = get_llm(settings)
            brief = editorial.prepare(project, channel, settings, llm)
            got = shorts.write_solo(llm, project.data["topic"], channel, lessons(settings.account_id, channel.id), brief)
            if not got:
                raise RuntimeError("A Short on its own needs the AI writer: add a Gemini or Groq key in Settings")
            plan, meta = got
            f.write_text(json.dumps({**plan.to_dict(), "meta": meta}, indent=1, ensure_ascii=False), encoding="utf-8")
        script = plan.as_video_script(project.data["topic"])
        project.data.update(title=plan.title, description=meta.get("description", ""), tags=meta.get("tags", []))

        speeches = []
        for i, sc in enumerate(script.scenes):
            project.status("voice", f"scene {i + 1}/{len(script.scenes)}")
            speeches.append(_cached_speech(sc.narration, work / "voice" / f"scene_{i:03d}.wav", channel, allow_robot=test_mode,
                                           say=sc.say))
        if any(sp.engine != NATURAL for sp in speeches) and not test_mode:
            raise RuntimeError("Some scenes do not have the natural voice")
        keep = shorts.fit(script.scenes, speeches, LIMIT, SCENE_PAUSE)
        script.scenes = [script.scenes[i] for i in keep]
        speeches = [speeches[i] for i in keep]

        look = resolve_look(project, settings, channel, script)
        if look in ANIMATED and not anim.available():
            look = "footage"
            project.data["look_note"] = "made with stock footage: the animation engine is not installed on this server"
        project.data["look"] = look
        out = d / "short_1.mp4"
        sdir = work / "short_1"
        sdir.mkdir(parents=True, exist_ok=True)
        status = lambda m: project.status("editing", f"{LOOK_NAMES[look]}: {m}")  # noqa: E731
        if look in ANIMATED:
            scenes = anim.load_scenes(script, speeches)
            boards = anim.storyboard_for(d, scenes, get_llm(settings), look, name=f"storyboard_{look}_solo.json", progress=status)
            boards = anim.short_boards(boards, list(range(len(boards))), plan.hook)
            info = anim.render_animation(look, scenes, out, sdir, PORTRAIT, channel.accent_color, style, boards,
                                         channel.music_dir, channel.music_volume, seed=seed, sfx_amount=channel.sfx_amount,
                                         captions=anim.caption_maker(scenes, PORTRAIT, style, channel.accent_color),
                                         progress=status)
            project.data["credits"] = []
        else:
            scenes_v = _timeline(script, speeches, StockLibrary(settings, settings.stock_dir, "portrait"), channel, project,
                                 "portrait", style, prefix="solo")
            project.status("editing", "rendering the Short")
            info = render_video(scenes_v, out, sdir, PORTRAIT, channel.accent_color, style, channel.music_dir,
                                channel.music_volume, subscribe=False, sfx_amount=channel.sfx_amount, hook_text=plan.hook, seed=seed)
            from .pipeline import _credits

            project.data["credits"] = _credits(scenes_v)
            if project.data["credits"]:
                sources = sorted({c["source"].capitalize() for c in project.data["credits"]})
                project.data["description"] = (project.data["description"] + "\n\nFootage: " + ", ".join(sources) + ".").strip()
        if channel.description_footer:
            project.data["description"] = (project.data["description"] + "\n\n" + channel.description_footer.strip()).strip()
        project.data["duration"] = round(info.duration, 1)
        project.data["outputs"]["shorts"] = [{"file": out.name, "title": plan.title, "own_script": True}]
        project.data["checks"] = editorial.checks(project.data)
        if project.data.get("research") and len(keep) != len(plan.scenes):
            project.data["checks"].append({"level": "bad", "area": "research",
                                           "text": "A scene was cut for length. Check the remaining context."})
        project.data["render_seconds"] = round(time.time() - t0)
        project.status("ready", "waiting for your review")
    except VoiceUnavailable:
        raise
    except Exception as e:
        project.status("failed", f"{type(e).__name__}: {e}")
        raise
    return project
