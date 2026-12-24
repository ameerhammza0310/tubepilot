"""Channel analytics: how every published video is doing, kept over time.

Numbers come from two Google APIs, both through the channel's YouTube connection:
  - YouTube Data API: views, likes, comments (per video) and subscribers (per channel)
  - YouTube Analytics API: average % watched, minutes watched, subscribers gained per video
    (needs the yt-analytics.readonly permission; older connections lack it until reconnected)

Stored per channel in accounts/<account>/analytics/<channel>.json together with what the AI
learned from them (see learn.py) and the latest niche research (see research.py).
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone
from pathlib import Path

import requests

from . import publish, store, youtube
from .config import Settings, _read_json, _write_private_json, account_dir

log = logging.getLogger(__name__)

ANALYTICS_API = "https://youtubeanalytics.googleapis.com/v2/reports"
REFRESH_EVERY = 6 * 3600
HISTORY = 90


def _file(aid: str, channel: str) -> Path:
    return account_dir(aid) / "analytics" / f"{store.safe(channel)}.json"


def read(aid: str, channel: str) -> dict:
    return _read_json(_file(aid, channel))


def write(aid: str, channel: str, data: dict):
    _write_private_json(_file(aid, channel), data)


def update(aid: str, channel_id: str, **changes) -> dict:
    data = read(aid, channel_id)
    data.update(changes)
    write(aid, channel_id, data)
    return data


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def token_for(aid: str, channel: str) -> str | None:
    conn = publish.connections(aid, channel).get("youtube")
    s = Settings.load(aid)
    if not conn or not (s.google_client_id and s.google_client_secret):
        return None
    tok = youtube.access_token(conn, s.google_client_id, s.google_client_secret)
    publish.save_connection(aid, channel, "youtube", conn)
    return tok


def _published(aid: str, channel: str) -> list[tuple[Path, dict, dict]]:
    out = []
    for f in (store.projects_root(aid) / store.safe(channel)).glob("*/publish.json"):
        proj = store.read_project(f.parent)
        for j in publish.list_jobs(f.parent):
            if j.get("target") == "youtube" and j.get("status") == "done" and j.get("remote_id"):
                out.append((f.parent, proj, j))
    return out


def _channel_stats(token: str) -> dict:
    r = requests.get(f"{youtube.API}/channels", params={"part": "statistics", "mine": "true"},
                     headers={"Authorization": f"Bearer {token}"}, timeout=30)
    if r.status_code != 200:
        raise youtube.YouTubeError(youtube._err(r))
    items = r.json().get("items") or [{}]
    s = items[0].get("statistics", {})
    return {"subscribers": int(s.get("subscriberCount", 0)), "views": int(s.get("viewCount", 0)),
            "videos": int(s.get("videoCount", 0))}


def _deep_stats(token: str, ids: list[str], since: str) -> tuple[dict[str, dict], bool]:
    """Per-video watch numbers from the YouTube Analytics API. Returns (numbers, permission_missing)."""
    out: dict[str, dict] = {}
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        r = requests.get(ANALYTICS_API, params={
            "ids": "channel==MINE", "startDate": since, "endDate": date.today().isoformat(),
            "metrics": "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained",
            "dimensions": "video", "filters": "video==" + ",".join(chunk), "maxResults": 200,
        }, headers={"Authorization": f"Bearer {token}"}, timeout=30)
        if r.status_code in (401, 403):
            return out, True
        if r.status_code != 200:
            log.warning("YouTube Analytics: %s", youtube._err(r))
            continue
        body = r.json()
        cols = [c["name"] for c in body.get("columnHeaders", [])]
        for row in body.get("rows", []) or []:
            rec = dict(zip(cols, row))
            out[rec["video"]] = {"minutes": round(float(rec.get("estimatedMinutesWatched", 0)), 1),
                                 "avg_view_sec": round(float(rec.get("averageViewDuration", 0)), 1),
                                 "avg_view_pct": round(float(rec.get("averageViewPercentage", 0)), 1),
                                 "subs_gained": int(rec.get("subscribersGained", 0))}
    return out, False


def refresh(aid: str, channel: str) -> dict:
    """Fetch fresh numbers for the channel and every video it published. Returns the stored data."""
    token = token_for(aid, channel)
    if not token:
        raise ValueError("Connect YouTube on the channel page first")
    data = read(aid, channel)
    chan = _channel_stats(token)
    hist = data.get("history", [])
    today = date.today().isoformat()
    hist = [h for h in hist if h.get("date") != today] + [{"date": today, **chan}]
    pubs = _published(aid, channel)
    ids = [j["remote_id"] for _d, _p, j in pubs]
    basic = {}
    for i in range(0, len(ids), 50):
        basic.update(youtube.stats(token, ids[i:i + 50]))
    since = min((j.get("done_at", today)[:10] for _d, _p, j in pubs), default=today)
    deep, missing = _deep_stats(token, ids, since) if ids else ({}, False)
    now = _now()
    for d, _proj, j in pubs:
        vid = j["remote_id"]
        if vid not in basic:
            continue
        st = {**(j.get("stats") or {}), **basic[vid], **deep.get(vid, {}), "at": now}
        h = (j.get("history") or [])[-(HISTORY - 1):] + [{"at": now, "views": st["views"]}]
        publish.update_job(d, j["id"], stats=st, history=h)
    return update(aid, channel, channel=chan, history=hist[-HISTORY:], updated_at=now, refreshed=time.time(),
                  analytics_permission_missing=missing, error="")


def _age_days(iso: str) -> float:
    try:
        dt = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return 0.0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400)


def rows(aid: str, channel: str) -> list[dict]:
    """One row per published video/Short with its numbers and a performance score.

    Score compares like with like: views per day over the first 4 weeks, relative to the channel's
    median for the same kind (long video or Short). 1.0 = typical, 2.0 = twice as good.
    """
    out = []
    hooks: dict[Path, str] = {}
    for d, proj, j in _published(aid, channel):
        if d not in hooks:
            hooks[d] = (_read_json(d / "script.json").get("outline") or {}).get("best_hook", "")
        st = j.get("stats") or {}
        item = publish.items(proj).get(j["item"], {})
        age = _age_days(j.get("done_at", ""))
        views = int(st.get("views", 0))
        out.append({
            "experiment": proj.get("editorial_test", ""), "look": proj.get("look", ""),
            "timely": bool(proj.get("research", {}).get("current")),
            "project": proj.get("id"), "topic": proj.get("topic", ""), "hook": hooks[d],
            "title": item.get("title") or proj.get("title", ""), "short": bool(item.get("short", j["item"] != "video")),
            "url": j.get("url", ""), "published": j.get("done_at", ""), "age_days": round(age, 1),
            "views": views, "likes": int(st.get("likes", 0)), "comments": int(st.get("comments", 0)),
            "avg_view_pct": st.get("avg_view_pct"), "avg_view_sec": st.get("avg_view_sec"),
            "subs_gained": st.get("subs_gained"), "minutes": st.get("minutes"),
            "per_day": round(views / max(1.0, min(age, 28.0)), 1), "autopilot": bool(proj.get("autopilot")),
        })
    for kind in (True, False):
        group = sorted(r["per_day"] for r in out if r["short"] is kind and r["age_days"] >= 1)
        med = group[len(group) // 2] if group else 0
        for r in out:
            if r["short"] is kind:
                r["score"] = round(r["per_day"] / med, 2) if med and r["age_days"] >= 1 else None
    return sorted(out, key=lambda r: r["published"], reverse=True)


def due(aid: str, channel: str) -> bool:
    return time.time() - read(aid, channel).get("refreshed", 0) >= REFRESH_EVERY


def refresh_all():
    """Worker hook: refresh every connected channel whose numbers are older than REFRESH_EVERY."""
    from .config import list_accounts

    for aid in list_accounts():
        for ch in store.list_channels(aid):
            if not publish.connection_summary(aid, ch.id)["youtube"]["connected"] or not due(aid, ch.id):
                continue
            try:
                refresh(aid, ch.id)
            except Exception as e:  # noqa: BLE001
                log.warning("Analytics refresh failed for %s/%s: %s", aid, ch.id, e)
                update(aid, ch.id, refreshed=time.time(), error=str(e)[:300])
