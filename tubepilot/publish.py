"""Publishing: connected accounts per channel, and the publish queue per video.

accounts/<account>/connections/<channel>.json   YouTube + Instagram access (private file)
accounts/<account>/projects/<channel>/<project>/publish.json   publish jobs for that video

A job publishes one file (the long video or one Short) to one place (YouTube or Instagram)
at a time you choose. The worker runs jobs when they are due, one at a time.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlparse

import requests

from . import instagram, store, youtube
from .config import Settings, _read_json, _write_private_json, account_dir, list_accounts, read_account, read_system

log = logging.getLogger(__name__)
_lock = threading.RLock()
TARGETS = ("youtube", "instagram")
PUBLIC_LINK_HOURS = 6


# ------------------------------------------------------------------ connections
def _conn_file(aid: str, channel: str) -> Path:
    return account_dir(aid) / "connections" / f"{store.safe(channel)}.json"


def connections(aid: str, channel: str) -> dict:
    return _read_json(_conn_file(aid, channel))


def save_connection(aid: str, channel: str, provider: str, data: dict | None):
    with _lock:
        c = connections(aid, channel)
        if data is None:
            c.pop(provider, None)
        else:
            c[provider] = data
        _write_private_json(_conn_file(aid, channel), c)


def connection_summary(aid: str, channel: str) -> dict:
    c = connections(aid, channel)
    yt, ig = c.get("youtube"), c.get("instagram")
    return {
        "youtube": {"connected": bool(yt), "name": (yt or {}).get("channel_title", ""), "id": (yt or {}).get("channel_id", "")},
        "instagram": {"connected": bool(ig), "name": (ig or {}).get("username", ""),
                      "expires": int((ig or {}).get("expires_at", 0))},
    }


def youtube_audited(aid: str) -> bool:
    return bool(read_account(aid).get("youtube_audited"))


# ------------------------------------------------------------------ temporary public links (for Instagram)
def _key() -> bytes:
    return hashlib.sha256(b"public-media|" + bytes.fromhex(read_system()["secret"])).digest()


def public_token(aid: str, channel: str, pid: str, file: str, hours: float = PUBLIC_LINK_HOURS) -> str:
    payload = json.dumps([aid, channel, pid, file, int(time.time() + hours * 3600)], separators=(",", ":")).encode()
    mac = hmac.new(_key(), payload, hashlib.sha256).digest()[:20]
    return base64.urlsafe_b64encode(payload).decode().rstrip("=") + "." + base64.urlsafe_b64encode(mac).decode().rstrip("=")


def read_public_token(token: str) -> tuple[str, str, str, str] | None:
    try:
        p64, m64 = token.split(".")
        payload = base64.urlsafe_b64decode(p64 + "=" * (-len(p64) % 4))
        mac = base64.urlsafe_b64decode(m64 + "=" * (-len(m64) % 4))
        if not hmac.compare_digest(hmac.new(_key(), payload, hashlib.sha256).digest()[:20], mac):
            return None
        aid, channel, pid, file, exp = json.loads(payload)
        return (aid, channel, pid, file) if exp > time.time() else None
    except (ValueError, TypeError, KeyError):
        return None


def public_base_problem(base_url: str) -> str | None:
    """Instagram must be able to download from this server: needs a public https address."""
    u = urlparse(base_url)
    host = u.hostname or ""
    if u.scheme != "https":
        return "Instagram needs your https:// address. Open the dashboard through your DuckDNS address, not the IP."
    try:
        if not ip_address(host).is_global:
            return "Instagram cannot reach a private address."
    except ValueError:
        if host in ("localhost",) or host.endswith(".local"):
            return "Instagram cannot reach a private address."
    return None


# ------------------------------------------------------------------ jobs
def _jobs_file(d: Path) -> Path:
    return d / "publish.json"


def list_jobs(d: Path) -> list[dict]:
    return _read_json(_jobs_file(d)).get("jobs", [])


def _save_jobs(d: Path, jobs: list[dict]):
    _write_private_json(_jobs_file(d), {"jobs": jobs})


def update_job(d: Path, jid: str, **changes) -> dict | None:
    with _lock:
        jobs = list_jobs(d)
        for j in jobs:
            if j["id"] == jid:
                j.update(changes)
                _save_jobs(d, jobs)
                return j
    return None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def items(project: dict) -> dict[str, dict]:
    """What can be published from a project: 'video' and each Short file."""
    out = project.get("outputs", {})
    found = {}
    if out.get("video"):
        found["video"] = {"file": out["video"], "title": project.get("title") or project.get("topic", ""), "short": False}
    for s in out.get("shorts", []):
        found[s["file"]] = {"file": s["file"], "title": s.get("title") or project.get("title", ""), "short": True}
    return found


def add_jobs(d: Path, requests_: list[dict], base_url: str) -> list[dict]:
    """requests_: [{target, item, at (UTC iso or None), privacy}]. Validated here."""
    project = store.read_project(d)
    available = items(project)
    new = []
    for r in requests_:
        target, item = r.get("target"), r.get("item")
        if target not in TARGETS:
            raise ValueError(f"Unknown target: {target}")
        if item not in available:
            raise ValueError(f"Nothing to publish called {item}")
        if target == "instagram" and not available[item]["short"]:
            raise ValueError("Only Shorts go to Instagram (as Reels)")
        privacy = r.get("privacy") or "public"
        if privacy not in ("private", "unlisted", "public"):
            raise ValueError("privacy must be private, unlisted or public")
        at = r.get("at") or _now()
        datetime.fromisoformat(at)  # raises ValueError if malformed
        new.append({"id": uuid.uuid4().hex[:10], "target": target, "item": item, "at": at, "privacy": privacy,
                    "status": "scheduled", "progress": 0, "attempts": 0, "created_at": _now(), "base_url": base_url.rstrip("/")})
    with _lock:
        jobs = list_jobs(d)
        busy = {(j["target"], j["item"]) for j in jobs if j["status"] in ("scheduled", "running", "done")}
        for j in new:
            if (j["target"], j["item"]) in busy:
                raise ValueError(f"{j['item']} is already published or scheduled on {j['target']}")
        _save_jobs(d, jobs + new)
    return new


def cancel_job(d: Path, jid: str) -> bool:
    with _lock:
        j = next((x for x in list_jobs(d) if x["id"] == jid), None)
        if not j or j["status"] not in ("scheduled", "failed"):
            return False
        update_job(d, jid, status="cancelled")
        return True


def retry_job(d: Path, jid: str) -> bool:
    with _lock:
        j = next((x for x in list_jobs(d) if x["id"] == jid), None)
        if not j or j["status"] not in ("failed", "cancelled"):
            return False
        update_job(d, jid, status="scheduled", at=_now(), error="", attempts=0, progress=0)
        return True


def due_jobs(now: datetime | None = None) -> list[tuple[str, Path, dict]]:
    now_s = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    due = []
    for aid in list_accounts():
        root = store.projects_root(aid)
        for f in root.glob("*/*/publish.json"):
            for j in list_jobs(f.parent):
                if j["status"] == "scheduled" and _utc(j["at"]) <= now_s:
                    due.append((aid, f.parent, j))
    return sorted(due, key=lambda x: x[2]["at"])


def _utc(s: str) -> str:
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def requeue_running():
    """After a restart, jobs that were mid-upload start again."""
    for aid in list_accounts():
        for f in store.projects_root(aid).glob("*/*/publish.json"):
            for j in list_jobs(f.parent):
                if j["status"] == "running":
                    update_job(f.parent, j["id"], status="scheduled", progress=0)


# ------------------------------------------------------------------ run one job
def _description_for(project: dict, item: dict, links: dict) -> str:
    desc = project.get("description", "")
    if not item["short"]:
        return desc
    first = desc.strip().split("\n\n")[0]
    full = links.get("youtube:video")
    parts = [first] + ([f"Full video: {full}"] if full else []) + ["#Shorts"]
    return "\n\n".join(p for p in parts if p)


def run_job(aid: str, d: Path, job: dict):
    jid = job["id"]
    update_job(d, jid, status="running", started_at=_now(), attempts=job.get("attempts", 0) + 1, error="")
    try:
        result = _run(aid, d, job, lambda p: update_job(d, jid, progress=round(p, 2)))
        update_job(d, jid, status="done", progress=1, done_at=_now(), **result)
        log.info("Published %s %s to %s", d.name, job["item"], job["target"])
    except requests.RequestException as e:
        attempts = job.get("attempts", 0) + 1
        if attempts < 4:
            retry_at = datetime.fromtimestamp(time.time() + 600 * attempts, timezone.utc).isoformat(timespec="seconds")
            update_job(d, jid, status="scheduled", at=retry_at, error=f"Network problem, retrying: {e}"[:300])
        else:
            update_job(d, jid, status="failed", error=f"Network problem: {e}"[:300])
    except Exception as e:  # noqa: BLE001
        log.exception("Publish failed")
        update_job(d, jid, status="failed", error=str(e)[:400])


def _run(aid: str, d: Path, job: dict, progress) -> dict:
    project = store.read_project(d)
    if project.get("review") != "approved":
        raise ValueError("Approve the video in Review before publishing")
    item = items(project).get(job["item"])
    if not item:
        raise ValueError("The file is gone (was the video re-rendered?)")
    channel = project["channel"]
    settings = Settings.load(aid)
    conns = connections(aid, channel)
    links = {f"{j['target']}:{j['item']}": j.get("url") for j in list_jobs(d) if j["status"] == "done"}
    video = d / item["file"]

    if job["target"] == "youtube":
        conn = conns.get("youtube")
        if not conn:
            raise ValueError("Connect YouTube on the channel page first")
        if not (settings.google_client_id and settings.google_client_secret):
            raise ValueError("Add the Google client ID and secret in Settings")
        token = youtube.access_token(conn, settings.google_client_id, settings.google_client_secret)
        save_connection(aid, channel, "youtube", conn)
        ch = store.get_channel(aid, channel)
        # Google no longer needs an audit for public uploads, so upload as asked and then check what YouTube did
        privacy = job.get("privacy", "public")
        vid = youtube.upload(token, video, item["title"] + (" #Shorts" if item["short"] and "#shorts" not in item["title"].lower() else ""),
                             _description_for(project, item, links), project.get("tags", []), privacy=privacy,
                             language=ch.language or "en", progress=progress, for_kids=ch.for_kids)
        out = {"remote_id": vid, "url": youtube.watch_url(vid, item["short"]), "privacy_used": privacy}
        if privacy != "private" and youtube.privacy_of(token, vid) == "private":
            out["privacy_used"] = "private"
            out["warning"] = ("YouTube kept this video private (YouTube Studio may say \"Locked as private\": a channel "
                              "restriction, or the Google project still needs YouTube's API audit). Make it public in YouTube Studio.")
        thumb = project.get("outputs", {}).get("thumbnail")
        if not item["short"] and thumb and (d / thumb).exists():
            problem = youtube.set_thumbnail(token, vid, d / thumb)
            if problem:
                out["warning"] = (out.get("warning", "") + f" Thumbnail not set: {problem}").strip()
        return out

    conn = conns.get("instagram")
    if not conn:
        raise ValueError("Connect Instagram on the channel page first")
    problem = public_base_problem(job.get("base_url", ""))
    if problem:
        raise ValueError(problem)
    if instagram.ensure_fresh(conn):
        save_connection(aid, channel, "instagram", conn)
    url = f"{job['base_url']}/pub/{public_token(aid, channel, d.name, item['file'])}/{item['file']}"
    ch = store.get_channel(aid, channel)
    text = instagram.caption(item["title"], project.get("description", ""), ch.hashtags or project.get("tags", [])[:5])
    res = instagram.publish_reel(conn, url, text, progress=progress)
    return {"remote_id": res["id"], "url": res["url"]}


# ------------------------------------------------------------------ stats
def refresh_stats(aid: str, d: Path) -> list[dict]:
    project = store.read_project(d)
    channel = project["channel"]
    conns = connections(aid, channel)
    settings = Settings.load(aid)
    done = [j for j in list_jobs(d) if j["status"] == "done" and j.get("remote_id")]
    yt_ids = [j["remote_id"] for j in done if j["target"] == "youtube"]
    ig_ids = [j["remote_id"] for j in done if j["target"] == "instagram"]
    got: dict[str, dict] = {}
    if yt_ids and conns.get("youtube"):
        token = youtube.access_token(conns["youtube"], settings.google_client_id, settings.google_client_secret)
        save_connection(aid, channel, "youtube", conns["youtube"])
        got.update(youtube.stats(token, yt_ids))
    if ig_ids and conns.get("instagram"):
        got.update(instagram.stats(conns["instagram"], ig_ids))
    for j in done:
        if j["remote_id"] in got:
            update_job(d, j["id"], stats={**got[j["remote_id"]], "at": _now()})
    return list_jobs(d)
