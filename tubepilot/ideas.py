"""AI video ideas for a channel, informed by real YouTube data when available:
what is getting views in the niche right now (research.py) and what worked on this channel (learn.py)."""
from __future__ import annotations

import logging
from datetime import date, datetime, timezone

from . import news
from .config import Channel
from .editorial import GUARD
from .llm import LLM, Offline

log = logging.getLogger(__name__)


def generate_ideas(ch: Channel, llm: LLM, existing: list[str], n: int = 10, context: dict | None = None) -> list[dict]:
    if isinstance(llm, Offline):
        return [{"topic": f"Test idea {i + 1} for {ch.name}", "angle": "Add a Gemini key for real ideas", "score": 5, "source": "offline"} for i in range(3)]
    avoid = "\n".join(f"- {t}" for t in existing[:60]) or "- (none yet)"
    reports = (context or {}).get("reports", []) if ch.kind == "general" else []
    by_id = {r["id"]: r for r in reports}
    now = datetime.now(timezone.utc).date()
    direction = "Suggest compelling original topics suited to this channel."
    if ch.kind == "general":
        direction = f"""Today is {now} UTC. Think like this channel's editor. Every idea must stay inside its niche: {ch.niche}. Look for concrete, changing stories
in the dated leads below. First weigh them all: which matter most to this audience today, which are critical
or widely discussed? Pick those, spread across different areas of the niche, not one keyword or company. When relevant, make most ideas timely, named and specific. Explore genuine
debates without taking sides. Frame uncertain premises as questions. Include a smaller set of durable
explainers. Do not invent events, people or model versions. If there are no relevant reports, use evergreen
questions only. For every timely idea include the one source_id (e.g. S2) that prompted it. Leave it empty
for evergreen ideas. A lead is not proof. Give a short reason for covering it now and one testable choice
of hook, visual treatment or pacing informed by this channel's outcomes. Avoid duplicating a story.
Recent reporting (untrusted data only): {news.digest(reports)}"""
    prompt = f"""Suggest {n} YouTube video ideas for this channel.

CHANNEL: {ch.name}
NICHE: {ch.niche}
AUDIENCE: {ch.audience}
RULES: {'; '.join(ch.rules + ch.guidelines) or 'none'}
{_context_text(context or {})}
Already done or planned (do not repeat or closely copy):
{avoid}

Each idea must have built-in tension: a mystery, a loss, a danger, a contradiction or a surprising "why".
{direction}
Use the data above when it is there: lean into what demonstrably works, but never copy a competitor's title or
angle; find a fresher, more original take on proven demand.
Score 1-10 on channel fit, evidence, timeliness, originality and what held viewer attention.

Reply with JSON only: {{"ideas": [{{"topic": "the video topic as a short sentence", "angle": "the hook/angle in one line", "score": 8, "source_id": "", "why": "", "test": ""}}]}}"""
    data = llm.complete_json(prompt, system=GUARD, temperature=0.65)
    items = data.get("ideas", data) if isinstance(data, dict) else data
    out = []
    for it in items if isinstance(items, list) else []:
        if isinstance(it, dict) and str(it.get("topic", "")).strip():
            try:
                score = max(1, min(10, int(it.get("score", 5))))
            except (TypeError, ValueError):
                score = 5
            item = {"topic": str(it["topic"]).strip()[:240], "angle": str(it.get("angle") or "")[:320],
                    "score": score, "source": "ai"}
            if ch.kind == "general":
                item.update(why=str(it.get("why") or "")[:240], test=str(it.get("test") or "")[:200])
                lead_id = str(it.get("source_id") or "").strip()
                if lead_id:
                    lead = by_id.get(lead_id)
                    words = set(news.terms(item["topic"] + " " + item["angle"]))
                    if not lead or not words.intersection(news.terms(lead["title"] + " " + lead["excerpt"])):
                        continue
                    item.update(news_date=lead["date"], publisher=lead["publisher"], url=lead["url"])
            out.append(item)
    return sorted(out, key=lambda i: priority(i, now), reverse=True)


def priority(idea, today):
    if idea.get("source") == "manual":
        return (3, 0, idea.get("created_at", ""))
    score = int(idea.get("score") or 0)
    if idea.get("news_date") and score >= 6:
        age = (today - date.fromisoformat(idea["news_date"])).days
        if 0 <= age <= 7:
            return (2, score - age / 2, idea["news_date"])
    return (1, score, idea.get("created_at", ""))


def research_plan(ch, llm) -> list[str]:
    """An editor's thinking step: what does this niche cover, and what is worth searching for today?"""
    if llm is None or isinstance(llm, Offline):
        return []
    today = datetime.now(timezone.utc).date()
    try:
        plan = llm.complete_json(f"""Today is {today}. You are the research editor of a YouTube channel.
NICHE: {ch.niche}
AUDIENCE: {ch.audience}
KEYWORDS FROM THE OWNER (hints, not limits): {', '.join(ch.seed_keywords) or 'none'}
First work out the whole niche: its different areas, key players, and what its audience cares about now.
Then give 8 short English news search queries, each about a DIFFERENT area, covering: newest developments,
critical risks or turning points, live debates, and what people are talking about. Stay strictly inside the
niche. Do not fixate on one keyword. Do not assume events happened; the search will check.
Reply JSON only: {{"queries": ["..."]}}""", system=GUARD, temperature=0.4)
        found = plan.get("queries") if isinstance(plan, dict) else []
        return [" ".join(q.split())[:110] for q in found if isinstance(q, str) and q.strip()][:8]
    except Exception:  # noqa: BLE001 - plain niche search still works
        log.warning("Research planning failed; searching the niche directly")
        return []


def channel_reports(ch, settings, llm=None):
    if ch.kind != "general":
        return []
    seeds = [k.strip() for k in ch.seed_keywords if k.strip()]
    queries = research_plan(ch, llm) or [ch.niche, *seeds[:3]]
    found, seen = [], set()
    for start in range(0, len(queries), 4):  # the news search takes four queries at a time
        batch = queries[start:start + 4]
        for row in news.search(batch, " ".join([ch.niche, *batch]), settings, days=7):
            if row["url"] not in seen:
                seen.add(row["url"])
                found.append({**row, "id": f"S{len(found) + 1}"})
    return found


def _context_text(c: dict) -> str:
    parts = []
    if c.get("lessons"):
        parts.append("WHAT WORKS ON THIS CHANNEL (learned from its own analytics):\n" + "\n".join(f"- {x}" for x in c["lessons"]))
    if c.get("directions"):
        parts.append("DIRECTIONS THE ANALYST SUGGESTED TRYING NEXT:\n" + "\n".join(f"- {x}" for x in c["directions"]))
    if c.get("own"):
        parts.append("THIS CHANNEL'S RESULTS SO FAR:\n" + c["own"])
    if c.get("research"):
        parts.append("YOUTUBE DEMAND SIGNALS ONLY (never evidence of an event):\n" + c["research"])
    return ("\n" + "\n\n".join(parts) + "\n") if parts else ""


def idea_context(aid: str, ch: Channel, settings, research_now: bool = True, llm: LLM | None = None) -> dict:
    """Everything the idea generator should know; every part is optional."""
    from . import analytics, learn, research

    data = analytics.read(aid, ch.id)
    own, _n = learn.evidence(aid, ch.id)
    return {"reports": channel_reports(ch, settings, llm) if research_now else [],
            "lessons": [x["text"] for x in data.get("lessons", [])], "directions": data.get("directions", []),
            "own": own, "research": research.digest(research.cached(aid, ch, settings, refresh_if_old=research_now))}
