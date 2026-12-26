"""Full autopilot: approve and schedule finished autopilot videos without waiting for a person.

Every channel has a posting plan:
  - the long video on `post_days` at `post_time` (one per day)
  - `shorts_per_day` Shorts every day, one in each of `short_times`, taken from any finished video
    (each Short only after its own long video is up, so it can link to it)
`schedule()` puts an approved video on the plan; Full autopilot calls it by itself after the checks pass.

When an autopilot video finishes rendering, `after_render` looks at its quality checks. If any
check is "bad" (for example the backup robot voice was used) the video waits in Review instead,
with a note saying why. Otherwise it is approved and each file is given the next free slot.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import publish, store
from .config import Channel, Settings

log = logging.getLogger(__name__)

LEAD = timedelta(minutes=10)  # never schedule closer than this to now
MAX_DAYS_AHEAD = 30
BACKLOG_DAYS = 3  # stop making new videos when this many days of long videos are already waiting


def _tz(name: str):
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return timezone.utc


def _parse(at: str) -> datetime:
    dt = datetime.fromisoformat(at)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def channel_jobs(aid: str, channel: str) -> list[tuple[Path, dict, dict]]:
    """(project dir, project, job) for every YouTube job of the channel."""
    root = store.projects_root(aid) / store.safe(channel)
    out = []
    for f in root.glob("*/publish.json"):
        proj = store.read_project(f.parent)
        for j in publish.list_jobs(f.parent):
            if j.get("target") == "youtube":
                out.append((f.parent, proj, j))
    return out


def _is_short(proj: dict, item: str) -> bool:
    it = publish.items(proj).get(item)
    return bool(it["short"]) if it else item != "video"


def _taken(aid: str, channel: str, tz) -> tuple[set[str], set[str]]:
    """Days (YYYY-MM-DD local) that already have a long video, and exact Short slot times taken."""
    long_days, short_slots = set(), set()
    for _d, proj, j in channel_jobs(aid, channel):
        if j.get("status") not in ("scheduled", "running", "done"):
            continue
        local = _parse(j["at"]).astimezone(tz)
        if _is_short(proj, j["item"]):
            short_slots.add(local.strftime("%Y-%m-%d %H:%M"))
        else:
            long_days.add(local.strftime("%Y-%m-%d"))
    return long_days, short_slots


WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _slots(now: datetime, times: list[str], tz, days: int = MAX_DAYS_AHEAD, weekdays: list[str] | None = None):
    local_now = now.astimezone(tz)
    for n in range(days + 1):
        day = (local_now + timedelta(days=n)).date()
        if weekdays and WEEKDAYS[day.weekday()] not in weekdays:
            continue
        for t in sorted(times):
            h, m = map(int, t.split(":"))
            at = datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
            if at >= local_now + LEAD:
                yield at


def plan(aid: str, ch: Channel, proj: dict, settings: Settings, now: datetime | None = None,
         d: Path | None = None) -> list[dict]:
    """Publish requests (UTC times) for this project's video and Shorts in the next free slots of the plan.
    Items already scheduled or posted (in project folder `d`) are left alone."""
    tz = _tz(settings.timezone)
    now = now or datetime.now(timezone.utc)
    long_days, short_slots = _taken(aid, ch.id, tz)
    reqs = []
    avail = publish.items(proj)
    used = {j["item"]: j for j in publish.list_jobs(d)
            if j.get("target") == "youtube" and j.get("status") in ("scheduled", "running", "done")} if d else {}
    after = now  # Shorts go up after their long video, so they can link to it
    if "video" in used:
        after = max(now, _parse(used["video"]["at"]))
    elif "video" in avail:
        for at in _slots(now, [ch.post_time], tz, weekdays=ch.post_days):
            if at.strftime("%Y-%m-%d") not in long_days:
                reqs.append({"target": "youtube", "item": "video", "at": at.astimezone(timezone.utc).isoformat(timespec="seconds"),
                             "privacy": ch.yt_privacy})
                long_days.add(at.strftime("%Y-%m-%d"))
                after = at.astimezone(timezone.utc)
                break
    shorts = [k for k, v in avail.items() if v["short"] and k not in used]
    if shorts and ch.short_times:
        free = (at for at in _slots(after, ch.short_times, tz) if at.strftime("%Y-%m-%d %H:%M") not in short_slots)
        for item in shorts:
            at = next(free, None)
            if at is None:
                break
            reqs.append({"target": "youtube", "item": item, "at": at.astimezone(timezone.utc).isoformat(timespec="seconds"),
                         "privacy": ch.yt_privacy})
    return reqs


def hold_reason(aid: str, ch: Channel, proj: dict) -> str | None:
    """Why this video must wait for a person instead of being posted automatically (None = OK to post)."""
    if proj.get("status") != "ready":
        return "the video is not finished"
    bad = [c["text"] for c in proj.get("checks", []) if c.get("level") == "bad"]
    if bad:
        return "quality check failed: " + bad[0]
    if not publish.connection_summary(aid, ch.id)["youtube"]["connected"]:
        return "YouTube is not connected for this channel"
    settings = Settings.load(aid)
    if not (settings.google_client_id and settings.google_client_secret):
        return "the Google client ID and secret are missing in Settings"
    return None


def after_render(aid: str, d: Path, now: datetime | None = None) -> list[dict]:
    """Called by the worker when a video finishes. Approves and schedules it if the channel allows."""
    from .pipeline import Project

    pr = Project(d)
    proj = pr.data
    if not proj.get("autopilot"):
        return []
    try:
        ch = store.get_channel(aid, proj["channel"])
    except (KeyError, ValueError):
        return []
    if not ch.auto_publish or proj.get("status") != "ready" or proj.get("review") == "approved":
        return []
    why = hold_reason(aid, ch, proj)
    if why:
        pr.data["auto_hold"] = f"Not posted automatically: {why}. Check it and publish it yourself."
        pr.save()
        log.info("Autopilot held %s: %s", d.name, why)
        return []
    reqs = plan(aid, ch, proj, Settings.load(aid), now, d)
    if not reqs:
        pr.data["auto_hold"] = "Not posted automatically: no free posting slot in the next 30 days."
        pr.save()
        return []
    pr.data.update(review="approved", approved_by="autopilot")
    pr.data.pop("auto_hold", None)
    pr.save()
    jobs = publish.add_jobs(d, reqs, base_url="")
    log.info("Autopilot scheduled %s: %d posts", d.name, len(jobs))
    return jobs


def schedule(aid: str, d: Path, now: datetime | None = None) -> list[dict]:
    """Put an approved video (and its Shorts) on the channel's posting plan. Returns the new posts."""
    proj = store.read_project(d) or {}
    ch = store.get_channel(aid, proj["channel"])
    if proj.get("review") != "approved":
        raise ValueError("Approve the video first")
    if not publish.connection_summary(aid, ch.id)["youtube"]["connected"]:
        raise ValueError("Connect YouTube for this channel first (Channels page)")
    reqs = plan(aid, ch, proj, Settings.load(aid), now, d)
    return publish.add_jobs(d, reqs, base_url="") if reqs else []


def backlog_days(aid: str, ch: Channel, settings: Settings, now: datetime | None = None) -> int:
    """How many future days already have a long video waiting (scheduled, or rendered/rendering)."""
    tz = _tz(settings.timezone)
    today = (now or datetime.now(timezone.utc)).astimezone(tz).strftime("%Y-%m-%d")
    days = {_parse(j["at"]).astimezone(tz).strftime("%Y-%m-%d") for _d, proj, j in channel_jobs(aid, ch.id)
            if j.get("status") == "scheduled" and not _is_short(proj, j["item"])}
    waiting = sum(1 for p in store.list_projects(aid, ch.id)  # long videos only: daily Shorts have their own count
                  if p.get("autopilot") and p.get("format", "long") != "short" and p.get("status") not in ("ready", "failed"))
    return len([x for x in days if x >= today]) + waiting


def short_backlog(aid: str, ch: Channel, now: datetime | None = None) -> float:
    """How many days of Shorts are already waiting (scheduled for later, or made/being made and not posted)."""
    now = now or datetime.now(timezone.utc)
    waiting = sum(1 for _d, proj, j in channel_jobs(aid, ch.id)
                  if j.get("status") == "scheduled" and _is_short(proj, j["item"]) and _parse(j["at"]) > now)
    for p in store.list_projects(aid, ch.id):
        if p.get("format") == "short" and p.get("autopilot") and p.get("status") not in ("failed",) and p.get("review") != "approved":
            waiting += 1
    return waiting / max(1, ch.shorts_per_day)


def upcoming(aid: str, channel: str, tz_name: str, limit: int = 30) -> list[dict]:
    tz = _tz(tz_name)
    rows = []
    for d, proj, j in channel_jobs(aid, channel):
        if j.get("status") not in ("scheduled", "running"):
            continue
        it = publish.items(proj).get(j["item"], {})
        rows.append({"at": j["at"], "local": _parse(j["at"]).astimezone(tz).strftime("%a %d %b, %H:%M"),
                     "short": bool(it.get("short")), "title": it.get("title") or proj.get("title", ""),
                     "project": d.name, "status": j["status"]})
    return sorted(rows, key=lambda r: _parse(r["at"]))[:limit]


def move(aid: str, channel: str, job_id: str, step: int) -> bool:
    """Swap a scheduled post's time with its neighbour of the same kind (step -1 = earlier, 1 = later)."""
    rows = [(d, p, j) for d, p, j in channel_jobs(aid, channel) if j.get("status") == "scheduled"]
    mine = next((r for r in rows if r[2]["id"] == job_id), None)
    if not mine:
        return False
    short = _is_short(mine[1], mine[2]["item"])
    line = sorted((r for r in rows if _is_short(r[1], r[2]["item"]) == short), key=lambda r: _parse(r[2]["at"]))
    i = next(n for n, r in enumerate(line) if r[2]["id"] == job_id)
    k = i + (1 if step > 0 else -1)
    if not 0 <= k < len(line):
        return False
    a, b = line[i], line[k]
    publish.update_job(a[0], a[2]["id"], at=b[2]["at"])
    publish.update_job(b[0], b[2]["id"], at=a[2]["at"])
    return True
