"""Writes the video plan: title, scenes (narration + what to show), Shorts picks, metadata."""
from __future__ import annotations

import json
import re
import logging
from dataclasses import asdict, dataclass, field

from . import editorial, languages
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
    say: str = ""  # Hindi/Urdu: the same words in the language's own script, for the voice (see languages.py)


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
You explain mechanisms and weigh contrary evidence. Never generalize away named subjects or their context."""

# The storytelling framework every video follows, whatever the niche.
STORY_FRAMEWORK = """STORY FRAMEWORK (follow it exactly, in this order):
1. HOOK (first 5-10 seconds, scene 1): open on the specific event, trade-off or concrete question.
   Name the subjects. Use a verifiable detail and an honest tension. Never manufacture outrage.
   No greeting, no "in this video", no channel name. The first sentence must work even with the sound off as on-screen text.
2. STAKES (scene 2): why this matters to the viewer personally - what they lose, risk or miss by not knowing.
3. PROMISE + OPEN LOOP: tell them what they will understand by the end, and tease a reveal you only pay off
   at the end ("and the real reason is not what you think").
4. CONTEXT: the backstory, told as a story with a specific moment, place or person - not a textbook summary.
5. RISING TENSION: each chapter escalates. Link beats with "but" and "so" (cause and effect), never "and then".
   Each chapter should answer a different part of the question. Vary the transitions.
6. TWIST: test the explanation against its strongest credible alternative. No forced twists.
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

Write 5 different hooks following step 1 (event / question / trade-off), score each 1-10 for how strongly it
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
{languages.rules(ch.language)}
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
  A Short's first scene must open with a specific tension and the range must end on a payoff.
  "hook": 2-5 word on-screen text for the first seconds of the Short. Title under 60 characters, may include one #hashtag.
- title: preserve the named subjects, comparison and angle. Use up to 100 characters. Avoid generic categories.
- thumbnail_text: 3-6 words, ALL CAPS. It MUST name the main subject of the video (e.g. MONEY, GOLD, INFLATION) so a
  viewer knows at a glance what the video is about, plus a hook from THIS script (its surprising fact, question or
  twist). Different from the title. Put *stars* around the one most important word. Good: "WHY *MONEY* EXISTS",
  "MONEY STARTED AS *DEBT*". Bad: "IT'S A TRAP" (says nothing about the topic).
- description: 2 short paragraphs + 3-5 hashtags. Do not include links.
- tags: 10-15 search tags.

Reply with JSON only, exactly this shape:
{{"title": "", "thumbnail_text": "", "description": "", "tags": [""],
  "scenes": [{{"beat": "", "narration": ""{languages.say_field(ch.language)}, "visuals": [""], "chapter": "", "graphic": {{}}, "on_screen": "", "emphasis": [""]}}],
  "shorts": [{{"title": "", "start": 0, "end": 2, "hook": ""}}]}}"""


def write_script(topic: str, ch: Channel, llm: LLM, learned: list[str] | None = None,
                 brief: dict | None = None) -> VideoScript:
    if isinstance(llm, Offline):
        return _offline_script(topic, ch)
    context = editorial.guidance(brief)
    system = SYSTEM + "\n" + editorial.GUARD
    outline = {}
    try:
        outline = llm.complete_json(_outline_prompt(topic, ch, learned) + context, system=system, temperature=0.5)
        if not isinstance(outline, dict):
            outline = {}
        log.info("Hook chosen: %s", outline.get("best_hook", "")[:120])
    except Exception as e:  # noqa: BLE001 - the plan helps but is not required
        log.warning("Story plan failed (%s); writing without it", e)
    prompt = _prompt(topic, ch, outline, learned) + context
    base = prompt
    for attempt in range(3):
        data = llm.complete_json(prompt, system=system, temperature=0.48 if not attempt else 0.25)
        script = _parse(topic, data, ch.language)
        errors, warnings = editorial.assess(llm, brief, script, final=attempt == 2)
        if not errors or attempt == 2:
            editorial.finish(brief, errors, warnings, attempt)
            break
        prompt = base + "\nRewrite the full draft. Resolve these editorial problems: " + json.dumps(errors)
    if outline:
        outline["best_hook"] = script.scenes[0].narration[:400]
    if languages.is_mixed(ch.language):
        missing = sum(1 for sc in script.scenes if not sc.say)
        if missing:
            log.info("Writing the %s voice text for %d scenes", languages.name(ch.language), missing)
            languages.fill_say(llm, ch.language, script.scenes)
    script.outline = outline if isinstance(outline, dict) else {}
    try:
        better = thumbnail_words(llm, script)
        if better:
            script.thumbnail_text = better
    except Exception as e:  # noqa: BLE001 - the script's own thumbnail words are kept
        log.warning("Thumbnail words step failed (%s); keeping the script's", e)
    if not mentions_topic(script.thumbnail_text, topic):
        script.thumbnail_text = topic_as_words(topic) or script.thumbnail_text
    log.info("Thumbnail words: %s", script.thumbnail_text)
    log.info("Script: %d scenes, %d words, %d shorts", len(script.scenes), script.word_count, len(script.shorts))
    return script


_STOP = set("""a an the and or but of to in on at for from by with about into over under is are was were be been being
do does did done has have had how why what when where who whom which whose this that these those it its it's they
their them we our you your i me my he she his her not no yes really actually ever never always just only very
much many more most less least can could should would will may might must vs versus than then so as if because
explained explain truth secret secrets story real thing things way ways video part kept keep made make became
become got get went go came come year years day days time times history world people today""".split())


def topic_words(topic: str) -> list[str]:
    """The words that say what a video is about ("why was money invented" -> ["money", "invented"])."""
    return [w for w in re.findall(r"[a-z0-9]+", topic.lower()) if w not in _STOP and len(w) > 2]


def mentions_topic(text: str, topic: str) -> bool:
    """True when the thumbnail words name the topic (word stems match: "invented" ~ "invention")."""
    have = re.findall(r"[a-z0-9]+", text.lower())
    for k in topic_words(topic):
        stem = k[: max(4, min(6, len(k) - 2))] if len(k) > 4 else k
        if any(h.startswith(stem) or k.startswith(h[: max(4, len(h) - 1)]) and len(h) > 3 for h in have):
            return True
    return False


def topic_as_words(topic: str) -> str:
    """Last resort: the topic itself, short, with its main word highlighted ("WHY WAS *MONEY* INVENTED")."""
    words = re.sub(r"[^\w\s'?-]", "", topic).upper().split()
    keys = topic_words(topic)
    if not words or len(words) > 7 or not keys:
        return ""
    return " ".join(f"*{w}*" if w.lower() == keys[0] else w for w in words)


def thumbnail_words(llm: LLM, script: "VideoScript") -> str:
    """Thumbnail words from the finished script: names the subject + a hook the video really pays off."""
    by_beat: dict[str, str] = {}
    for s in script.scenes:
        if s.beat in ("hook", "twist", "payoff", "promise") and s.beat not in by_beat:
            by_beat[s.beat] = s.narration[:400]
    hook = by_beat.get("hook") or (script.scenes[0].narration[:400] if script.scenes else "")
    keys = topic_words(script.topic)
    out = llm.complete_json(f"""Write the words for the THUMBNAIL of this YouTube video.

VIDEO TOPIC: {script.topic}
TITLE: {script.title}
HOOK (opening): {hook}
PROMISE: {by_beat.get("promise", "-")}
TWIST: {by_beat.get("twist", "-")}
PAYOFF: {by_beat.get("payoff", "-")}

Write 6 different options. Every option:
- 3-6 words, ALL CAPS, readable in one second on a phone.
- MUST name the main subject ({", ".join(keys[:3]).upper() or "the topic"}) so a viewer knows what the video is about at a glance.
- Adds a hook taken from THIS script: its most surprising fact, a sharp question, or the twist, which the video
  really answers (honest, not clickbait).
- Different from the title; do not repeat it word for word.
- Put *stars* around the ONE most important word (it is shown in the highlight colour).
Good examples (other topics): "WHY *MONEY* EXISTS", "MONEY STARTED AS *DEBT*", "GOLD BEAT *EVERY* CURRENCY",
"WHO REALLY PAYS FOR *INFLATION*?". Bad: "IT'S A TRAP", "NOBODY NOTICED" (they say nothing about the topic).

Then pick the one a curious viewer would most likely click AND that best says what the video is about.
Reply with JSON only: {{"options": ["...", "..."], "best": 0}}""", temperature=0.8)
    opts = [re.sub(r"\s+", " ", str(o)).strip().upper() for o in (out.get("options") or []) if str(o).strip()] \
        if isinstance(out, dict) else []
    opts = [o for o in opts if 2 <= len(o.replace("*", "").split()) <= 7 and len(o) <= 60]
    if not opts:
        return ""
    try:
        best = int(out.get("best", 0))
    except (TypeError, ValueError):
        best = 0
    order = ([opts[best]] if 0 <= best < len(opts) else []) + opts
    return next((o for o in order if mentions_topic(o, script.topic)), "")


def _parse(topic: str, d: dict, lang: str = "en") -> VideoScript:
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
                say=languages.clean_say(lang, s.get("say"), text),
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
        thumbnail_text=str(d.get("thumbnail_text", "")).upper()[:60],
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
