"""Thumbnail testing: every long video gets a few clearly different thumbnails (another picture, the words in
another place, another colour). After it is posted, TubePilot shows each one on YouTube in turn, one day at a
time (A B C, then C B A so no version gets only the fresh first days), reads how often people clicked when they
saw it (YouTube Analytics: impressions and click-through rate; views per day when those are not available),
then keeps the winner. What wins is remembered per channel, so later videos start from the designs this
channel's audience clicks, while still trying something new each time.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

from . import publish, store, youtube
from .config import Settings, account_dir

log = logging.getLogger(__name__)
SETTLE_DAYS = 3  # YouTube's daily numbers are complete a few days later
CHECK_EVERY = 3600  # seconds between checks
_last = 0.0


def _order(n: int) -> list[int]:
    """Which version is on show each day: A B C C B A (each twice, fresh and old days balanced)."""
    first = list(range(n))
    return first + first[::-1]


def _learn_file(aid: str, channel: str) -> Path:
    d = account_dir(aid) / "thumb_tests"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{store.safe(channel)}.json"


def learned(aid: str, channel: str) -> dict:
    f = _learn_file(aid, channel)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"traits": {}, "tests": []}


def traits(rec: dict) -> list[str]:
    """What a thumbnail version is like, in words that can be compared across videos."""
    out = []
    v = rec.get("variant") or {}
    for k in ("band", "tone"):
        if v.get(k):
            out.append(f"{k}:{v[k]}")
    look = rec.get("look") or {}
    if rec.get("layout") and not v:
        out.append(f"position:{rec['layout']}")
    if look.get("effect"):
        out.append(f"effect:{look['effect']}")
    if rec.get("source"):
        out.append(f"picture:{'ai' if rec['source'] == 'ai' else rec['source']}")
    if rec.get("words_in_picture"):
        out.append("words:drawn")
    return out


def rank(aid: str, channel: str, options: list[dict]) -> list[dict]:
    """Options (each with traits) best first by this channel's past tests; untested traits get a fair chance."""
    t = learned(aid, channel)["traits"]

    def score(o):
        vals = []
        for tr in o.get("traits", []):
            won, tried = t.get(tr, [0, 0])
            vals.append((won + 1) / (tried + 2))  # never 0 or 1 from a single test
        return sum(vals) / len(vals) if vals else 0.5

    return sorted(options, key=score, reverse=True)


def _video_job(d: Path) -> dict | None:
    for j in publish.list_jobs(d):
        if j.get("target") == "youtube" and j.get("item") == "video" and j.get("status") == "done" and j.get("remote_id"):
            return j
    return None


def _daily(token: str, vid: str, start: str, end: str) -> tuple[dict[str, dict], str]:
    """Per-day numbers for one video: impressions and click rate when YouTube gives them, else views."""
    for metrics, kind in (("videoThumbnailImpressions,videoThumbnailImpressionsClickRate,views", "ctr"), ("views", "views")):
        r = requests.get("https://youtubeanalytics.googleapis.com/v2/reports", params={
            "ids": "channel==MINE", "startDate": start, "endDate": end, "metrics": metrics,
            "dimensions": "day", "filters": f"video=={vid}"}, headers={"Authorization": f"Bearer {token}"}, timeout=30)
        if r.status_code != 200:
            log.info("Thumbnail test: %s not available (%s)", metrics, youtube._err(r))
            continue
        body = r.json()
        cols = [c["name"] for c in body.get("columnHeaders", [])]
        out = {}
        for row in body.get("rows") or []:
            rec = dict(zip(cols, row))
            out[str(rec["day"])] = rec
        return out, kind
    return {}, ""


def _finish(aid: str, d: Path, proj: dict, test: dict, token: str, vid: str) -> dict:
    start = test["log"][0]["date"]
    end = test["log"][-1]["date"]
    days, kind = _daily(token, vid, start, end)
    if not days:
        test["state"] = "done"
        test["note"] = "YouTube gave no numbers for this video, so the first thumbnail stays."
        return test
    per: dict[int, dict] = {}
    for entry in test["log"]:
        row = days.get(entry["date"])
        if not row:
            continue
        p = per.setdefault(entry["n"], {"days": 0, "impressions": 0.0, "clicks": 0.0, "views": 0.0})
        p["days"] += 1
        p["views"] += float(row.get("views", 0))
        if kind == "ctr":
            imp = float(row.get("videoThumbnailImpressions", 0))
            p["impressions"] += imp
            p["clicks"] += imp * float(row.get("videoThumbnailImpressionsClickRate", 0)) / 100
    if not per:
        test["state"] = "done"
        test["note"] = "No days could be measured, so the first thumbnail stays."
        return test
    use_ctr = kind == "ctr" and all(p["impressions"] >= 50 for p in per.values())
    for n, p in per.items():
        p["ctr"] = round(100 * p["clicks"] / p["impressions"], 2) if p["impressions"] else None
        p["score"] = p["ctr"] if use_ctr else round(p["views"] / max(1, p["days"]), 1)
    winner = max(per, key=lambda n: per[n]["score"])
    test.update(state="done", results={str(k): v for k, v in per.items()}, winner=winner,
                measure="click-through rate" if use_ctr else "views per day")
    rec = next((v for v in proj.get("thumbs", []) if v["n"] == winner), None)
    if rec and (d / rec["file"]).exists():
        problem = youtube.set_thumbnail(token, vid, d / rec["file"])
        if problem:
            test["note"] = f"The winner could not be set: {problem}"
        else:
            from . import thumbnail

            thumbnail.use_version(d, winner)
    # remember what won (and what lost) for this channel's next thumbnails
    lf = learned(aid, proj["channel"])
    by_n = {v["n"]: v for v in proj.get("thumbs", [])}
    for n in per:
        for tr in traits(by_n.get(n, {})):
            won, tried = lf["traits"].get(tr, [0, 0])
            lf["traits"][tr] = [won + (1 if n == winner else 0), tried + 1]
    lf["tests"] = (lf.get("tests", []) + [{"project": d.name, "winner": winner, "measure": test["measure"],
                                           "at": date.today().isoformat()}])[-50:]
    _learn_file(aid, proj["channel"]).write_text(json.dumps(lf, indent=1), encoding="utf-8")
    return test


def check_project(aid: str, d: Path, today: date, token_of) -> str | None:
    proj = store.read_project(d)
    test = proj.get("thumb_test") or {}
    variants = [n for n in test.get("variants", []) if any(v["n"] == n for v in proj.get("thumbs", []))]
    if len(variants) < 2 or test.get("state") == "done":
        return None
    job = _video_job(d)
    if not job:
        return None
    token = token_of(proj["channel"])
    if not token:
        return None
    from .pipeline import Project

    pr = Project(d)
    test = pr.data.setdefault("thumb_test", test)
    test.setdefault("log", [])
    test["variants"] = variants
    if not test.get("started"):
        test["started"] = (job.get("done_at") or datetime.now(timezone.utc).isoformat())[:10]
    order = _order(len(variants))
    day = (today - date.fromisoformat(test["started"])).days
    if day >= len(order):  # every version has had its days: wait for the numbers, then pick the winner
        if day >= len(order) + SETTLE_DAYS:
            result = _finish(aid, d, pr.data, test, token, job["remote_id"])
            pr = Project(d)  # the winner was made the current thumbnail on disk: keep that
            pr.data["thumb_test"] = result
            pr.save()
            return f"finished: version {pr.data['thumb_test'].get('winner')}"
        return None
    want = variants[order[day]]
    if test.get("live") == want and test["log"] and test["log"][-1]["date"] == today.isoformat():
        return None
    rec = next(v for v in pr.data["thumbs"] if v["n"] == want)
    problem = youtube.set_thumbnail(token, job["remote_id"], d / rec["file"])
    if problem:
        test["note"] = f"Could not switch the thumbnail: {problem}"
        pr.save()
        return problem
    test["live"] = want
    test["state"] = "running"
    if not test["log"] or test["log"][-1]["date"] != today.isoformat():
        test["log"].append({"date": today.isoformat(), "n": want})
    else:
        test["log"][-1]["n"] = want
    pr.save()
    return f"showing version {want}"


def tick(force: bool = False):
    """Worker hook (about once an hour): switch thumbnails on running tests and finish the ones that are done."""
    global _last
    if not force and time.time() - _last < CHECK_EVERY:
        return
    _last = time.time()
    from . import analytics
    from .config import list_accounts

    for aid in list_accounts():
        settings = Settings.load(aid)
        try:
            from zoneinfo import ZoneInfo

            today = datetime.now(ZoneInfo(settings.timezone)).date()
        except Exception:  # noqa: BLE001
            today = datetime.now(timezone.utc).date()
        tokens: dict[str, str | None] = {}

        def token_of(channel: str) -> str | None:
            if channel not in tokens:
                try:
                    tokens[channel] = analytics.token_for(aid, channel)
                except Exception as e:  # noqa: BLE001
                    log.warning("Thumbnail test: no YouTube token for %s: %s", channel, e)
                    tokens[channel] = None
            return tokens[channel]

        root = store.projects_root(aid)
        cutoff = today - timedelta(days=40)
        for f in root.glob("*/*/publish.json"):
            d = f.parent
            try:
                if datetime.fromtimestamp(f.stat().st_mtime).date() < cutoff and not (store.read_project(d).get("thumb_test") or {}).get("state") == "running":
                    continue
                note = check_project(aid, d, today, token_of)
                if note:
                    log.info("Thumbnail test %s: %s", d.name, note)
            except Exception as e:  # noqa: BLE001
                log.warning("Thumbnail test failed for %s: %s", d.name, e)
