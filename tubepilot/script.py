"""Writes the video plan: title, scenes (narration + what to show), Shorts picks, metadata."""
from __future__ import annotations

import json
import re
import logging
from dataclasses import asdict, dataclass, field

from .config import Channel
from .llm import LLM, Offline

log = logging.getLogger(__name__)

WORDS_PER_MINUTE = 150


@dataclass
class Scene:
    narration: str
    visuals: list[str]  # 1-3 short stock-footage search phrases, in order
    on_screen: str = ""  # optional big text overlay (a number, a key term)
    chapter: str = ""  # set on the first scene of a new section
    graphic: dict = field(default_factory=dict)  # stat | quote | list | compare (see prompt)
    beat: str = ""  # which part of the story this scene is (hook, stakes, payoff...)
    emphasis: list[str] = field(default_factory=list)  # words to colour in captions


@dataclass
class ShortPick:
    title: str
    start: int  # first scene index (inclusive)
    end: int  # last scene index (inclusive)
    hook: str = ""  # optional on-screen hook text for the first seconds


@dataclass
class VideoScript:
    topic: str
    title: str
    thumbnail_text: str
    description: str
    tags: list[str]
    scenes: list[Scene]
    shorts: list[ShortPick] = field(default_factory=list)
    outline: dict = field(default_factory=dict)  # the story plan the script was written from

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "VideoScript":
        return cls(
            topic=d["topic"],
            title=d["title"],
            thumbnail_text=d.get("thumbnail_text", ""),
            description=d.get("description", ""),
            tags=list(d.get("tags", [])),
            scenes=[Scene(**s) for s in d["scenes"]],
            shorts=[ShortPick(**s) for s in d.get("shorts", [])],
            outline=d.get("outline", {}),
        )

    @property
    def word_count(self) -> int:
        return sum(len(s.narration.split()) for s in self.scenes)


SYSTEM = """You are the head writer of a successful, original, faceless YouTube channel.
You write narration for videos made of stock footage and motion graphics. You write for the ear:
short sentences, concrete examples, real places, people, dates and numbers, and "you" language.
You never invent statistics, quotes, or events. If unsure about a number, describe it qualitatively.
You add original insight and a clear point of view; you never produce generic filler."""

# The storytelling framework every video follows, whatever the niche.
STORY_FRAMEWORK = """STORY FRAMEWORK (follow it exactly, in this order):
1. HOOK (first 5-10 seconds, scene 1): open with a NEGATIVE, shocking or contrarian statement that creates
   instant tension - a loss, a danger, a mistake, a lie everyone believes. Examples of the pattern:
   "Your savings are losing value right now, and it's happening on purpose." / "Everything you were taught about X is wrong."
   No greeting, no "in this video", no channel name. The first sentence must work even with the sound off as on-screen text.
2. STAKES (scene 2): why this matters to the viewer personally - what they lose, risk or miss by not knowing.
3. PROMISE + OPEN LOOP: tell them what they will understand by the end, and tease a reveal you only pay off
   at the end ("and the real reason is not what you think").
4. CONTEXT: the backstory, told as a story with a specific moment, place or person - not a textbook summary.
5. RISING TENSION: each chapter escalates. Link beats with "but" and "so" (cause and effect), never "and then".
   End EVERY chapter with a mini cliffhanger / re-hook that pulls into the next one ("But that's when it all went wrong.").
6. TWIST: a turning point or surprising insight that reframes everything.
7. PAYOFF: close the open loop from step 3 clearly and satisfyingly.
8. TAKEAWAY: end on one memorable line the viewer can repeat. Then stop.
NEVER ask viewers to subscribe, like, comment, share or ring the bell anywhere in the narration, and never
mention "this channel" or "this video". Just explain. (A small animated subscribe button is added on screen
by the editor; the voice never asks for it.)"""


def _learned_text(learned: list[str] | None) -> str:
    if not learned:
        return ""
    return ("\nWHAT WORKS ON THIS CHANNEL (learned from its analytics; follow it unless it conflicts with the rules):\n"
            + "\n".join(f"- {x}" for x in learned) + "\n")


def _outline_prompt(topic: str, ch: Channel, learned: list[str] | None = None) -> str:
    rules = "\n".join(f"- {r}" for r in [*ch.rules, *ch.guidelines]) or "- (none)"
    return f"""Plan the story for a YouTube video before it is written.

CHANNEL: {ch.name}
NICHE: {ch.niche}
AUDIENCE: {ch.audience}
CHANNEL RULES:
{rules}
{_learned_text(learned)}
VIDEO TOPIC: {topic}

{STORY_FRAMEWORK}

Write 5 different hooks following step 1 (negative / shocking / contrarian), score each 1-10 for how strongly it
stops a scroller AND how honestly the video can pay it off, and choose the best one.

Reply with JSON only:
{{"hooks": [{{"text": "", "score": 0}}], "best_hook": "",
  "core_question": "the one question the whole video answers",
  "stakes": "why the viewer should care",
  "open_loop": "the tease made early and paid off at the end",
  "chapters": [{{"title": "2-5 words", "beats": ["what happens in this chapter"], "cliffhanger": "how it ends"}}],
  "twist": "", "payoff": "", "takeaway": "one memorable line"}}"""


def _prompt(topic: str, ch: Channel, outline: dict | None = None, learned: list[str] | None = None) -> str:
    words = int(ch.target_minutes * WORDS_PER_MINUTE)
    n_scenes = max(6, round(words / 55))
    rules = "\n".join(f"- {r}" for r in [*ch.rules, *ch.guidelines]) or "- (none)"
    plan = ""
    if outline:
        plan = "\nSTORY PLAN (follow it; open with the chosen hook):\n" + json.dumps(
            {k: outline.get(k) for k in ("best_hook", "core_question", "stakes", "open_loop", "chapters", "twist", "payoff", "takeaway")},
            ensure_ascii=False, indent=1,
        ) + "\n"
    return f"""Write a complete YouTube video for this channel.

CHANNEL: {ch.name}
NICHE: {ch.niche}
AUDIENCE: {ch.audience}
TONE: {ch.tone}
LANGUAGE: {ch.language}
CHANNEL RULES:
{rules}
{_learned_text(learned)}
VIDEO TOPIC: {topic}

{STORY_FRAMEWORK}
{plan}
Requirements:
- About {words} words of narration in total, split into about {n_scenes} scenes (40-70 words each).
- Scene 1 is the hook (step 1) and must be short: 15-35 words.
- "beat": which framework step the scene belongs to: hook | stakes | promise | context | tension | twist | payoff | takeaway.
- For each scene give 1-3 "visuals": short, literal stock-footage search phrases (2-4 words, things a camera can film,
  e.g. "stock market screen", "old coins close up", "busy city street"). No brand names, no famous people.
- Group scenes into 4-6 chapters (matching the plan). On the FIRST scene of each chapter set "chapter" to a short
  chapter title (2-5 words); on all other scenes "chapter" is "". Scene 1 gets chapter "Intro".
- "graphic": an animated on-screen graphic for this scene, or {{}} for none. Use one in roughly 40% of scenes,
  only where it genuinely helps understanding, and vary the types:
    {{"type": "stat", "value": "$31 TRILLION", "label": "what the US government owes"}}   (value max 14 characters)
    {{"type": "quote", "text": "short real quote, max 25 words", "by": "Who said it"}}   (only real, well-known quotes)
    {{"type": "list", "title": "3 reasons", "items": ["short item", "short item", "short item"]}}   (2-4 items, max 5 words each)
    {{"type": "compare", "left": "Gold standard", "right": "Fiat money"}}
- "on_screen": if there is no graphic, optional 1-3 word key term to flash on screen, else "".
- "emphasis": 1-3 important words from this scene's narration to highlight in the captions (exact words used).
- Pick {ch.shorts_per_video} Shorts: ranges of consecutive scenes whose narration works ALONE as a 25-55 second clip.
  A Short's first scene must open with tension (a negative or surprising line) and the range must end on a payoff.
  "hook": 2-5 word on-screen text for the first seconds of the Short. Title under 60 characters, may include one #hashtag.
- title: under 70 characters, curiosity-driven but honest; it should echo the hook's tension.
- thumbnail_text: 2-4 words, ALL CAPS, different from the title, emotional (e.g. "IT'S A TRAP", "NOBODY NOTICED").
- description: 2 short paragraphs + 3-5 hashtags. Do not include links.
- tags: 10-15 search tags.

Reply with JSON only, exactly this shape:
{{"title": "", "thumbnail_text": "", "description": "", "tags": [""],
  "scenes": [{{"beat": "", "narration": "", "visuals": [""], "chapter": "", "graphic": {{}}, "on_screen": "", "emphasis": [""]}}],
  "shorts": [{{"title": "", "start": 0, "end": 2, "hook": ""}}]}}"""


def write_script(topic: str, ch: Channel, llm: LLM, learned: list[str] | None = None) -> VideoScript:
    if isinstance(llm, Offline):
        return _offline_script(topic, ch)
    outline = {}
    try:
        outline = llm.complete_json(_outline_prompt(topic, ch, learned), system=SYSTEM, temperature=0.9)
        log.info("Hook chosen: %s", outline.get("best_hook", "")[:120])
    except Exception as e:  # noqa: BLE001 - the plan helps but is not required
        log.warning("Story plan failed (%s); writing without it", e)
    data = llm.complete_json(_prompt(topic, ch, outline, learned), system=SYSTEM, temperature=0.85)
    script = _parse(topic, data)
    script.outline = outline if isinstance(outline, dict) else {}
    log.info("Script: %d scenes, %d words, %d shorts", len(script.scenes), script.word_count, len(script.shorts))
    return script


def _parse(topic: str, d: dict) -> VideoScript:
    scenes = []
    for s in d.get("scenes", []):
        text = strip_cta(str(s.get("narration", "")).strip())
        if not text:
            continue
        vis = s.get("visuals") or [topic]
        if isinstance(vis, str):
            vis = [vis]
        scenes.append(
            Scene(
                narration=text,
                visuals=[str(v) for v in vis][:3],
                on_screen=str(s.get("on_screen", "") or "")[:30],
                chapter=str(s.get("chapter", "") or "")[:40],
                graphic=_clean_graphic(s.get("graphic")),
                emphasis=[str(w) for w in (s.get("emphasis") or []) if str(w).strip()][:4],
                beat=str(s.get("beat", "") or "")[:20],
            )
        )
    if not scenes:
        raise ValueError("The AI returned a script with no scenes")
    shorts = []
    for s in d.get("shorts", []):
        try:
            a, b = int(s["start"]), int(s["end"])
        except (KeyError, TypeError, ValueError):
            continue
        a, b = max(0, a), min(len(scenes) - 1, b)
        if a <= b:
            shorts.append(ShortPick(title=str(s.get("title", ""))[:95], start=a, end=b, hook=str(s.get("hook", "") or "")))
    tags = d.get("tags", [])
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",")]
    return VideoScript(
        topic=topic,
        title=str(d.get("title", topic))[:100],
        thumbnail_text=str(d.get("thumbnail_text", "")).upper()[:40],
        description=str(d.get("description", "")),
        tags=[str(t) for t in tags][:20],
        scenes=scenes,
        shorts=shorts,
    )


# Spoken calls to action are not wanted: the subscribe prompt is an on-screen graphic instead.
_CTA = re.compile(
    r"\b(subscribe|subscribing|hit the bell|notification bell|ring the bell|like (and|&) (share|subscribe|comment)"
    r"|leave a (comment|like)|comment below|smash (that|the) like|like this video|share this video|this channel)\b",
    re.I,
)


def strip_cta(text: str) -> str:
    """Drop sentences that ask the viewer to subscribe/like/comment (keeps 'subscription' as a topic word)."""
    parts = re.split(r"(?<=[.!?])\s+", text)
    kept = [p for p in parts if not _CTA.search(p)]
    return " ".join(kept).strip()


def _clean_graphic(g) -> dict:
    if not isinstance(g, dict) or g.get("type") not in ("stat", "quote", "list", "compare"):
        return {}
    t = g["type"]
    if t == "stat" and g.get("value"):
        return {"type": t, "value": str(g["value"])[:16], "label": str(g.get("label", ""))[:80]}
    if t == "quote" and g.get("text"):
        return {"type": t, "text": str(g["text"])[:200], "by": str(g.get("by", ""))[:50]}
    if t == "list" and isinstance(g.get("items"), list) and len(g["items"]) >= 2:
        return {"type": t, "title": str(g.get("title", ""))[:30], "items": [str(i)[:50] for i in g["items"][:4]]}
    if t == "compare" and g.get("left") and g.get("right"):
        return {"type": t, "left": str(g["left"])[:40], "right": str(g["right"])[:40]}
    return {}


def _offline_script(topic: str, ch: Channel) -> VideoScript:
    """Placeholder script used when no AI key is set, so the video engine can be tested."""
    scenes = [
        Scene(f"This is a test video about {topic}. A one hundred dollar bill costs about twenty cents to print.", ["printing money"], chapter="Intro", emphasis=["test"],
              graphic={"type": "stat", "value": "20 CENTS", "label": "the cost to print one hundred dollars"}),
        Scene("Once you add a free Gemini key, the AI writes a full original script here, with chapters and graphics.", ["person writing notes"], on_screen="AI SCRIPT", emphasis=["original"]),
        Scene("So what makes paper valuable? Three things: trust, law, and taxes. Each one matters.", ["bank vault"], chapter="Why it works", emphasis=["trust"],
              graphic={"type": "list", "title": "It works because", "items": ["People trust it", "The law requires it", "Taxes are paid in it"]}),
        Scene("Economists have argued about this for centuries, and the short answer is simple.", ["old library"], emphasis=["centuries"],
              graphic={"type": "quote", "text": "Money is a matter of functions four: a medium, a measure, a standard, a store.", "by": "Old economics rhyme"}),
        Scene("Compare the old gold standard with modern money and the difference is all about who you trust.", ["gold bars"], chapter="Gold versus paper",
              graphic={"type": "compare", "left": "Gold standard", "right": "Fiat money"}),
        Scene("If this plays with voice, captions, graphics and sound effects, the engine works.", ["sunset city"], emphasis=["works"]),
    ]
    return VideoScript(
        topic=topic,
        title=f"{topic} (test render)",
        thumbnail_text="ENGINE TEST",
        description="Test render produced without an AI key.",
        tags=["test"],
        scenes=scenes,
        shorts=[ShortPick("Test short #shorts", 0, 2, "WATCH THIS"), ShortPick("Second test short", 3, 5, "")][: ch.shorts_per_video],
    )
