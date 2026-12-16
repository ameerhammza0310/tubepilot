"""One project = one topic -> long video + thumbnail + Shorts.

Every step saves its result into the project folder, so a run that stops halfway
continues where it left off. `project.json` is what the dashboard will read.
"""
from __future__ import annotations

import json
import logging
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path

from .config import Channel, Settings, slugify
from .llm import get_llm
from .media_tools import require_ffmpeg
from .render import LANDSCAPE, PORTRAIT, SCENE_PAUSE, TimelineScene, render_video
from .script import VideoScript, write_script
from .stock import Asset, StockLibrary
from .thumbnail import make_thumbnail
from .tts import Speech, Word, synthesize

log = logging.getLogger(__name__)

SHORT_MAX_SECONDS = 58.0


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


def new_project(settings: Settings, channel: Channel, topic: str) -> Project:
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

    try:
        # 1. Script ---------------------------------------------------------
        script_file = d / "script.json"
        if script_file.exists():
            script = VideoScript.from_dict(json.loads(script_file.read_text(encoding="utf-8")))
        else:
            project.status("writing", "AI is writing the script")
            llm = get_llm(settings)
            project.data["ai"] = llm.name
            script = write_script(project.data["topic"], channel, llm)
            script_file.write_text(json.dumps(script.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        project.data["title"] = script.title
        project.data["description"] = _description(script, channel)
        project.data["tags"] = script.tags

        # 2. Voice ------------------------------------------------------------
        speeches: list[Speech] = []
        for i, sc in enumerate(script.scenes):
            project.status("voice", f"scene {i + 1}/{len(script.scenes)}")
            speeches.append(_cached_speech(sc.narration, work / "voice" / f"scene_{i:03d}.wav", channel))
        project.data["voice_engine"] = speeches[0].engine

        # 3. Footage + long video ----------------------------------------------
        long_scenes = _timeline(script, speeches, StockLibrary(settings, settings.data_dir / "stock", "landscape"), channel, project, "landscape")
        project.data["credits"] = _credits(long_scenes)
        project.data["description"] = _description(script, channel, project.data["credits"])
        project.status("editing", "rendering long video")
        long_mp4 = d / "video.mp4"
        render_video(
            long_scenes, long_mp4, work / "long", LANDSCAPE, channel.accent_color, channel.caption_font,
            channel.seconds_per_visual, channel.music_dir, channel.music_volume, seed=seed,
            progress=lambda a, b: project.status("editing", f"long video scene {a}/{b}"),
        )
        project.data["outputs"]["video"] = long_mp4.name

        # 4. Thumbnail ----------------------------------------------------------
        project.status("thumbnail")
        clean = work / "long" / "video_h.mp4"  # no captions burned in
        thumb = make_thumbnail(clean if clean.exists() else long_mp4, script.thumbnail_text, d / "thumbnail.jpg", channel.accent_color)
        project.data["outputs"]["thumbnail"] = thumb.name

        # 5. Shorts -------------------------------------------------------------
        if make_shorts and script.shorts:
            stock_v = StockLibrary(settings, settings.data_dir / "stock", "portrait")
            shorts_out = []
            for k, pick in enumerate(script.shorts[: channel.shorts_per_video]):
                idx = _fit_short(pick.start, pick.end, speeches)
                project.status("shorts", f"short {k + 1}: scenes {idx[0] + 1}-{idx[-1] + 1}")
                sub = VideoScript(script.topic, pick.title, "", "", [], [script.scenes[i] for i in idx])
                scenes_v = _timeline(sub, [speeches[i] for i in idx], stock_v, channel, project, "portrait", prefix=f"s{k}")
                out = d / f"short_{k + 1}.mp4"
                render_video(
                    scenes_v, out, work / f"short_{k + 1}", PORTRAIT, channel.accent_color, channel.caption_font,
                    min(channel.seconds_per_visual, 3.5), channel.music_dir, channel.music_volume,
                    hook_text=pick.hook, seed=seed + k + 1,
                )
                shorts_out.append({"file": out.name, "title": pick.title, "scenes": [idx[0], idx[-1]]})
            project.data["outputs"]["shorts"] = shorts_out

        project.data["render_seconds"] = round(time.time() - t0)
        project.status("ready", "waiting for your review")
    except Exception as e:
        project.status("failed", f"{type(e).__name__}: {e}")
        raise
    return project


# ------------------------------------------------------------------ helpers
def _cached_speech(text: str, wav: Path, ch: Channel) -> Speech:
    meta = wav.with_suffix(".json")
    if wav.exists() and meta.exists():
        m = json.loads(meta.read_text(encoding="utf-8"))
        if m.get("text") == text:
            return Speech(wav, m["duration"], [Word(**w) for w in m["words"]], m["engine"])
    sp = synthesize(text, wav, ch.voice, ch.voice_rate)
    meta.write_text(
        json.dumps({"text": text, "duration": sp.duration, "engine": sp.engine, "words": [w.__dict__ for w in sp.words]}),
        encoding="utf-8",
    )
    return sp


def _timeline(script, speeches, stock: StockLibrary, ch: Channel, project: Project, orient: str, prefix: str = "") -> list[TimelineScene]:
    """Find footage for every scene (cached in the project so re-runs reuse the same clips)."""
    cache_file = project.dir / f"footage_{orient}{('_' + prefix) if prefix else ''}.json"
    cache = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
    out = []
    spv = ch.seconds_per_visual if orient == "landscape" else min(ch.seconds_per_visual, 3.5)
    for i, (sc, sp) in enumerate(zip(script.scenes, speeches)):
        dur = sp.duration + SCENE_PAUSE
        need = max(1, round(dur / spv))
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
        out.append(TimelineScene(sp.path, dur, sp.words, assets, sc.on_screen))
    return out


def _fit_short(start: int, end: int, speeches: list[Speech]) -> list[int]:
    idx = list(range(start, end + 1))
    while len(idx) > 1 and sum(speeches[i].duration + SCENE_PAUSE for i in idx) > SHORT_MAX_SECONDS:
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


def _description(script: VideoScript, ch: Channel, credits: list[dict] | None = None) -> str:
    parts = [script.description.strip()]
    if ch.description_footer:
        parts.append(ch.description_footer.strip())
    if credits:
        sources = sorted({c["source"].capitalize() for c in credits})
        parts.append("Footage: " + ", ".join(sources) + ".")
    return "\n\n".join(p for p in parts if p)
