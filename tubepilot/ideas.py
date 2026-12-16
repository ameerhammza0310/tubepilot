"""AI video ideas for a channel (phase 3 adds real competitor data on top of this)."""
from __future__ import annotations

from .config import Channel
from .llm import LLM, Offline


def generate_ideas(ch: Channel, llm: LLM, existing: list[str], n: int = 10) -> list[dict]:
    if isinstance(llm, Offline):
        return [{"topic": f"Test idea {i + 1} for {ch.name}", "angle": "Add a Gemini key for real ideas", "score": 5, "source": "offline"} for i in range(3)]
    avoid = "\n".join(f"- {t}" for t in existing[:60]) or "- (none yet)"
    prompt = f"""Suggest {n} YouTube video ideas for this channel.

CHANNEL: {ch.name}
NICHE: {ch.niche}
AUDIENCE: {ch.audience}
RULES: {'; '.join(ch.rules) or 'none'}

Already done or planned (do not repeat or closely copy):
{avoid}

Each idea must have built-in tension: a mystery, a loss, a danger, a contradiction or a surprising "why".
Prefer evergreen topics people actually search for, told from an original angle.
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
