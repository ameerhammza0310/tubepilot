"""Self-learning: turn the channel's own numbers into lessons the writer and idea generator follow.

Every few days (once there is enough data) the AI compares the best and worst performing videos
and Shorts, and writes short, concrete lessons ("Origin stories of money get 2x the views;
abstract policy topics flop"). They are stored with the analytics and fed into:
  - idea generation (what to make next, and how to score ideas)
  - the story plan and script (hooks, titles, structure)
Lessons the owner deletes stay deleted; the owner's own rules always win over learned ones.
"""
from __future__ import annotations

import logging
import time

from . import analytics
from .config import Channel
from .llm import LLM, Offline

log = logging.getLogger(__name__)

LEARN_EVERY = 3 * 86400
MIN_VIDEOS = 3  # published items at least MIN_AGE days old
MIN_AGE = 2.0
MAX_LESSONS = 10


def _fmt(r: dict) -> str:
    bits = [f'{r["views"]:,} views', f'{r["per_day"]:,}/day']
    if r.get("score") is not None:
        bits.append(f'{r["score"]}x typical')
    if r.get("avg_view_pct") is not None:
        bits.append(f'{r["avg_view_pct"]}% watched')
    if r.get("subs_gained") is not None:
        bits.append(f'+{r["subs_gained"]} subs')
    if r.get("experiment"):
        bits.append("planned test: " + r["experiment"][:180])
    if r.get("look"):
        bits.append("visuals: " + r["look"])
    if r.get("timely"):
        bits.append("current affairs")
    hook = f' | hook: "{r["hook"][:120]}"' if r.get("hook") else ""
    return f'- "{r["title"]}" (topic: {r["topic"][:100]}){hook} -> {", ".join(bits)}'


def evidence(aid: str, channel: str) -> tuple[str, int]:
    """Best and worst performers as text for the AI, and how many items had enough data."""
    rs = [r for r in analytics.rows(aid, channel) if r["age_days"] >= MIN_AGE and r.get("score") is not None]
    parts = []
    for short, label in ((False, "LONG VIDEOS"), (True, "SHORTS")):
        group = sorted((r for r in rs if r["short"] is short), key=lambda r: -r["score"])
        if len(group) < 2:
            continue
        k = min(5, max(1, len(group) // 2))
        parts.append(f"{label} - best:\n" + "\n".join(_fmt(r) for r in group[:k]))
        parts.append(f"{label} - worst:\n" + "\n".join(_fmt(r) for r in group[-k:]))
    return "\n\n".join(parts), len(rs)


def lessons(aid: str, channel: str) -> list[str]:
    return [x["text"] for x in analytics.read(aid, channel).get("lessons", [])]


def learn(aid: str, ch: Channel, llm: LLM, force: bool = False) -> list[dict]:
    data = analytics.read(aid, ch.id)
    if isinstance(llm, Offline):
        raise ValueError("Learning needs an AI key (Gemini or Groq) in Settings")
    text, n = evidence(aid, ch.id)
    if n < MIN_VIDEOS:
        raise ValueError(f"Not enough data yet: needs {MIN_VIDEOS} published videos or Shorts that are at least "
                         f"{int(MIN_AGE)} days old (has {n}).")
    old = data.get("lessons", [])
    removed = data.get("removed_lessons", [])[-30:]
    chan = data.get("channel", {})
    prompt = f"""You are the growth analyst for a YouTube channel. Study how its videos performed and write
the lessons that should guide its NEXT videos.

CHANNEL: {ch.name}
NICHE: {ch.niche}
AUDIENCE: {ch.audience}
SUBSCRIBERS: {chan.get("subscribers", "unknown")}

PERFORMANCE ("x typical" compares views per day with the channel's median for the same kind):
{text}

CURRENT LESSONS (keep, sharpen, or drop them based on the new numbers):
{chr(10).join(f"- {x['text']}" for x in old) or "- (none yet)"}

THE OWNER DELETED THESE, DO NOT SUGGEST THEM AGAIN:
{chr(10).join(f"- {x}" for x in removed) or "- (none)"}

Rules:
- At most {MAX_LESSONS} lessons, each one sentence, concrete and actionable (topics, angles, hooks, titles,
  pacing, Shorts vs long videos). Name the pattern AND the evidence ("...: the 3 best videos all did this").
- Compare retention and views within each format. Reassess previous experiments and look for
  counterexamples. Treat planned tests as hypotheses, never proof of execution or causality.
  Suggest one measurable change at a time. Don't let past popularity override a specific viewer brief.
- Only claim what the numbers support. With little data, write fewer, more careful lessons.
- Never suggest misleading clickbait, asking for subscribes in the voice, or breaking YouTube policies.

Reply with JSON only: {{"lessons": [{{"text": "", "area": "topics|hooks|titles|shorts|style", "confidence": "low|medium|high"}}],
  "next_topics": ["3-5 concrete topic directions to try next"]}}"""
    out = llm.complete_json(prompt, temperature=0.4)
    items = out.get("lessons", []) if isinstance(out, dict) else []
    new = []
    for it in items[:MAX_LESSONS]:
        t = str(it.get("text", "")).strip() if isinstance(it, dict) else str(it).strip()
        if t:
            new.append({"text": t[:300], "area": str(it.get("area", "")) if isinstance(it, dict) else "",
                        "confidence": str(it.get("confidence", "")) if isinstance(it, dict) else ""})
    directions = [str(x)[:200] for x in (out.get("next_topics") or [])][:5] if isinstance(out, dict) else []
    analytics.update(aid, ch.id, lessons=new, directions=directions, learned=time.time(), learned_from=n, learn_note="")
    log.info("Learned %d lessons for %s/%s from %d videos", len(new), aid, ch.id, n)
    return new


def remove(aid: str, channel: str, index: int) -> list[dict]:
    data = analytics.read(aid, channel)
    ls = data.get("lessons", [])
    if 0 <= index < len(ls):
        gone = ls.pop(index)
        data.setdefault("removed_lessons", []).append(gone["text"])
        analytics.write(aid, channel, data)
    return ls


def due(aid: str, channel: str) -> bool:
    data = analytics.read(aid, channel)
    return time.time() - data.get("learned", 0) >= LEARN_EVERY and bool(data.get("refreshed"))


def learn_all():
    """Worker hook: re-learn for channels whose lessons are older than LEARN_EVERY."""
    from . import store
    from .config import Settings, list_accounts
    from .llm import get_llm

    for aid in list_accounts():
        for ch in store.list_channels(aid):
            if not due(aid, ch.id):
                continue
            try:
                learn(aid, ch, get_llm(Settings.load(aid)))
            except ValueError as e:
                analytics.update(aid, ch.id, learned=time.time() - LEARN_EVERY + 86400, learn_note=str(e))  # retry tomorrow
            except Exception as e:  # noqa: BLE001
                log.warning("Learning failed for %s/%s: %s", aid, ch.id, e)
                analytics.update(aid, ch.id, learned=time.time() - LEARN_EVERY + 6 * 3600, learn_note=str(e)[:300])
