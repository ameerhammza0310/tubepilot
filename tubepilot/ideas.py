"""AI video ideas for a channel, informed by real YouTube data when available:
what is getting views in the niche right now (research.py) and what worked on this channel (learn.py)."""
from __future__ import annotations

from .config import Channel
from .llm import LLM, Offline


def generate_ideas(ch: Channel, llm: LLM, existing: list[str], n: int = 10, context: dict | None = None) -> list[dict]:
    if isinstance(llm, Offline):
        return [{"topic": f"Test idea {i + 1} for {ch.name}", "angle": "Add a Gemini key for real ideas", "score": 5, "source": "offline"} for i in range(3)]
    avoid = "\n".join(f"- {t}" for t in existing[:60]) or "- (none yet)"
    prompt = f"""Suggest {n} YouTube video ideas for this channel.

CHANNEL: {ch.name}
NICHE: {ch.niche}
AUDIENCE: {ch.audience}
RULES: {'; '.join(ch.rules) or 'none'}
{_context_text(context or {})}
Already done or planned (do not repeat or closely copy):
{avoid}

Each idea must have built-in tension: a mystery, a loss, a danger, a contradiction or a surprising "why".
Prefer evergreen topics people actually search for, told from an original angle.
Use the data above when it is there: lean into what demonstrably works, but never copy a competitor's title or
angle; find a fresher, more original take on proven demand.
Score each 1-10 for click potential (curiosity + broad appeal) and how well it suits a stock-footage explainer.

Reply with JSON only: {{"ideas": [{{"topic": "the video topic as a short sentence", "angle": "the hook/angle in one line", "score": 8}}]}}"""
    data = llm.complete_json(prompt, temperature=0.95)
    items = data.get("ideas", data) if isinstance(data, dict) else data
    out = []
    for it in items if isinstance(items, list) else []:
        if isinstance(it, dict) and str(it.get("topic", "")).strip():
            try:
                score = max(1, min(10, int(it.get("score", 5))))
            except (TypeError, ValueError):
                score = 5
            out.append({"topic": str(it["topic"]).strip()[:160], "angle": str(it.get("angle", ""))[:240], "score": score, "source": "ai"})
    return sorted(out, key=lambda i: -i["score"])


def _context_text(c: dict) -> str:
    parts = []
    if c.get("lessons"):
        parts.append("WHAT WORKS ON THIS CHANNEL (learned from its own analytics):\n" + "\n".join(f"- {x}" for x in c["lessons"]))
    if c.get("directions"):
        parts.append("DIRECTIONS THE ANALYST SUGGESTED TRYING NEXT:\n" + "\n".join(f"- {x}" for x in c["directions"]))
    if c.get("own"):
        parts.append("THIS CHANNEL'S RESULTS SO FAR:\n" + c["own"])
    if c.get("research"):
        parts.append("GETTING VIEWS IN THIS NICHE RIGHT NOW (real YouTube data, recent videos by views per day):\n" + c["research"])
    return ("\n" + "\n\n".join(parts) + "\n") if parts else ""


def idea_context(aid: str, ch: Channel, settings, research_now: bool = True) -> dict:
    """Everything the idea generator should know; every part is optional."""
    from . import analytics, learn, research

    data = analytics.read(aid, ch.id)
    own, _n = learn.evidence(aid, ch.id)
    return {"lessons": [x["text"] for x in data.get("lessons", [])], "directions": data.get("directions", []),
            "own": own, "research": research.digest(research.cached(aid, ch, settings, refresh_if_old=research_now))}
