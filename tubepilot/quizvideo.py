"""A quiz channel's videos: a long quiz drawn on the whiteboard (three rounds, easy to hard), quick-fire quiz
Shorts, and thumbnails that show a question nobody has answered yet."""
from __future__ import annotations

import dataclasses
import json
import logging
import random
import time
import zlib
from pathlib import Path

from . import quiz, thumbnail
from .animate import render as anim
from .config import Channel, Settings
from .llm import get_llm
from .media_tools import make_preview, require_ffmpeg
from .render import LANDSCAPE, PORTRAIT
from .script import Scene, VideoScript
from .styles import for_shorts, get_style
from .tts import NATURAL, VoiceUnavailable

log = logging.getLogger(__name__)
SHORT_SECONDS = 58.0


def _llm(settings: Settings):
    try:
        llm = get_llm(settings)
        return None if getattr(llm, "name", "") == "offline" else llm
    except Exception:  # noqa: BLE001 - every question still has its answer worked out
        return None


def _plan(project, settings: Settings, channel: Channel, short: bool, seed: int) -> dict:
    f = project.dir / "quiz.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    topic, theme = project.data.get("quiz_topic"), project.data.get("quiz_theme")
    if topic not in quiz.THEMES:
        from .store import list_projects

        recent = quiz.recent_quizzes([p for p in list_projects(settings.account_id, channel.id) if p.get("id") != project.data["id"]])
        topic, theme = quiz.next_theme(channel.quiz_topics, recent, random.Random(seed))
    if theme not in dict(quiz.THEMES[topic]):
        theme = quiz.THEMES[topic][0][0]
    project.status("writing", f"making the {topic} questions")
    plan = quiz.plan_quiz(topic, theme, channel.target_minutes, seed, _llm(settings), short=short)
    f.write_text(json.dumps(plan, indent=1, ensure_ascii=False), encoding="utf-8")
    return plan


def _voice(parts: list[dict], folder: Path, channel: Channel, test_mode: bool, status) -> tuple[list, list]:
    """Every scene's speech (question, silence to think, answer) and where its pieces are spoken."""
    from .pipeline import joined_speech

    speeches, spans = [], []
    for i, sc in enumerate(parts):
        status(f"scene {i + 1}/{len(parts)}")
        sp, sp_spans = joined_speech(sc["parts"], folder / f"scene_{i:03d}.wav", channel, allow_robot=test_mode)
        speeches.append(sp)
        spans.append(sp_spans)
    robotic = [i + 1 for i, sp in enumerate(speeches) if sp.engine != NATURAL]
    if robotic and not test_mode:
        raise RuntimeError(f"Scenes {robotic} do not have the natural voice")
    return speeches, spans


def _boards(parts: list[dict], spans: list) -> tuple[VideoScript, list[list[dict]]]:
    scenes, boards = [], []
    for sc, sp in zip(parts, spans):
        text = " ".join(p["text"] for p in sc["parts"])
        if "question" in sc:
            q = sc["question"]
            shot = {"shape": "quiz", **q, "t_count": round(sp[0][1] + q.get("breath", 0.6) + 0.15, 3), "t_reveal": sp[1][0] if len(sp) > 1 else None}
        else:
            shot = {"shape": "quizcard", **sc["card"]}
        scenes.append(Scene(text, [], chapter=sc.get("chapter", ""), graphic=shot))
        boards.append([shot])
    return VideoScript("", "", "", "", [], scenes), boards


def _render(look_size, parts, speeches, spans, out: Path, workdir: Path, channel: Channel, style, seed: int, status):
    script, boards = _boards(parts, spans)
    scenes = anim.load_scenes(script, speeches)
    return anim.render_animation(
        "whiteboard", scenes, out, workdir, look_size, channel.accent_color, dataclasses.replace(style, chapter_cards=False),
        boards, channel.music_dir, channel.music_volume * 0.8, seed=seed,
        sfx_amount=channel.sfx_amount if channel.sfx_amount != "off" else "light", captions=None, progress=status)


def _question_moments(workdir: Path, tag: str, plan: dict, parts: list[dict], spans: list) -> list[float]:
    """Moments (seconds into the video) when a question is on the board, not answered yet: the
    thumbnail candidates, the best first."""
    clock = json.loads((workdir / f"clock_{tag}.json").read_text(encoding="utf-8"))
    starts = {}
    for sh in clock["shots"]:
        starts.setdefault(sh["scene"], sh["start"])
    best = quiz.thumbnail_question(plan)
    order = [best] + [i for i, q in enumerate(plan["questions"]) if i != best and q.get("level", 1) >= 2]
    qi_scene = [i for i, sc in enumerate(parts) if "question" in sc]
    out = []
    for qi in order:
        if qi < len(qi_scene):
            si = qi_scene[qi]
            breath = parts[si]["question"].get("breath", 0.6)
            out.append(round(starts.get(si, 0) + spans[si][0][1] + breath + 1.0, 2))  # the countdown has just started
        if len(out) >= len(thumbnail.QUIZ_VARIANTS):
            break
    return out


def run(project, settings: Settings, channel: Channel, make_shorts: bool = True):
    """Make a quiz project: the long quiz (or, for a Short project, one quick round) and its Shorts."""
    require_ffmpeg()
    if not anim.available():
        raise RuntimeError("Quiz videos are drawn on the whiteboard, which needs HyperFrames on this server")
    t0 = time.time()
    d = project.dir
    work = d / "work"
    seed = zlib.crc32(project.data["id"].encode()) % 10_000
    rng = random.Random(seed)
    short_only = project.data.get("format") == "short"
    style = get_style(channel.style)
    test_mode = not (settings.gemini_api_key or settings.groq_api_key)
    project.data["look"] = "quiz"
    try:
        plan = _plan(project, settings, channel, short_only, seed)
        project.data["quiz"] = {"topic": plan["topic"], "theme": plan["theme"], "questions": len(plan["questions"])}
        title, tagline, desc = quiz.titles(plan, rng, channel.for_kids)
        project.data.update(title=project.data.get("title") or title, thumbnail_text=tagline,
                            tags=[plan["topic"], "quiz", plan["name"].lower(), "trivia", "brain test",
                                  "general knowledge" if plan["topic"] == "geography" else "mental math"])
        parts = quiz.scene_parts(plan, channel.for_kids)

        if short_only:  # one quick round, made for the Shorts feed
            project.status("voice", "the quick round")
            speeches, spans = _voice(parts, work / "voice", channel, test_mode, lambda m: project.status("voice", m))
            out = d / "short_1.mp4"
            project.status("editing", "drawing the quick round")
            _render(PORTRAIT, parts, speeches, spans, out, work / "short_1", channel, for_shorts(style), seed,
                    lambda m: project.status("editing", m))
            project.data["outputs"]["shorts"] = [{"file": out.name, "title": project.data["title"], "own_script": True}]
            project.data["description"] = desc
            project.data["duration"] = round(sum(sp.duration + 0.35 for sp in speeches), 1)
        else:
            project.status("voice", "reading the questions")
            speeches, spans = _voice(parts, work / "voice", channel, test_mode, lambda m: project.status("voice", m))
            project.data["voice_engine"] = speeches[0].engine
            long_mp4 = d / "video.mp4"
            project.status("editing", "whiteboard quiz: drawing")
            info = _render(LANDSCAPE, parts, speeches, spans, long_mp4, work / "long", channel, style, seed,
                           lambda m: project.status("editing", f"whiteboard quiz: {m}"))
            project.data["outputs"]["video"] = long_mp4.name
            try:
                make_preview(long_mp4, d / "preview.mp4")
                project.data["outputs"]["preview"] = "preview.mp4"
            except Exception as e:  # noqa: BLE001
                log.warning("Preview failed: %s", e)
            project.data["duration"] = round(info.duration, 1)
            project.data["chapters"] = [{"t": round(t, 1), "title": c} for t, c in info.chapters]
            chapters = info.chapters
            body = [desc]
            if len(chapters) >= 3 and all(b[0] - a[0] >= 10 for a, b in zip(chapters, chapters[1:])):
                body.append("\n".join(f"{int(t // 60)}:{int(t % 60):02d} {c}" for t, c in chapters))
            if channel.description_footer:
                body.append(channel.description_footer.strip())
            project.data["description"] = "\n\n".join(body)

            # the thumbnail: a question on the board, not answered yet, and a tagline
            project.status("thumbnail")
            try:
                clean = work / "long" / "video_h_whiteboard.mp4"
                moments = _question_moments(work / "long", "h_whiteboard", plan, parts, spans)
                lines = [tagline] + [x for x in quiz.taglines(plan, rng) if x != tagline]
                from . import thumbtest

                options = [{**v, "traits": [f"band:{v['band']}", f"tone:{v['tone']}"]} for v in thumbnail.QUIZ_VARIANTS]
                made = thumbnail.quiz_versions(d, clean if clean.exists() else long_mp4, moments, lines, channel.accent_color,
                                               thumbtest.rank(settings.account_id, channel.id, options))
                project.data = type(project)(d).data  # quiz_versions saved the versions into project.json
                project.data["thumb_test"] = {"variants": [m["n"] for m in made], "started": None, "results": {}}
            except Exception as e:  # noqa: BLE001
                log.warning("Quiz thumbnail failed, using a plain frame: %s", e)
                thumbnail.make_thumbnail(long_mp4, tagline, d / "thumbnail.jpg", channel.accent_color)
                project.data["outputs"]["thumbnail"] = "thumbnail.jpg"

            # Shorts: new quick rounds on the same subject, each ending on "watch the full quiz"
            if make_shorts and channel.shorts_per_video:
                from . import outro

                thumb_file = d / "thumbnail.jpg"
                shorts_out = []
                for k in range(channel.shorts_per_video):
                    sdir = work / f"short_{k + 1}"
                    project.status("shorts", f"short {k + 1}: questions")
                    sfile = d / f"quiz_short_{k + 1}.json"
                    if sfile.exists():
                        splan = json.loads(sfile.read_text(encoding="utf-8"))
                    else:
                        splan = quiz.plan_quiz(plan["topic"], plan["theme"], 1, seed + 101 * (k + 1), None, short=True)
                        sfile.write_text(json.dumps(splan, indent=1), encoding="utf-8")
                    sparts = quiz.scene_parts(splan, channel.for_kids)
                    s_speeches, s_spans = _voice(sparts, work / f"voice_short_{k + 1}", channel, test_mode,
                                                 lambda m, k=k: project.status("shorts", f"short {k + 1}: voice {m}"))
                    raw = sdir / "short_raw.mp4"
                    _render(PORTRAIT, sparts, s_speeches, s_spans, raw, sdir, channel, for_shorts(style), seed + k + 1,
                            lambda m, k=k: project.status("shorts", f"short {k + 1}: {m}"))
                    out = d / f"short_{k + 1}.mp4"
                    try:
                        clip = outro.make(thumb_file if thumb_file.exists() else None, project.data["title"], channel.name,
                                          info.duration, channel.accent_color, sdir)
                        outro.attach(raw, clip, out, sdir, channel.music_dir, channel.music_volume, seed + k + 1,
                                     for_shorts(style).sfx_volume)
                    except Exception as e:  # noqa: BLE001
                        log.warning("Outro failed for quiz short %d: %s", k + 1, e)
                        import shutil

                        shutil.copy2(raw, out)
                    s_title, _tag, _desc = quiz.titles(splan, random.Random(seed + k), channel.for_kids)
                    shorts_out.append({"file": out.name, "title": s_title, "own_script": True})
                project.data["outputs"]["shorts"] = shorts_out
        project.data["render_seconds"] = round(time.time() - t0)
        project.status("ready", "waiting for your review")
    except VoiceUnavailable:
        raise
    except Exception as e:
        project.status("failed", f"{type(e).__name__}: {e}")
        raise
    return project
