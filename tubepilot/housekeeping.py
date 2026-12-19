"""Keeps the server's disk from filling up.

What takes space: each video folder holds the final video, a preview, the Shorts, and "work" files
(edit pieces, voice). The free stock footage cache grows too. TubePilot cleans up by itself:

  1. Right after a video is edited: the edit pieces are deleted (only the finished files, the voice
     and a caption-free copy for thumbnail frames are kept).
  2. KEEP_DAYS after a video and ALL its Shorts are posted (default 7, set in Settings -> Storage):
     the video files are deleted. YouTube keeps the video; TubePilot keeps the script, thumbnail,
     title, links and stats, so analytics and learning keep working.
  3. Rejected videos: their files are deleted KEEP_DAYS after they were rejected.
  4. Autopilot videos nobody reviewed for STALE_DAYS (Review-first mode left alone): their files are
     deleted too, so a forgotten queue never fills the disk.
  5. The stock footage cache is kept under STOCK_CAP_GB (oldest unused clips go first).
  6. When free space drops under LOW_FREE_GB, steps 2-4 run at once, without waiting; under
     STOP_FREE_GB autopilot stops starting new videos until space is freed.

Sized for several channels at once (e.g. a normal channel, a quiz channel and a story channel, each with
long videos and daily Shorts): see estimate() for what a channel plan keeps on disk.
"""
from __future__ import annotations

import logging
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from . import publish, store
from .config import data_root, list_accounts, read_account

log = logging.getLogger(__name__)
KEEP_DAYS = 7
KEEP_CHOICES = (0, 1, 3, 7, 14, 30)  # 0 = keep the files forever
STOCK_CAP_GB = 8
LOW_FREE_GB = 12
STOP_FREE_GB = 6
STALE_DAYS = 30
# Typical space one video takes until it is cleaned (video, preview, Shorts, voice, picture-only copy), MB
VIDEO_MB = {"footage": 700, "motion": 450, "whiteboard": 300, "quiz": 300, "storybook": 450, "auto": 550}
SHORT_MB = 60
SYSTEM_GB = 8  # the system, the app, its tools and logs
_last_run = 0.0


def free_gb() -> float:
    return shutil.disk_usage(data_root()).free / 1e9


def keep_days(aid: str) -> int:
    v = read_account(aid).get("keep_days", KEEP_DAYS)
    try:
        v = int(v)
    except (TypeError, ValueError):
        return KEEP_DAYS
    return v if v in KEEP_CHOICES else KEEP_DAYS


def _size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0


def _rm(p: Path) -> int:
    n = _size(p)
    if p.is_dir():
        shutil.rmtree(p, ignore_errors=True)
    elif p.exists():
        p.unlink(missing_ok=True)
    return n


def _ts(iso: str | None) -> float:
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def tidy_work(d: Path) -> int:
    """Delete the edit pieces of a finished video. Keeps work/voice and the caption-free long video."""
    work = d / "work"
    freed = 0
    if not work.exists():
        return 0
    for sub in work.iterdir():
        if sub.name in ("voice", "pics", "pics_v"):  # the voice and a story's paintings: a re-edit needs them
            continue
        if sub.name == "long" and sub.is_dir():
            for f in sub.iterdir():
                if not (f.name.startswith("video_h_") and f.suffix == ".mp4"):
                    freed += _rm(f)
        else:
            freed += _rm(sub)
    return freed


def posted_at(d: Path) -> float | None:
    """When the last item of this video was posted, once everything it was going to post is done; else None."""
    jobs = publish.list_jobs(d)
    if not jobs or any(j.get("status") in ("scheduled", "running") for j in jobs):
        return None
    done = [j for j in jobs if j.get("status") == "done"]
    has_long = bool(store.read_project(d).get("outputs", {}).get("video"))
    if not done or (has_long and not any(j.get("item") == "video" for j in done)):  # a Short on its own: its post
        return None
    return max(_ts(j.get("done_at")) for j in done)


def clean_project(d: Path, reason: str) -> int:
    """Delete a video's big files; keep everything that describes it (script, thumbnail, links, stats)."""
    from .pipeline import Project

    pr = Project(d)
    freed = sum(_rm(f) for f in [d / "video.mp4", d / "preview.mp4", *d.glob("short_*.mp4"), d / "work"])
    cur = pr.data.get("thumb_current")
    for v in pr.data.get("thumbs", []):  # older thumbnail versions; the one in use stays
        if v.get("n") != cur:
            freed += sum(_rm(d / v[k]) for k in ("file", "bg") if v.get(k))
    pr.data["thumbs"] = [v for v in pr.data.get("thumbs", []) if v.get("n") == cur]
    out = pr.data.get("outputs", {})
    pr.data["outputs"] = {k: v for k, v in out.items() if k == "thumbnail"}
    pr.data["cleaned"] = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "reason": reason,
                          "freed_mb": round(freed / 1e6)}
    pr.save()
    log.info("Freed %.0f MB from %s (%s)", freed / 1e6, d.name, reason)
    return freed


def trim_stock(cap_gb: float = STOCK_CAP_GB) -> int:
    root = data_root() / "stock"
    if not root.exists():
        return 0
    files = [f for f in root.rglob("*") if f.is_file()]
    total = sum(f.stat().st_size for f in files)
    cap = cap_gb * 1e9
    if total <= cap:
        return 0
    freed = 0
    for f in sorted(files, key=lambda f: max(f.stat().st_atime, f.stat().st_mtime)):  # least recently used first
        if total - freed <= cap * 0.8:
            break
        freed += _rm(f)
    log.info("Stock footage cache trimmed by %.0f MB", freed / 1e6)
    return freed


YT_DATA_DAYS = 30  # YouTube API policy: stored YouTube data is refreshed, or deleted, within 30 days


def purge_stale_youtube_data(aid: str, now: float | None = None) -> int:
    """Delete stored YouTube statistics that could not be refreshed for YT_DATA_DAYS (e.g. access was revoked)."""
    from . import analytics

    now = now or time.time()
    purged = 0
    for ch in store.list_channels(aid):
        data = analytics.read(aid, ch.id)
        if not data:
            continue
        last = _ts(data.get("updated_at"))
        if now - last < YT_DATA_DAYS * 86400:
            continue
        if data.get("channel") or data.get("history"):
            analytics.update(aid, ch.id, channel={}, history=[], purged_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
            purged += 1
        for f in (store.projects_root(aid) / store.safe(ch.id)).glob("*/publish.json"):
            for j in publish.list_jobs(f.parent):
                if j.get("stats") or j.get("history"):
                    publish.update_job(f.parent, j["id"], stats={}, history=[])
                    purged += 1
    if purged:
        log.info("Deleted YouTube statistics older than %s days for %s (%s items)", YT_DATA_DAYS, aid, purged)
    return purged


def run(force: bool = False, busy: tuple | None = None, now: float | None = None) -> dict:
    """One cleaning pass over every account. `busy` = (account, channel, project) being edited right now."""
    now = now or time.time()
    low = free_gb() < LOW_FREE_GB
    report = {"freed_mb": 0, "cleaned": [], "low_space": low}
    freed = 0
    for aid in list_accounts():
        try:
            purge_stale_youtube_data(aid, now)
        except Exception:  # noqa: BLE001
            log.exception("Purging old YouTube data failed for %s", aid)
        days = keep_days(aid)
        for p in store.list_projects(aid):
            if busy and busy == (aid, p.get("channel"), p.get("id")):
                continue
            d = store.projects_root(aid) / p["channel"] / p["id"]
            if p.get("status") in ("ready", "failed"):
                freed += tidy_work(d)
            if p.get("cleaned") or (days == 0 and not low):
                continue
            wait = 0 if low or force else days * 86400
            when = posted_at(d)
            if when is not None and now - when >= wait:
                freed += clean_project(d, "posted")
                report["cleaned"].append(f"{aid}/{p['channel']}/{p['id']}")
            elif p.get("review") == "rejected" and now - _ts(p.get("reviewed_at") or p.get("updated_at")) >= wait:
                if p.get("status") in ("ready", "failed"):
                    freed += clean_project(d, "rejected")
                    report["cleaned"].append(f"{aid}/{p['channel']}/{p['id']}")
            elif (p.get("autopilot") and p.get("status") in ("ready", "failed") and p.get("review") == "pending"
                  and when is None and not publish.list_jobs(d)
                  and now - _ts(p.get("updated_at")) >= (STALE_DAYS * 86400 if not low else 3 * 86400)):
                freed += clean_project(d, "never reviewed")
                report["cleaned"].append(f"{aid}/{p['channel']}/{p['id']}")
    freed += trim_stock(STOCK_CAP_GB / 2 if low else STOCK_CAP_GB)
    report["freed_mb"] = round(freed / 1e6)
    return report


def tick(busy: tuple | None = None):
    """Called by the background worker; does real work at most once an hour."""
    global _last_run
    if time.time() - _last_run < 3600:
        return
    _last_run = time.time()
    r = run(busy=busy)
    if r["freed_mb"]:
        log.info("Housekeeping freed %s MB", r["freed_mb"])


def estimate(aid: str) -> dict:
    """Roughly how much disk the account's channel plans keep at once: each video stays from the day it is
    made until KEEP_DAYS after it is posted (plus up to 3 days waiting in the posting plan)."""
    days = keep_days(aid) or 30
    held = days + 3 + 1
    per = []
    for ch in store.list_channels(aid):
        long_week = len(ch.auto_days) if ch.makes_long else 0
        shorts_week = ch.daily_shorts * 7
        look = ch.fixed_look() or ch.video_look
        gb = (long_week * VIDEO_MB.get(look, 550) + shorts_week * SHORT_MB) * held / 7 / 1000
        per.append({"channel": ch.name, "gb": round(gb, 1), "long_week": long_week, "shorts_week": shorts_week})
    videos = sum(c["gb"] for c in per)
    return {"channels": per, "videos_gb": round(videos, 1), "total_gb": round(videos + STOCK_CAP_GB + SYSTEM_GB, 1)}


def usage(aid: str) -> dict:
    du = shutil.disk_usage(data_root())
    mine = store.projects_root(aid)
    return {"free_gb": round(du.free / 1e9, 1), "total_gb": round(du.total / 1e9, 1), "plan": estimate(aid),
            "videos_gb": round(_size(mine) / 1e9, 2), "stock_gb": round(_size(data_root() / "stock") / 1e9, 2),
            "keep_days": keep_days(aid), "choices": list(KEEP_CHOICES), "low": du.free / 1e9 < LOW_FREE_GB,
            "stopped": du.free / 1e9 < STOP_FREE_GB}
