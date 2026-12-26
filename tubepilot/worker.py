"""Background worker.

- Renders queued projects one at a time, oldest first, across all accounts
  (video rendering uses every CPU core, so one at a time is fastest overall).
- Publishing: a second thread uploads due publish jobs (YouTube / Instagram) one at a time,
  so an upload never waits for a render and a render never waits for an upload.
- Autopilot: once a minute, checks every channel that has autopilot on and, on its days at its
  time, starts a video from the best unused idea (asking the AI for new ideas if none are left).
"""
from __future__ import annotations

import logging
import shutil
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import analytics, autopost, housekeeping, learn, publish, store, thumbtest
from .config import Settings, list_accounts
from .imagegen import UsedUp, Busy
from .pipeline import Project, new_project, run_project
from .tts import VoiceUnavailable

log = logging.getLogger(__name__)

BUSY = {"created", "writing", "voice", "footage", "editing", "thumbnail", "shorts"}
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class Worker:
    def __init__(self):
        self.current: tuple[str, str, str] | None = None  # (account, channel, project)
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._last_auto_check = 0.0
        self._pub_wake = threading.Event()
        self.publishing: tuple[str, str, str] | None = None  # (account, project, job)
        self.thread = threading.Thread(target=self._loop, name="tubepilot-worker", daemon=True)
        self.pub_thread = threading.Thread(target=self._publish_loop, name="tubepilot-publisher", daemon=True)

    def start(self):
        # Anything that was mid-render when the server stopped goes back in the queue.
        for aid in list_accounts():
            for p in store.list_projects(aid):
                if p.get("status") in BUSY:
                    Project(store.projects_root(aid) / p["channel"] / p["id"]).status("queued", "restarted after the server stopped")
        publish.requeue_running()
        self.thread.start()
        self.pub_thread.start()

    def stop(self):
        self._stop.set()
        self._wake.set()
        self._pub_wake.set()

    def poke_publisher(self):
        self._pub_wake.set()

    def _publish_loop(self):
        while not self._stop.is_set():
            try:
                due = publish.due_jobs()
            except Exception:  # noqa: BLE001
                log.exception("Could not read publish jobs")
                due = []
            if not due:
                self._pub_wake.wait(timeout=30)
                self._pub_wake.clear()
                continue
            aid, d, job = due[0]
            self.publishing = (aid, d.name, job["id"])
            try:
                publish.run_job(aid, d, job)
            finally:
                self.publishing = None

    def poke(self):
        self._wake.set()

    def is_current(self, aid: str, channel: str, pid: str) -> bool:
        return self.current == (aid, channel, pid)

    def queue(self, aid: str | None = None, due_only: bool = False) -> list[tuple[str, dict]]:
        now = time.time()
        q = [(a, p) for a in ([aid] if aid else list_accounts()) for p in store.list_projects(a)
             if p.get("status") == "queued" and (not due_only or p.get("not_before", 0) <= now)]
        return sorted(q, key=lambda x: x[1].get("queued_at", x[1].get("created_at", "")))

    def _loop(self):
        while not self._stop.is_set():
            if time.time() - self._last_auto_check >= 60:
                self._last_auto_check = time.time()
                try:
                    autopilot_tick()
                except Exception:  # noqa: BLE001
                    log.exception("Autopilot check failed")
                try:
                    housekeeping.tick(busy=self.current)
                except Exception:  # noqa: BLE001
                    log.exception("Housekeeping failed")
                for job in (analytics.refresh_all, learn.learn_all, thumbtest.tick):
                    try:
                        job()
                    except Exception:  # noqa: BLE001
                        log.exception("%s failed", job.__name__)
            q = self.queue(due_only=True)
            if not q:
                self._wake.wait(timeout=20)
                self._wake.clear()
                continue
            aid, p = q[0]
            d = store.projects_root(aid) / p["channel"] / p["id"]
            self.current = (aid, p["channel"], p["id"])
            try:
                ch = store.get_channel(aid, p["channel"])
                run_project(Project(d), Settings.load(aid), ch, make_shorts=p.get("make_shorts", True))
                pr = Project(d)
                pr.data.pop("voice_retries", None)
                for k in ("picture_waits", "pictures_painted", "pictures_since"):
                    pr.data.pop(k, None)
                pr.data.pop("not_before", None)
                pr.data.pop("cleaned", None)  # edited again: the files exist again
                pr.save()
                try:
                    housekeeping.tidy_work(d)  # the edit pieces are not needed any more
                except Exception:  # noqa: BLE001
                    log.exception("Tidying %s failed", d.name)
                try:
                    autopost.after_render(aid, d)
                    self._pub_wake.set()
                except Exception:  # noqa: BLE001
                    log.exception("Automatic posting failed for %s", self.current)
            except VoiceUnavailable as e:
                pr = Project(d)
                tries = pr.data.get("voice_retries", 0) + 1
                if tries > 6:
                    pr.status("failed", f"The AI voice service kept failing for hours. Press 'Try again' later. ({e})")
                else:
                    wait = 600 * tries  # 10, 20, 30... minutes
                    pr.data.update(voice_retries=tries, not_before=time.time() + wait)
                    pr.status("queued", f"The AI voice service is busy; trying again in about {wait // 60} minutes (try {tries}/6)")
                log.warning("Voice unavailable for %s: %s", self.current, e)
            except (UsedUp, Busy) as e:
                _wait_for_pictures(Project(d), e)
                log.warning("Waiting for pictures for %s: %s", self.current, e)
            except Exception as e:  # noqa: BLE001
                log.exception("Render failed for %s: %s", self.current, e)
                pr = Project(d)
                if pr.data.get("status") != "failed":
                    pr.status("failed", f"{type(e).__name__}: {e}")
            finally:
                self.current = None
            time.sleep(1)


PICTURE_GIVE_UP = 3 * 24 * 3600  # fail only after this long with not one new picture


def _wait_for_pictures(pr, e) -> None:
    """Put the video back in the queue and ask again soon (the pictures already made are kept)."""
    now = time.time()
    painted = len(list((pr.dir / "work").glob("pics*/*.jpg")))
    if painted != pr.data.get("pictures_painted") or not pr.data.get("pictures_since"):
        pr.data.update(pictures_painted=painted, pictures_since=now)
    if now - pr.data["pictures_since"] > PICTURE_GIVE_UP:
        pr.status("failed", f"No new AI picture for 3 days. Check the Cloudflare settings, then press 'Try again'. ({e})")
        return
    used_up = isinstance(e, UsedUp)
    wait = 3600 if used_up else 900
    pr.data["not_before"] = now + wait
    why = "Today's free AI pictures are used up" if used_up else "The picture service is busy"
    pr.status("queued", f"{why}. Trying again by itself in {wait // 60} minutes. ({e})")


def enqueue(d: Path, make_shorts: bool | None = None):
    pr = Project(d)
    if make_shorts is not None:
        pr.data["make_shorts"] = make_shorts
    pr.data["queued_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    pr.data.pop("voice_retries", None)
    for k in ("picture_waits", "pictures_painted", "pictures_since"):
        pr.data.pop(k, None)
    pr.data.pop("not_before", None)
    pr.status("queued", "waiting for its turn")


def reset_render(d: Path):
    """Throw away the edit (not the script, voice or footage) so it can be rendered again."""
    pr = Project(d)
    for f in [d / "video.mp4", d / "preview.mp4", d / "thumbnail.jpg", *d.glob("short_*.mp4")]:
        f.unlink(missing_ok=True)
    work = d / "work"
    for sub in [work / "long", *work.glob("short_*")]:
        shutil.rmtree(sub, ignore_errors=True)
    pr.data["outputs"] = {}
    pr.save()


def reset_all(d: Path):
    """Start from nothing: new script, voice and pictures. Your own voice recordings (and their script) are kept."""
    reset_render(d)
    keep_script = Project(d).data.get("voice_mode") == "human"
    for f in d.glob("work/*"):
        shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink(missing_ok=True)
    if not keep_script:
        pr = Project(d)
        pr.data.pop("research", None)
        pr.data.pop("checks", None)
        pr.save()
        for f in [d / "story.json", d / "script.json", d / "short_script.json", *d.glob("short_*_script.json")]:
            f.unlink(missing_ok=True)


# ------------------------------------------------------------------ autopilot
def _now_in(tz: str) -> datetime:
    try:
        return datetime.now(ZoneInfo(tz))
    except (ZoneInfoNotFoundError, ValueError):
        return datetime.now(timezone.utc)


def autopilot_tick(now: datetime | None = None) -> list[str]:
    """Start any autopilot videos that are due. Returns the projects started (for tests/logs)."""
    started = []
    for aid in list_accounts():
        settings = Settings.load(aid)
        local = now or _now_in(settings.timezone)
        today, day = local.strftime("%Y-%m-%d"), DAYS[local.weekday()]
        state = store.read_autopilot(aid)
        for ch in store.list_channels(aid):
            if not ch.autopilot or local.strftime("%H:%M") < ch.auto_time:
                continue
            # the long video first (its Shorts follow it), then the Shorts made on their own
            if ch.makes_long and day in ch.auto_days and state.get(ch.id, {}).get("last_date") != today:
                started += _long_video(aid, ch, settings, state, today, local)
            if ch.daily_shorts and state.get(ch.id, {}).get("shorts_date") != today:
                started += _daily_shorts(aid, ch, settings, state, today, local)
    return started


def _long_video(aid: str, ch, settings: Settings, state: dict, today: str, local) -> list[str]:
    entry = {**state.get(ch.id, {}), "last_date": today, "at": local.isoformat(timespec="minutes")}
    entry.pop("note", None)
    entry.pop("project", None)
    started = []
    if housekeeping.free_gb() < housekeeping.STOP_FREE_GB:
        housekeeping.run()  # free what can be freed first
        if housekeeping.free_gb() < housekeeping.STOP_FREE_GB:
            entry["note"] = (f"Skipped: the server has less than {housekeeping.STOP_FREE_GB} GB free. "
                             "Delete old videos or shorten Settings -> Storage.")
            state[ch.id] = entry
            store.write_autopilot(aid, state)
            return started
    if ch.auto_publish and autopost.backlog_days(aid, ch, settings) >= autopost.BACKLOG_DAYS:
        entry["note"] = f"Skipped: {autopost.BACKLOG_DAYS} days of videos are already waiting to be posted."
        state[ch.id] = entry
        store.write_autopilot(aid, state)
        return started
    try:
        p = _new_auto_project(aid, ch, settings, "long")
        if not p:
            entry["note"] = "No ideas available (add a Gemini key or some ideas)."
        else:
            enqueue(p.dir)
            entry["project"] = p.data["id"]
            started.append(f"{aid}/{ch.id}/{p.data['id']}")
            log.info("Autopilot started %s for %s/%s", p.data["id"], aid, ch.id)
    except Exception as e:  # noqa: BLE001
        entry["note"] = f"Failed: {e}"[:300]
        log.exception("Autopilot failed for %s/%s", aid, ch.id)
    state[ch.id] = entry
    store.write_autopilot(aid, state)
    return started


def _new_auto_project(aid: str, ch, settings: Settings, fmt: str):
    """A new autopilot project for the channel (None when there is nothing to make it about)."""
    if ch.kind == "quiz":
        import random

        from . import quiz

        recent = quiz.recent_quizzes(store.list_projects(aid, ch.id))
        topic, theme = quiz.next_theme(ch.quiz_topics, recent, random.Random())
        p = new_project(settings, ch, dict(quiz.THEMES[topic])[theme], fmt=fmt)
        p.data.update(quiz_topic=topic, quiz_theme=theme, autopilot=True)
        p.save()
        return p
    if ch.kind == "stories":
        from . import stories

        topic = stories.next_topic(aid, ch, settings, short=fmt == "short")
        if not topic:
            return None
        p = new_project(settings, ch, topic, fmt=fmt)
        p.data["autopilot"] = True
        p.save()
        return p
    idea = _best_idea(aid, ch, settings)
    if not idea:
        return None
    p = new_project(settings, ch, idea["topic"] + (f". Angle: {idea['angle']}" if idea.get("angle") else ""), fmt=fmt)
    p.data["autopilot"] = True
    if idea.get("news_date"):
        p.data["news_date"] = idea["news_date"]
    p.data["editorial_test"] = idea.get("test", "")
    p.save()
    store.update_idea(aid, ch.id, idea["id"], status="used", project=p.data["id"])
    return p


def _daily_shorts(aid: str, ch, settings: Settings, state: dict, today: str, local) -> list[str]:
    """The channel's Shorts made on their own today (each about something new), unless enough are waiting."""
    entry = state.setdefault(ch.id, {})
    entry["shorts_date"] = today
    started = []
    if housekeeping.free_gb() < housekeeping.STOP_FREE_GB:
        entry["shorts_note"] = f"Skipped: the server has less than {housekeeping.STOP_FREE_GB} GB free."
        store.write_autopilot(aid, state)
        return started
    if ch.auto_publish and autopost.short_backlog(aid, ch) >= autopost.BACKLOG_DAYS:
        entry["shorts_note"] = f"Skipped: {autopost.BACKLOG_DAYS} days of Shorts are already waiting to be posted."
        store.write_autopilot(aid, state)
        return started
    entry.pop("shorts_note", None)
    for _ in range(ch.daily_shorts):
        try:
            p = _new_auto_project(aid, ch, settings, "short")
        except Exception as e:  # noqa: BLE001
            entry["shorts_note"] = f"Failed: {e}"[:300]
            log.exception("Daily Short failed for %s/%s", aid, ch.id)
            break
        if not p:
            entry["shorts_note"] = "No ideas available for the Shorts (add a Gemini key or some ideas)."
            break
        p.data["make_shorts"] = False
        p.save()
        enqueue(p.dir, False)
        started.append(f"{aid}/{ch.id}/{p.data['id']}")
    entry["shorts"] = len(started)
    store.write_autopilot(aid, state)
    log.info("Autopilot started %d daily Shorts for %s/%s", len(started), aid, ch.id)
    return started


IDEA_POOL = 3  # keep at least this many fresh ideas, so new ones keep using the latest data and lessons


def _best_idea(aid: str, ch, settings: Settings) -> dict | None:
    from .ideas import generate_ideas, idea_context, priority

    today = datetime.now(timezone.utc).date()
    cutoff = (today - timedelta(days=7)).isoformat()

    def candidates():
        return [i for i in store.list_ideas(aid, ch.id) if i.get("status") == "new"
                and (not i.get("news_date") or i["news_date"] >= cutoff)]

    fresh = candidates()
    manual = [i for i in fresh if i.get("source") == "manual"]
    if manual:
        return max(manual, key=lambda i: i.get("created_at", ""))
    updated = any(i.get("source") == "ai" and i.get("created_at", "")[:10] == today.isoformat()
                  for i in store.list_ideas(aid, ch.id))
    if len(fresh) < IDEA_POOL or not updated:
        from .llm import Offline, get_llm

        llm = get_llm(settings)
        if not isinstance(llm, Offline):
            existing = [i["topic"] for i in store.list_ideas(aid, ch.id)] + [p.get("topic", "") for p in store.list_projects(aid, ch.id)]
            try:
                suggestions = generate_ideas(ch, llm, existing, n=IDEA_POOL, context=idea_context(aid, ch, settings, llm=llm))
                store.add_ideas(aid, ch.id, suggestions[:IDEA_POOL])
            except Exception as e:  # noqa: BLE001 - fall back to the ideas we have
                log.warning("Could not make new ideas: %s", e)
            fresh = candidates()
    return max(fresh, key=lambda i: priority(i, today)) if fresh else None
