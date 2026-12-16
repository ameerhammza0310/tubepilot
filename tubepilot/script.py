"""Writes the video plan: title, scenes (narration + what to show), Shorts picks, metadata."""
from __future__ import annotations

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
        )

    @property
    def word_count(self) -> int:
        return sum(len(s.narration.split()) for s in self.scenes)


SYSTEM = """You are the head writer of a successful, original, faceless YouTube channel.
You write narration for videos made of stock footage. You write for the ear: short sentences,
concrete examples, curiosity gaps, and a strong opening hook in the first 10 seconds.
You never invent statistics, quotes, or events. If unsure about a number, describe it qualitatively.
You add original insight and a clear point of view; you never produce generic filler."""


def _prompt(topic: str, ch: Channel) -> str:
    words = int(ch.target_minutes * WORDS_PER_MINUTE)
    n_scenes = max(6, round(words / 55))
    rules = "\n".join(f"- {r}" for r in ch.rules) or "- (none)"
    return f"""Write a complete YouTube video for this channel.

CHANNEL: {ch.name}
NICHE: {ch.niche}
AUDIENCE: {ch.audience}
TONE: {ch.tone}
LANGUAGE: {ch.language}
CHANNEL RULES:
{rules}

VIDEO TOPIC: {topic}

Requirements:
- About {words} words of narration in total, split into about {n_scenes} scenes (40-70 words each).
- Scene 1 is the hook: open with a surprising fact, question or tension. No "welcome back", no "in this video".
- Build a clear story arc with re-hooks every few scenes; end with a satisfying payoff and a one-line call to subscribe.
- For each scene give 1-3 "visuals": short, literal stock-footage search phrases (2-4 words, things a camera can film,
  e.g. "stock market screen", "old coins close up", "busy city street"). No brand names, no famous people.
- Group scenes into 4-6 chapters. On the FIRST scene of each chapter set "chapter" to a short chapter title
  (2-5 words); on all other scenes "chapter" is "". Scene 1 gets chapter "Intro".
- "graphic": an animated on-screen graphic for this scene, or {{}} for none. Use one in roughly 40% of scenes,
  only where it genuinely helps understanding, and vary the types:
    {{"type": "stat", "value": "$31 TRILLION", "label": "what the US government owes"}}   (value max 14 characters)
    {{"type": "quote", "text": "short real quote, max 25 words", "by": "Who said it"}}   (only real, well-known quotes)
    {{"type": "list", "title": "3 reasons", "items": ["short item", "short item", "short item"]}}   (2-4 items, max 5 words each)
    {{"type": "compare", "left": "Gold standard", "right": "Fiat money"}}
- "on_screen": if there is no graphic, optional 1-3 word key term to flash on screen, else "".
- "emphasis": 1-3 important words from this scene's narration to highlight in the captions (exact words used).
- Pick {ch.shorts_per_video} Shorts: ranges of consecutive scenes whose narration works ALONE as a 25-55 second clip
  with its own hook and payoff. Give each a punchy title (under 60 characters, may include one #hashtag).
- title: under 70 characters, curiosity-driven but honest.
- thumbnail_text: 2-4 words, ALL CAPS, different from the title.
- description: 2 short paragraphs + 3-5 hashtags. Do not include links.
- tags: 10-15 search tags.

Reply with JSON only, exactly this shape:
{{"title": "", "thumbnail_text": "", "description": "", "tags": [""],
  "scenes": [{{"narration": "", "visuals": [""], "chapter": "", "graphic": {{}}, "on_screen": "", "emphasis": [""]}}],
  "shorts": [{{"title": "", "start": 0, "end": 2, "hook": ""}}]}}"""


def write_script(topic: str, ch: Channel, llm: LLM) -> VideoScript:
    if isinstance(llm, Offline):
        return _offline_script(topic, ch)
    data = llm.complete_json(_prompt(topic, ch), system=SYSTEM, temperature=0.85)
    script = _parse(topic, data)
    log.info("Script: %d scenes, %d words, %d shorts", len(script.scenes), script.word_count, len(script.shorts))
    return script


def _parse(topic: str, d: dict) -> VideoScript:
    scenes = []
    for s in d.get("scenes", []):
        text = str(s.get("narration", "")).strip()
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
        Scene("If this plays with voice, captions, graphics and sound effects, the engine works. Subscribe for more.", ["sunset city"], emphasis=["works"]),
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
