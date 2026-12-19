"""Which look suits a video: stock footage, motion graphics or a whiteboard.

A normal channel set to "auto" lets TubePilot decide for every video, from what the script is about:
  - footage:    things a camera can film: places, nature, animals, people, events, history, travel, food
  - motion:     numbers and data: prices, rates, growth, comparisons, rankings, money over time
  - whiteboard: explaining how or why something works: a process, a system, a concept, step by step
The AI decides when it can; otherwise (or when it answers nonsense) a word count decides. The same look is
not used more than three times in a row when another one fits almost as well, so a channel stays varied.
"""
from __future__ import annotations

import logging
import re

from .config import LOOKS

log = logging.getLogger(__name__)

WORDS = {
    "footage": {"city", "cities", "country", "countries", "island", "ocean", "sea", "river", "mountain", "forest", "desert",
                "animal", "animals", "wildlife", "nature", "travel", "food", "people", "village", "war", "battle", "army",
                "empire", "king", "queen", "ancient", "history", "historic", "building", "tower", "bridge", "space",
                "planet", "volcano", "storm", "weather", "ship", "train", "car", "street", "market", "factory", "farm",
                "palace", "castle", "museum", "festival", "culture", "tradition", "life", "lives", "world", "earth"},
    "motion": {"percent", "rate", "rates", "growth", "price", "prices", "cost", "costs", "inflation", "interest", "gdp",
               "economy", "market", "markets", "stock", "stocks", "salary", "income", "tax", "taxes", "debt", "budget",
               "ranking", "ranked", "richest", "biggest", "largest", "fastest", "compare", "compared", "versus", "vs",
               "statistics", "data", "chart", "numbers", "billion", "million", "trillion", "average", "per", "doubled",
               "fell", "rose", "increase", "decrease", "invest", "investing", "return", "returns", "profit", "loss"},
    "whiteboard": {"how", "why", "works", "work", "explained", "explain", "process", "system", "concept", "idea", "theory",
                   "steps", "step", "simple", "simply", "learn", "understand", "basics", "beginner", "beginners", "mind",
                   "brain", "psychology", "habit", "habits", "method", "rule", "rules", "principle", "cause", "causes",
                   "effect", "effects", "mistake", "mistakes", "strategy", "plan", "difference", "means", "meaning"},
}

PROMPT = """You choose how a YouTube video will be made. Three looks:
- footage: real stock video clips. Best when the story is about things a camera can film: places, nature, animals,
  people, events, history, travel, food, buildings, vehicles.
- motion: designed motion graphics (big animated numbers, charts, comparisons, timelines). Best when the story is
  driven by numbers and data: prices, rates, growth, rankings, money over time, "X vs Y".
- whiteboard: a hand-drawn whiteboard animation. Best for explaining how or why something works: a process, a system,
  a concept, a cause and its effects, step by step.

CHANNEL NICHE: {niche}
VIDEO TITLE: {title}
WHAT THE VIDEO SAYS (start of each scene):
{summary}
{recent}
Pick the ONE look that will make this video clearest and most engaging. Reply with JSON only:
{{"look": "footage|motion|whiteboard", "why": "one short sentence"}}"""


def scores(text: str) -> dict[str, float]:
    words = re.findall(r"[a-z]+", text.lower())
    out = {k: float(sum(1 for w in words if w in v)) for k, v in WORDS.items()}
    out["motion"] += len(re.findall(r"\d[\d,.]*\s*(%|percent|million|billion|trillion)|[$€£]\s?\d", text.lower())) * 1.5
    return out


def by_words(text: str, recent: list[str] | None = None) -> tuple[str, str]:
    sc = scores(text)
    ranked = sorted(sc, key=lambda k: -sc[k])
    best = ranked[0]
    if sc[best] == 0:
        best = "whiteboard" if re.search(r"\b(how|why)\b", text.lower()) else "footage"
        return _vary(best, ranked, sc, recent), "nothing stood out, so the safest look"
    return _vary(best, ranked, sc, recent), f"the script is mostly about {_reason(best)}"


def _reason(look: str) -> str:
    return {"footage": "things a camera can film", "motion": "numbers and data",
            "whiteboard": "how and why something works"}[look]


def _vary(best: str, ranked: list[str], sc: dict, recent: list[str] | None) -> str:
    """After three videos in a row in the same look, take the runner-up when it fits almost as well."""
    recent = recent or []
    if len(recent) >= 3 and all(r == best for r in recent[:3]):
        second = ranked[1]
        if sc.get(second, 0) >= sc.get(best, 0) * 0.7:
            return second
    return best


def choose(script, niche: str, llm=None, recent: list[str] | None = None) -> tuple[str, str]:
    """(look, why) for a written script. `recent`: the channel's latest looks, newest first."""
    text = " ".join([script.title, script.topic] + [s.narration for s in script.scenes])
    fallback = by_words(text, recent)
    if llm is None:
        return fallback
    from .llm import Offline

    if isinstance(llm, Offline):
        return fallback
    summary = "\n".join(f"- {s.narration.split('.')[0][:140]}" for s in script.scenes[:24])
    rec = f"THE CHANNEL'S LAST VIDEOS USED: {', '.join(recent[:4])} (variety helps, but clarity comes first)\n" if recent else ""
    try:
        out = llm.complete_json(PROMPT.format(niche=niche, title=script.title, summary=summary, recent=rec), temperature=0.2)
        look = str(out.get("look", "")).strip().lower()
        if look in LOOKS:
            return look, str(out.get("why", "")).strip()[:200] or _reason(look)
    except Exception as e:  # noqa: BLE001 - the word count decides instead
        log.warning("Look choice by AI failed: %s", e)
    return fallback
