"""Niche research with real YouTube data: which recent videos in the niche are getting views.

Uses the YouTube Data API search (3 searches per run; 1 quota unit each since 2026) with the
YouTube API key from Settings, or the channel's YouTube connection if no key is set. Results are
kept for RESEARCH_EVERY so the free daily quota stays free for uploads.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

import requests

from . import analytics, youtube
from .config import Channel, Settings

log = logging.getLogger(__name__)

RESEARCH_EVERY = 3 * 86400
SEARCHES = 3
LOOKBACK_DAYS = 21


def _queries(ch: Channel) -> list[str]:
    q = [k.strip() for k in ch.seed_keywords if k.strip()]
    if not q:
        q = [ch.niche]
    offset = datetime.now(timezone.utc).date().toordinal() % len(q)
    return (q[offset:] + q[:offset])[:SEARCHES]


def _auth(settings: Settings, aid: str, channel: str) -> tuple[dict, dict]:
    if settings.youtube_api_key:
        return {"key": settings.youtube_api_key}, {}
    tok = analytics.token_for(aid, channel)
    if tok:
        return {}, {"Authorization": f"Bearer {tok}"}
    raise ValueError("Add a YouTube API key in Settings (or connect YouTube) to research the niche")


def _get(path: str, params: dict, key: dict, headers: dict) -> dict:
    r = requests.get(f"{youtube.API}/{path}", params={**params, **key}, headers=headers, timeout=30)
    if r.status_code != 200:
        raise youtube.YouTubeError(youtube._err(r))
    return r.json()


def run(aid: str, ch: Channel, settings: Settings) -> dict:
    key, headers = _auth(settings, aid, ch.id)
    since = (datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    from . import publish

    own = publish.connections(aid, ch.id).get("youtube", {}).get("channel_id", "")
    found: dict[str, dict] = {}
    queries = _queries(ch)
    for index, q in enumerate(queries):
        body = _get("search", {"part": "snippet", "q": q, "type": "video", "order": "date" if index == 0 else "viewCount", "maxResults": 25,
                               "publishedAfter": since, "relevanceLanguage": ch.language or "en",
                               "videoDuration": "medium"}, key, headers)
        for it in body.get("items", []):
            vid = it.get("id", {}).get("videoId")
            sn = it.get("snippet", {})
            if vid and sn.get("channelId") != own:
                found[vid] = {"id": vid, "title": sn.get("title", ""), "channel": sn.get("channelTitle", ""),
                              "published": sn.get("publishedAt", ""), "query": q}
    ids = list(found)
    for i in range(0, len(ids), 50):
        body = _get("videos", {"part": "statistics", "id": ",".join(ids[i:i + 50])}, key, headers)
        for it in body.get("items", []):
            found[it["id"]]["views"] = int(it.get("statistics", {}).get("viewCount", 0))
    now = datetime.now(timezone.utc)
    vids = []
    for v in found.values():
        try:
            age = max(1.0, (now - datetime.fromisoformat(v["published"].replace("Z", "+00:00"))).days)
        except ValueError:
            age = LOOKBACK_DAYS
        v["per_day"] = round(v.get("views", 0) / age)
        v["title"] = _unescape(v["title"])
        vids.append(v)
    vids.sort(key=lambda v: -v["per_day"])
    res = {"at": now.isoformat(timespec="seconds"), "queries": queries, "videos": vids[:20]}
    analytics.update(aid, ch.id, research=res, researched=time.time())
    return res


def _unescape(t: str) -> str:
    import html

    return html.unescape(t)


def cached(aid: str, ch: Channel, settings: Settings, refresh_if_old: bool = True) -> dict | None:
    """The latest research; runs a new one if it is older than RESEARCH_EVERY (and a key is available)."""
    data = analytics.read(aid, ch.id)
    if refresh_if_old and time.time() - data.get("researched", 0) >= RESEARCH_EVERY:
        try:
            return run(aid, ch, settings)
        except Exception as e:  # noqa: BLE001 - research is a bonus; ideas still work without it
            log.info("Niche research skipped: %s", e)
            analytics.update(aid, ch.id, researched=time.time() - RESEARCH_EVERY + 6 * 3600)  # try again in 6 h
    return data.get("research")


def digest(research: dict | None, n: int = 12) -> str:
    if not research or not research.get("videos"):
        return ""
    # Older caches had a four-month window. Do not let those titles back into the writer.
    cutoff = (datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)).date().isoformat()
    lines = [f'- {v.get("published", "")[:10]} "{v["title"]}" ({v["channel"]}): {v.get("views", 0):,} views, ~{v["per_day"]:,}/day'
             for v in research["videos"][:n] if v.get("published", "")[:10] >= cutoff]
    return "\n".join(lines)
