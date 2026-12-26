"""Where things live on disk. Every function takes the account id first, so one account can
never read another account's channels, projects or ideas.

data/
  system.json                    server-wide secret for login sessions
  stock/                         shared cache of free stock footage
  accounts/<account>/
    account.json                 name, password hash, API keys, timezone
    channels/<channel>.yaml
    projects/<channel>/<project>/
    ideas/<channel>.json
    autopilot.json               when autopilot last made a video per channel
"""
from __future__ import annotations

import json
import re
import shutil
import uuid
from dataclasses import fields
from datetime import datetime, timezone
from pathlib import Path

from .config import ROOT, Channel, account_dir, slugify

SAFE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,120}$")


def safe(name: str) -> str:
    if not SAFE.match(name or "") or ".." in name:
        raise ValueError(f"invalid name: {name!r}")
    return name


def _write_json(f: Path, data):
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


# ------------------------------------------------------------------ channels
def channels_dir(aid: str) -> Path:
    d = account_dir(aid) / "channels"
    if not d.exists():
        d.mkdir(parents=True)
        for f in sorted((ROOT / "channels").glob("*.yaml")):  # new account: start with the examples
            ch = Channel.load(f)
            ch.save(d / f"{ch.id}.yaml")
    return d


def list_channels(aid: str) -> list[Channel]:
    return [Channel.load(f) for f in sorted(channels_dir(aid).glob("*.yaml"))]


def get_channel(aid: str, channel_id: str) -> Channel:
    f = channels_dir(aid) / f"{safe(channel_id)}.yaml"
    if not f.exists():
        raise KeyError(channel_id)
    return Channel.load(f)


def save_channel(aid: str, data: dict, channel_id: str | None = None) -> Channel:
    known = {f.name for f in fields(Channel)}
    clean = {k: v for k, v in data.items() if k in known}
    d = channels_dir(aid)
    if channel_id:
        clean["id"] = channel_id
    else:
        base = slugify(clean.get("name", "channel"))
        cid, n = base, 2
        while (d / f"{cid}.yaml").exists():
            cid, n = f"{base}-{n}", n + 1
        clean["id"] = cid
    ch = Channel(**{**Channel().to_dict(), **clean})
    from .styles import get_style

    get_style(ch.style)  # validates
    ch.validate()
    ch.save(d / f"{safe(ch.id)}.yaml")
    return ch


def delete_channel(aid: str, channel_id: str):
    """Remove a channel and everything stored for it on this server (nothing on YouTube is touched)."""
    get_channel(aid, channel_id)
    cid = safe(channel_id)
    shutil.rmtree(projects_root(aid) / cid, ignore_errors=True)
    for sub in ("ideas", "analytics", "connections"):
        (account_dir(aid) / sub / f"{cid}.json").unlink(missing_ok=True)
    state = read_autopilot(aid)
    if state.pop(cid, None) is not None:
        write_autopilot(aid, state)
    (channels_dir(aid) / f"{cid}.yaml").unlink()


# ------------------------------------------------------------------ projects
def projects_root(aid: str) -> Path:
    return account_dir(aid) / "projects"


def project_dir(aid: str, channel_id: str, project_id: str) -> Path:
    d = projects_root(aid) / safe(channel_id) / safe(project_id)
    if not (d / "project.json").exists():
        raise KeyError(project_id)
    return d


def read_project(d: Path) -> dict:
    try:
        return json.loads((d / "project.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def list_projects(aid: str, channel_id: str | None = None) -> list[dict]:
    root = projects_root(aid)
    if not root.exists():
        return []
    files = root.glob(f"{safe(channel_id)}/*/project.json" if channel_id else "*/*/project.json")
    out = [p for p in (read_project(f.parent) for f in files) if p]
    out.sort(key=lambda p: p.get("created_at", ""), reverse=True)
    return out


def delete_project(aid: str, channel_id: str, project_id: str):
    shutil.rmtree(project_dir(aid, channel_id, project_id))


# ------------------------------------------------------------------ ideas
def _ideas_file(aid: str, channel_id: str) -> Path:
    return account_dir(aid) / "ideas" / f"{safe(channel_id)}.json"


def list_ideas(aid: str, channel_id: str) -> list[dict]:
    f = _ideas_file(aid, channel_id)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


def add_ideas(aid: str, channel_id: str, items: list[dict]) -> list[dict]:
    ideas = list_ideas(aid, channel_id)
    have = {i["topic"].strip().lower() for i in ideas}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for it in items:
        topic = str(it.get("topic", "")).strip()
        if topic and topic.lower() not in have:
            ideas.insert(0, {"id": uuid.uuid4().hex[:10], "topic": topic, "angle": str(it.get("angle", "")),
                             "score": it.get("score"), "source": it.get("source", "manual"), "created_at": now, "status": "new",
                             **{k: it[k] for k in ("news_date", "publisher", "url", "why", "test") if it.get(k)}})
            have.add(topic.lower())
    _write_json(_ideas_file(aid, channel_id), ideas)
    return ideas


def update_idea(aid: str, channel_id: str, idea_id: str, **changes) -> list[dict]:
    ideas = list_ideas(aid, channel_id)
    for i in ideas:
        if i["id"] == idea_id:
            i.update(changes)
    _write_json(_ideas_file(aid, channel_id), ideas)
    return ideas


def delete_idea(aid: str, channel_id: str, idea_id: str) -> list[dict]:
    ideas = [i for i in list_ideas(aid, channel_id) if i["id"] != idea_id]
    _write_json(_ideas_file(aid, channel_id), ideas)
    return ideas


# ------------------------------------------------------------------ autopilot state
def read_autopilot(aid: str) -> dict:
    f = account_dir(aid) / "autopilot.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def write_autopilot(aid: str, data: dict):
    _write_json(account_dir(aid) / "autopilot.json", data)
