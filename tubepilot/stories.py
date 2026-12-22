"""Kids story channels: picture-book stories with a new AI painting for every scene.

A channel keeps a series bible (the art style, the characters with their fixed looks, and the stories told so
far), so every episode looks like the same show and never repeats a story. Each story has a gentle lesson for the
channel's age group. One storyteller reads the whole story (the characters never talk in their own voices, and
nobody in the pictures is drawn talking), the pictures move slowly, and read-along captions light up each word.

Long stories get Shorts cut from their opening (with the "watch the full story" ending); a Shorts-only channel
gets tiny stories made for the vertical screen.
"""
from __future__ import annotations

import json
import logging
import re
import time
import zlib
from dataclasses import replace
from pathlib import Path

from . import languages
from .config import Channel, Settings, account_dir
from .imagegen import UsedUp, Busy
from .llm import get_llm
from .media_tools import make_preview, require_ffmpeg
from .render import LANDSCAPE, PORTRAIT, SCENE_PAUSE, TimelineScene, render_video
from .stock import Asset
from .styles import get_style
from .tts import NATURAL, VoiceUnavailable

log = logging.getLogger(__name__)

ART = ("soft watercolour and gouache children's picture-book illustration, warm pastel colours, gentle light, "
       "cute rounded friendly characters, simple clean background")
SHORT_LIMIT = 55.0
SAFE = ("Gentle and kind: no violence, no scary monsters, no danger without a happy ending, no bullying that is "
        "rewarded, no brands, no real people, no famous characters from films, books or TV (make up your own), "
        "nothing that copies an existing story's characters. Every story ends warm and safe.")


# ------------------------------------------------------------------ the series bible
def _bible_file(aid: str, ch: Channel) -> Path:
    d = account_dir(aid) / "stories"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{re.sub(r'[^a-z0-9_-]', '', ch.id.lower()) or 'channel'}.json"


def bible(aid: str, ch: Channel) -> dict:
    f = _bible_file(aid, ch)
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    data.setdefault("art", ch.story_style.strip() or ART)
    data.setdefault("cast", [])
    data.setdefault("told", [])
    if ch.story_style.strip():
        data["art"] = ch.story_style.strip()
    return data


def save_bible(aid: str, ch: Channel, data: dict):
    data["told"] = data["told"][-60:]
    data["cast"] = data["cast"][:12]
    _bible_file(aid, ch).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def _cast_text(b: dict) -> str:
    if not b["cast"]:
        return "(no characters yet: invent a lovable main character and up to two friends; they will return in later episodes)"
    return "\n".join(f"- {c['name']}: {c.get('kind', '')}, looks: {c.get('look', '')}" for c in b["cast"])


TOPIC_PROMPT = """You plan episodes of a children's story channel on YouTube.
CHANNEL: {niche}
CHILDREN'S AGE: {age}
RECURRING CHARACTERS:
{cast}
STORIES ALREADY TOLD (never repeat these): {told}

Invent ONE new {length} story for this show: a fresh situation, a gentle problem the characters solve, and a
simple lesson (sharing, honesty, trying again, kindness, being brave, patience, friendship, curiosity...).
{safe}
Reply with JSON only: {{"topic": "one sentence: who, what happens, the lesson"}}"""


def next_topic(aid: str, ch: Channel, settings: Settings, short: bool = False) -> str | None:
    llm = get_llm(settings)
    if getattr(llm, "name", "") == "offline":
        return None
    b = bible(aid, ch)
    told = "; ".join(t.get("title", "") for t in b["told"][-25:]) or "none yet"
    try:
        out = llm.complete_json(TOPIC_PROMPT.format(niche=ch.niche, age=ch.story_age, cast=_cast_text(b), told=told,
                                                    length="very short (under one minute)" if short else "bedtime",
                                                    safe=SAFE), temperature=0.95)
        topic = re.sub(r"\s+", " ", str(out.get("topic", ""))).strip()
        return topic[:240] or None
    except Exception as e:  # noqa: BLE001
        log.warning("Story idea failed: %s", e)
        return None


# ------------------------------------------------------------------ the story
STORY_PROMPT = """Write a children's picture-book story to be read aloud on YouTube.
STORY IDEA: {topic}
CHANNEL: {niche}
CHILDREN'S AGE: {age} (use words they know; short sentences)
LENGTH: about {words} words of reading in total, in {scenes} scenes
RECURRING CHARACTERS (keep their names and looks exactly):
{cast}
{language}
{safe}

Write it like a good bedtime story: a warm opening line, a small problem, a few tries, a happy ending, and the lesson
said gently in the last scene (never preachy).
ONE storyteller reads the whole story. Tell it as narration: the characters do not have speaking parts. When a
character says something, the storyteller tells it in a few words ("Pip told his friends he was sorry"); at most
one or two tiny quoted lines in the whole story.
Each scene is ONE picture: 1-3 sentences (8-14 seconds of reading).

For every scene give:
- "picture": what the illustration shows (who, doing what, where, the mood), 1-2 sentences. Show the characters
  acting and feeling (smiling, looking, reaching, hugging), not talking; no speech bubbles, no text in it
- "text": the storyteller's reading for this scene
Also give:
- "title": under 70 characters, appealing to parents and kids (e.g. "Pip and the Lost Kite | Bedtime Story for Kids")
- "thumbnail_text": 2-4 big words for the thumbnail
- "cover": the thumbnail picture (the main character's face big and expressive, the story's key object)
- "description": 2 sentences for parents (what happens and the lesson)
- "tags": 6-10 search phrases
- "lesson": the lesson in a few words
- "new_characters": characters that are NEW in this story and may come back:
  [{{"name": "", "kind": "a small blue penguin", "look": "fixed visual details: colours, clothes"}}]

Reply with JSON only: {{"title": "", "thumbnail_text": "", "cover": "", "description": "", "tags": [""], "lesson": "",
"new_characters": [], "scenes": [{{"picture": "", "text": ""{say}}}]}}"""


def write_story(llm, topic: str, ch: Channel, b: dict, short: bool) -> dict:
    minutes = 0.75 if short else max(3.0, min(10.0, ch.target_minutes))
    words = round(minutes * 125)
    scenes = max(4, round(minutes * 60 / 11))
    prompt = STORY_PROMPT.format(topic=topic, niche=ch.niche, age=ch.story_age, words=words, scenes=scenes,
                                 cast=_cast_text(b), language=languages.rules(ch.language, "text"), safe=SAFE,
                                 say=languages.say_field(ch.language))
    last = None
    for attempt in range(3):
        try:
            data = llm.complete_json(prompt, temperature=0.85)
            story = _clean(data, ch.language)
            n_words = sum(len(sc["text"].split()) for sc in story["scenes"])
            if len(story["scenes"]) >= (3 if short else 6) and n_words >= words * 0.55:
                languages.fill_say(llm, ch.language, story["scenes"], text_of=lambda sc: sc["text"],
                                   get=lambda sc: sc.get("say"), put=lambda sc, v: sc.__setitem__("say", v))
                return story
            last = f"too short ({len(story['scenes'])} scenes, {n_words} words)"
        except Exception as e:  # noqa: BLE001
            last = str(e)
        log.warning("Story attempt %d rejected: %s", attempt + 1, last)
    raise RuntimeError(f"The AI could not write the story: {last}")


def _clean(data: dict, lang: str = "en") -> dict:
    scenes = []
    for sc in data.get("scenes") or []:
        if not isinstance(sc, dict):
            continue
        said = sc.get("text") or " ".join(str(p.get("text", "")) for p in sc.get("parts") or [] if isinstance(p, dict))
        text = re.sub(r"\s+", " ", str(said)).strip()
        if text:
            scene = {"picture": str(sc.get("picture", ""))[:400], "text": text[:700]}
            say = languages.clean_say(lang, sc.get("say"), scene["text"])
            if say:
                scene["say"] = say
            scenes.append(scene)
    return {
        "title": re.sub(r"\s+", " ", str(data.get("title", ""))).strip()[:95] or "A Bedtime Story",
        "thumbnail_text": str(data.get("thumbnail_text", "")).strip()[:40],
        "cover": str(data.get("cover", ""))[:400],
        "description": str(data.get("description", "")).strip()[:600],
        "tags": [str(t)[:40] for t in data.get("tags") or [] if str(t).strip()][:10],
        "lesson": str(data.get("lesson", "")).strip()[:80],
        "new_characters": [c for c in data.get("new_characters") or [] if isinstance(c, dict) and c.get("name")][:4],
        "scenes": scenes,
    }


def _learn_cast(b: dict, story: dict):
    """New characters join the series bible, so they look the same when they come back."""
    known = {c["name"].lower() for c in b["cast"]}
    for c in story["new_characters"]:
        name = str(c["name"]).strip()[:40]
        if not name or name.lower() in known:
            continue
        b["cast"].append({"name": name, "kind": str(c.get("kind", ""))[:80], "look": str(c.get("look", ""))[:200]})
        known.add(name.lower())


QUIET = ("The characters are shown doing and feeling, not talking: calm closed mouths or gentle smiles, "
         "no speech bubbles, no captions")
# the painting comes square and is cut to the video's shape: keep everyone away from the edges
ROOM = "Everyone is fully in the picture, near the middle, with open space all around them"


def _picture_prompt(b: dict, scene: dict) -> str:
    text = scene["picture"] + " " + scene["text"]
    who = [c for c in b["cast"] if c["name"].lower() in text.lower()]
    looks = " ".join(f"{c['name']} is {c.get('kind', '')} ({c.get('look', '')})." for c in who)
    return (f"{b['art']}. {looks} Scene: {scene['picture']} {QUIET}. {ROOM}. Children's book illustration, "
            f"no text, no letters, no words, no watermark.")


def _pictures(settings: Settings, b: dict, story: dict, folder: Path, size, seed: int, status) -> list[Path]:
    from . import imagegen

    folder.mkdir(parents=True, exist_ok=True)
    n = len(story["scenes"])
    out, last_ok = [], None
    for i, sc in enumerate(story["scenes"]):
        f = folder / f"scene_{i:03d}.jpg"
        if not f.exists():
            status(f"painting picture {i + 1}/{n}")
            for attempt in range(2):  # a service can stumble once; the second try usually works
                try:
                    img, _provider = imagegen.generate(settings, _picture_prompt(b, sc), size, seed=seed + i)
                    img.convert("RGB").save(f, "JPEG", quality=92)
                    break
                except UsedUp as e:
                    # today's free pictures are gone: the story waits (the pictures made so far are kept)
                    log.warning("Pictures used up at %d/%d: %s", i + 1, n, e)
                    raise UsedUp(f"{i} of {n} pictures are painted") from None
                except imagegen.Busy:
                    raise  # try the whole video again shortly; never reuse a picture for this
                except imagegen.ImageGenError as e:
                    if attempt == 0:
                        log.warning("Picture %d failed, trying once more: %s", i + 1, e)
                        time.sleep(8)
                        continue
                    if last_ok is None:
                        raise RuntimeError(f"Story pictures need an AI image service (Settings): {e}") from None
                    log.warning("Picture %d failed, reusing the one before: %s", i + 1, e)
                    f = last_ok
        out.append(f)
        last_ok = f
    return out


# ------------------------------------------------------------------ making the video
def run(project, settings: Settings, channel: Channel, make_shorts: bool = True):
    from .pipeline import _cached_speech

    require_ffmpeg()
    t0 = time.time()
    d = project.dir
    work = d / "work"
    seed = zlib.crc32(project.data["id"].encode()) % 10_000
    aid = settings.account_id
    short_only = project.data.get("format") == "short"
    style = get_style("storybook")
    test_mode = not (settings.gemini_api_key or settings.groq_api_key)
    project.data["look"] = "storybook"
    try:
        b = bible(aid, channel)
        f = d / "story.json"
        if f.exists():
            story = json.loads(f.read_text(encoding="utf-8"))
        else:
            project.status("writing", "AI is writing the story")
            llm = get_llm(settings)
            if getattr(llm, "name", "") == "offline":
                raise RuntimeError("Stories need the AI writer: add a Gemini or Groq key in Settings")
            topic = project.data["topic"]
            if project.data.get("story_idea_auto"):  # made from the Studio with no idea typed: invent a new one
                topic = next_topic(aid, channel, settings, short=short_only) or topic
                project.data["topic"] = topic
            story = write_story(llm, topic, channel, b, short_only)
            _learn_cast(b, story)
            b["told"].append({"title": story["title"], "lesson": story["lesson"]})
            save_bible(aid, channel, b)
            f.write_text(json.dumps(story, indent=1, ensure_ascii=False), encoding="utf-8")
        project.data.update(title=story["title"], tags=story["tags"], thumbnail_text=story["thumbnail_text"],
                            story={"lesson": story["lesson"], "scenes": len(story["scenes"])})
        desc = story["description"] + ("\n\n" + channel.description_footer.strip() if channel.description_footer else "")
        project.data["description"] = desc.strip()

        # the reading: one storyteller, the channel's voice, for the whole story
        speeches = []
        for i, sc in enumerate(story["scenes"]):
            project.status("voice", f"scene {i + 1}/{len(story['scenes'])}")
            speeches.append(_cached_speech(sc["text"], work / "voice" / f"scene_{i:03d}.wav", channel, allow_robot=test_mode,
                                           say=sc.get("say", "")))
        if any(sp.engine != NATURAL for sp in speeches) and not test_mode:
            raise RuntimeError("Some scenes do not have the natural voice")

        size = PORTRAIT if short_only else LANDSCAPE
        pic_size = (768, 1344) if size[1] > size[0] else (1344, 768)
        pics = _pictures(settings, b, story, work / ("pics_v" if short_only else "pics"), pic_size, seed,
                         lambda m: project.status("pictures", m))

        def timeline(idx):
            return [TimelineScene(speeches[i].path, speeches[i].duration, speeches[i].words,
                                  [Asset(str(pics[i]), "image", "generated", f"story-{i}")], "", "", {}, [])
                    for i in idx]

        music = channel.music_dir
        if short_only:
            out = d / "short_1.mp4"
            idx = _fit(list(range(len(speeches))), speeches, SHORT_LIMIT)
            project.status("editing", "the story Short")
            info = render_video(timeline(idx), out, work / "short_1", PORTRAIT, channel.accent_color,
                                replace(style, caption_scale=0.042), music, channel.music_volume, seed=seed,
                                subscribe=False, sfx_amount="off")
            project.data["outputs"]["shorts"] = [{"file": out.name, "title": _short_title(story["title"]), "own_script": True}]
            project.data["duration"] = round(info.duration, 1)
        else:
            long_mp4 = d / "video.mp4"
            project.status("editing", "the storybook video")
            info = render_video(timeline(range(len(speeches))), long_mp4, work / "long", LANDSCAPE, channel.accent_color,
                                style, music, channel.music_volume, seed=seed, subscribe=False, sfx_amount="off",
                                progress=lambda a, n: project.status("editing", f"storybook: scene {a}/{n}"))
            project.data["outputs"]["video"] = long_mp4.name
            project.data["duration"] = round(info.duration, 1)
            try:
                make_preview(long_mp4, d / "preview.mp4")
                project.data["outputs"]["preview"] = "preview.mp4"
            except Exception as e:  # noqa: BLE001
                log.warning("Preview failed: %s", e)
            _thumbnail(project, settings, channel, story, b)
            if make_shorts and channel.shorts_per_video:
                _shorts(project, settings, channel, story, speeches, timeline, info.duration, style, seed)
        project.data["credits"] = []
        project.data["render_seconds"] = round(time.time() - t0)
        project.status("ready", "waiting for your review")
    except (VoiceUnavailable, UsedUp, Busy):  # the worker tries again later
        raise
    except Exception as e:
        project.status("failed", f"{type(e).__name__}: {e}")
        raise
    return project


def _fit(idx: list[int], speeches, limit: float) -> list[int]:
    out, total = [], 0.0
    for i in idx:
        if total + speeches[i].duration + SCENE_PAUSE > limit and out:
            break
        out.append(i)
        total += speeches[i].duration + SCENE_PAUSE
    return out


def _short_title(title: str) -> str:
    base = title.split("|")[0].strip()
    return f"{base} #shorts #kidsstory"[:95]


def _thumbnail(project, settings: Settings, channel: Channel, story: dict, b: dict):
    from . import thumbnail

    project.status("thumbnail")
    project.save()
    d = project.dir
    try:
        idea = f"{b['art']}. {story['cover']}"
        thumbnail.remake(d, settings, channel, text=story["thumbnail_text"] or story["title"].split("|")[0], idea=idea)
        made = thumbnail.make_variants(d, settings, channel, settings.account_id)
        project.data = type(project)(d).data
        if len(made) > 1:
            project.data["thumb_test"] = {"variants": made}
    except Exception as e:  # noqa: BLE001
        log.warning("Story thumbnail failed, using a picture from the story: %s", e)
        thumbnail.make_thumbnail(d / "video.mp4", story["thumbnail_text"], d / "thumbnail.jpg", channel.accent_color)
        project.data["outputs"]["thumbnail"] = "thumbnail.jpg"


def _shorts(project, settings, channel: Channel, story: dict, speeches, timeline, long_seconds: float, style, seed: int):
    """Shorts cut from the story (its first part, then later parts), each ending on "watch the full story"."""
    from . import outro
    import shutil

    d = project.dir
    n = len(speeches)
    starts = [0] + [round(n * k / (channel.shorts_per_video + 1)) for k in range(1, channel.shorts_per_video)]
    out_list = []
    thumb = d / "thumbnail.jpg"
    for k, s0 in enumerate(starts[: channel.shorts_per_video]):
        idx = _fit(list(range(s0, n)), speeches, SHORT_LIMIT - outro.SECONDS)
        if not idx:
            continue
        sdir = d / "work" / f"short_{k + 1}"
        raw = sdir / "short_raw.mp4"
        project.status("shorts", f"short {k + 1}: scenes {idx[0] + 1}-{idx[-1] + 1}")
        render_video(timeline(idx), raw, sdir, PORTRAIT, channel.accent_color, replace(style, caption_scale=0.042),
                     channel.music_dir, channel.music_volume, seed=seed + k + 1, subscribe=False, sfx_amount="off")
        out = d / f"short_{k + 1}.mp4"
        try:
            clip = outro.make(thumb if thumb.exists() else None, project.data["title"], channel.name, long_seconds,
                              channel.accent_color, sdir)
            outro.attach(raw, clip, out, sdir, channel.music_dir, channel.music_volume, seed + k + 1, style.sfx_volume)
        except Exception as e:  # noqa: BLE001
            log.warning("Outro failed for story short %d: %s", k + 1, e)
            shutil.copy2(raw, out)
        out_list.append({"file": out.name, "title": _short_title(story["title"]), "own_script": False,
                         "scenes": [idx[0], idx[-1]]})
    project.data["outputs"]["shorts"] = out_list
