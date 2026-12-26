"""Shorts that stand on their own.

A Short is not a clip cut out of the long video: it gets its own narration, written from the part of the
long video it is about, so a viewer who never saw the long video understands it. It opens on a hook, gives
the context in plain words, lands one idea with a real fact from the script, and ends on a curiosity gap.
The picture then ends on an outro that sends the viewer to the full video (see outro.py).
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import editorial, languages
from .script import Scene, ShortPick, VideoScript, strip_cta

log = logging.getLogger(__name__)

MIN_WORDS, MAX_WORDS = 60, 140  # about 25-50 seconds of voice

PROMPT = """Write the narration of a YouTube Short (vertical video, 25-50 seconds) made from a long video.

LONG VIDEO TITLE: {title}
{language}

WHAT THE LONG VIDEO SAYS, scene by scene (first sentence of each):
{summary}

THE PART THIS SHORT IS ABOUT (full narration):
{focus}

The Short must work for a viewer who has NEVER seen the long video. Write a NEW narration of {min_w}-{max_w} words:
1. Hook: the first sentence (max 12 words) is a surprising fact, a sharp question or a tension from this part.
2. Context: 1-2 sentences saying what this is about and why it matters, in plain words.
   Never "as we saw", "in this video", "earlier", "in part two".
3. The core: the most interesting idea or story of this part, with one concrete fact, number or example from it.
4. The last sentence opens a curiosity gap that makes them want the full story (for example "But that is only
   half of the story."). No "subscribe", "like", "comment", "link" or "follow".
Rules: Preserve the specific named subjects of this part, uncertainty, dates and attribution.
Use only facts in the long video, never invent numbers; short spoken sentences; "you" language;
same language and the same way of speaking as the long video.

Split it into 3-6 scenes of 1-2 sentences. For each scene give 1-2 "visuals": literal stock-footage search phrases
(2-4 words, things a camera can film) and up to 2 "emphasis" words copied from its narration.
Also give "title" (under 60 characters, may end with one #hashtag) and "hook" (2-5 words of on-screen text for
the first seconds).

Reply with JSON only: {{"title": "", "hook": "", "scenes": [{{"narration": ""{say}, "visuals": [""], "emphasis": [""]}}]}}"""


@dataclass
class ShortScript:
    title: str
    hook: str
    scenes: list[Scene] = field(default_factory=list)

    def as_video_script(self, topic: str) -> VideoScript:
        return VideoScript(topic, self.title, "", "", [], self.scenes)

    def to_dict(self) -> dict:
        return {"title": self.title, "hook": self.hook,
                "scenes": [{"narration": s.narration, "visuals": s.visuals, "emphasis": s.emphasis, **({"say": s.say} if s.say else {})}
                           for s in self.scenes]}

    @classmethod
    def from_dict(cls, d: dict) -> "ShortScript":
        return cls(d.get("title", ""), d.get("hook", ""),
                   [Scene(narration=s["narration"], visuals=list(s.get("visuals") or []), emphasis=list(s.get("emphasis") or []),
                          say=str(s.get("say") or ""))
                    for s in d.get("scenes", [])])


def _first_sentence(text: str, n: int = 160) -> str:
    m = re.match(r".+?[.!?](\s|$)", text.strip())
    return (m.group(0) if m else text).strip()[:n]


def _parse(data: dict, script: VideoScript, pick: ShortPick, lang: str = "en") -> ShortScript | None:
    if not isinstance(data, dict):
        return None
    scenes = []
    fallback_visuals = (script.scenes[pick.start].visuals if pick.start < len(script.scenes) else []) or [script.topic]
    for s in data.get("scenes") or []:
        if not isinstance(s, dict):
            continue
        text = strip_cta(re.sub(r"\s+", " ", str(s.get("narration", ""))).strip())
        if not text:
            continue
        vis = s.get("visuals") or fallback_visuals
        if isinstance(vis, str):
            vis = [vis]
        emph = [str(w) for w in (s.get("emphasis") or []) if str(w).strip()][:2]
        scenes.append(Scene(narration=text, visuals=[str(v)[:60] for v in vis][:2] or fallback_visuals[:1], emphasis=emph,
                            say=languages.clean_say(lang, s.get("say"), text)))
    words = sum(len(s.narration.split()) for s in scenes)
    if len(scenes) < 2 or not (MIN_WORDS * 0.75 <= words <= MAX_WORDS * 1.3):
        log.warning("Short script rejected (%d scenes, %d words)", len(scenes), words)
        return None
    title = re.sub(r"\s+", " ", str(data.get("title") or pick.title)).strip()[:95]
    hook = re.sub(r"\s+", " ", str(data.get("hook") or pick.hook)).strip()[:40]
    return ShortScript(title or pick.title, hook, scenes)


def write(llm, script: VideoScript, pick: ShortPick, language: str = "en") -> ShortScript | None:
    """A standalone Short narration for the part of the script `pick` points at (None without AI or on failure)."""
    if llm is None or getattr(llm, "name", "") == "offline":
        return None
    summary = "\n".join(f"{i + 1}. {_first_sentence(s.narration)}" for i, s in enumerate(script.scenes[:40]))
    focus = "\n".join(s.narration for s in script.scenes[pick.start: pick.end + 1])
    language = languages.normalize(language)
    prompt = PROMPT.format(title=script.title, language=languages.rules(language), summary=summary, focus=focus,
                           min_w=MIN_WORDS, max_w=MAX_WORDS, say=languages.say_field(language))
    for attempt in range(2):
        try:
            out = _parse(llm.complete_json(prompt, temperature=0.8), script, pick, language)
            if out:
                languages.fill_say(llm, language, out.scenes)
                return out
        except Exception as e:  # noqa: BLE001 - the Short is then cut from the long video instead
            log.warning("Short script attempt %d failed: %s", attempt + 1, e)
    return None


def planned(folder: Path, k: int, llm, script: VideoScript, pick: ShortPick, language: str = "en") -> ShortScript | None:
    """The Short's own script, kept in the project (written again only if that part of the long script changed)."""
    path = folder / f"short_{k + 1}_script.json"
    key = hashlib.sha1(json.dumps([script.title, [s.narration for s in script.scenes[pick.start: pick.end + 1]]]).encode()).hexdigest()[:16]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("key") == key:
            return ShortScript.from_dict(data)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    out = write(llm, script, pick, language)
    if out:
        path.write_text(json.dumps({"key": key, **out.to_dict()}, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


def fit(scenes: list, speeches: list, limit: float, pause: float) -> list[int]:
    """Which scenes to keep so the voice fits in `limit` seconds: drops scenes from the middle (never the hook
    or the closing line)."""
    keep = list(range(len(scenes)))
    while len(keep) > 2 and sum(speeches[i].duration + pause for i in keep) > limit:
        keep.pop(len(keep) // 2)
    return keep


# ------------------------------------------------------------------ Shorts made on their own (not from a long video)
SOLO_PROMPT = """Write a YouTube Short (vertical video, 25-50 seconds) for this channel.

CHANNEL: {niche}
AUDIENCE: {audience}
TONE: {tone}
{language}
TOPIC: {topic}
{rules}{lessons}
Write ONE Short of {min_w}-{max_w} words that stands completely on its own:
1. Hook: the first sentence (max 12 words) is a surprising fact, a sharp question or a tension. No "hi", no intro.
2. Context: 1-2 sentences saying what this is about and why it matters to the viewer.
3. The core: one clear idea with one concrete, true fact, number or example. Never invent numbers; if you are
   not sure of a figure, say it without the number.
4. The payoff: the last sentence lands the idea (a twist, a takeaway or a question that makes them think).
   No "subscribe", "like", "comment", "link" or "follow".
Short spoken sentences, "you" language.

Split it into 3-6 scenes of 1-2 sentences. For each scene give 1-2 "visuals": literal stock-footage search phrases
(2-4 words, things a camera can film) and up to 2 "emphasis" words copied from its narration.
Also give "title" (up to 95 characters, preserve the named subjects and angle), "hook" (2-5 words of on-screen text for the
first seconds), "description" (1-2 sentences) and "tags" (5-8 search phrases).

Reply with JSON only: {{"title": "", "hook": "", "description": "", "tags": [""], "scenes": [{{"narration": ""{say}, "visuals": [""], "emphasis": [""]}}]}}"""


def write_solo(llm, topic: str, ch, lessons: list[str] | None = None, brief: dict | None = None) -> tuple[ShortScript, dict] | None:
    """A Short on its own topic: (script, {"description", "tags"}), or None without AI."""
    if llm is None or getattr(llm, "name", "") == "offline":
        return None
    rules = ("RULES:\n" + "\n".join(f"- {r}" for r in ch.rules + ch.guidelines) + "\n") if (ch.rules or ch.guidelines) else ""
    learned = ("WHAT WORKED BEFORE:\n" + "\n".join(f"- {x}" for x in lessons[:6]) + "\n") if lessons else ""
    prompt = SOLO_PROMPT.format(niche=ch.niche, audience=ch.audience, tone=ch.tone, language=languages.rules(ch.language),
                                topic=topic, rules=rules, lessons=learned, min_w=MIN_WORDS, max_w=MAX_WORDS,
                                say=languages.say_field(ch.language))
    prompt += editorial.guidance(brief)
    pick = ShortPick(topic[:60], 0, 0, "")
    base = VideoScript(topic, topic, "", "", [], [Scene(narration=topic, visuals=[topic[:40]])])
    for attempt in range(2):
        try:
            data = llm.complete_json(prompt, system=editorial.GUARD, temperature=0.45)
            out = _parse(data, base, pick, ch.language)
            if out:
                errors, warnings = editorial.assess(llm, brief, out, short=True, final=bool(attempt))
                if errors and not attempt:
                    prompt += "\nRewrite the Short to fix: " + json.dumps(errors)
                    continue
                editorial.finish(brief, errors, warnings, attempt)
                languages.fill_say(llm, ch.language, out.scenes)
                meta = {"description": re.sub(r"\s+", " ", str(data.get("description", ""))).strip()[:400],
                        "tags": [str(t)[:40] for t in (data.get("tags") or []) if str(t).strip()][:10]}
                return out, meta
        except Exception as e:  # noqa: BLE001
            if attempt and brief:
                raise
            log.warning("Short script attempt %d failed: %s", attempt + 1, e)
    return None
