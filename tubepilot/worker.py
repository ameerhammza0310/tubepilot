"""Background worker: renders queued projects one at a time (video rendering uses all CPU cores)."""
from __future__ import annotations

import logging
import shutil
import threading
import time
from pathlib import Path

from . import store
from .config import Settings
from .pipeline import Project, run_project

log = logging.getLogger(__name__)

BUSY = {"created", "writing", "voice", "footage", "editing", "thumbnail", "shorts"}


class Worker:
    def __init__(self):
        self.current: str | None = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self.thread = threading.Thread(target=self._loop, name="tubepilot-worker", daemon=True)

    def start(self):
        # Anything that was mid-render when the server stopped goes back in the queue.
        for p in store.list_projects():
            if p.get("status") in BUSY:
                d = store.projects_root() / p["channel"] / p["id"]
                pr = Project(d)
                pr.status("queued", "restarted after the server stopped")
        self.thread.start()

    def stop(self):
        self._stop.set()
        self._wake.set()

    def poke(self):
        self._wake.set()

    def queue(self) -> list[dict]:
        q = [p for p in store.list_projects() if p.get("status") == "queued"]
        return sorted(q, key=lambda p: p.get("queued_at", p.get("created_at", "")))

    def _loop(self):
        while not self._stop.is_set():
            q = self.queue()
            if not q:
                self._wake.wait(timeout=10)
                self._wake.clear()
                continue
            p = q[0]
            d = store.projects_root() / p["channel"] / p["id"]
            self.current = f"{p['channel']}/{p['id']}"
            try:
                ch = store.get_channel(p["channel"])
                run_project(Project(d), Settings.load(), ch, make_shorts=p.get("make_shorts", True))
            except Exception as e:  # noqa: BLE001 - run_project already marked it failed
                log.exception("Render failed for %s: %s", self.current, e)
                pr = Project(d)
                if pr.data.get("status") not in ("failed",):
                    pr.status("failed", f"{type(e).__name__}: {e}")
            finally:
                self.current = None
            time.sleep(1)


def enqueue(d: Path, make_shorts: bool | None = None):
    from datetime import datetime, timezone

    pr = Project(d)
    if make_shorts is not None:
        pr.data["make_shorts"] = make_shorts
    pr.data["queued_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    pr.status("queued", "waiting for its turn")


def reset_render(d: Path):
    """Throw away the edit (not the script, voice or footage) so it can be rendered again."""
    pr = Project(d)
    for f in [d / "video.mp4", d / "thumbnail.jpg", *d.glob("short_*.mp4")]:
        f.unlink(missing_ok=True)
    work = d / "work"
    for sub in [work / "long", *work.glob("short_*")]:
        shutil.rmtree(sub, ignore_errors=True)
    pr.data["outputs"] = {}
    pr.save()
