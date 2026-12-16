"""Where things live on disk: channels, projects and ideas (all under the data folder)."""
from __future__ import annotations

import json
import re
import shutil
import uuid
from dataclasses import fields
from datetime import datetime, timezone
from pathlib import Path

from .config import ROOT, Channel, data_root, slugify

SAFE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,120}$")


def safe(name: str) -> str:
    if not SAFE.match(name or "") or ".." in name:
        raise ValueError(f"invalid name: {name!r}")
    return name


# ------------------------------------------------------------------ channels
def channels_dir() -> Path:
    d = data_root() / "channels"
    if not d.exists():
        d.mkdir(parents=True)
        for f in sorted((ROOT / "channels").glob("*.yaml")):  # first run: copy the examples
            ch = Channel.load(f)
            ch.save(d / f"{ch.id}.yaml")
    return d


def list_channels() -> list[Channel]:
    return [Channel.load(f) for f in sorted(channels_dir().glob("*.yaml"))]


def get_channel(channel_id: str) -> Channel:
    f = channels_dir() / f"{safe(channel_id)}.yaml"
    if not f.exists():
        raise KeyError(channel_id)
    return Channel.load(f)


def save_channel(data: dict, channel_id: str | None = None) -> Channel:
    known = {f.name for f in fields(Channel)}
    clean = {k: v for k, v in data.items() if k in known}
    if channel_id:
        clean["id"] = channel_id
    else:
        base = slugify(clean.get("name", "channel"))
        cid, n = base, 2
        while (channels_dir() / f"{cid}.yaml").exists():
            cid, n = f"{base}-{n}", n + 1
        clean["id"] = cid
    ch = Channel(**{**Channel().to_dict(), **clean})
    from .styles import get_style

    get_style(ch.style)  # validates
    ch.save(channels_dir() / f"{safe(ch.id)}.yaml")
    return ch


# ------------------------------------------------------------------ projects
def projects_root() -> Path:
    return data_root() / "projects"


def project_dir(channel_id: str, project_id: str) -> Path:
    d = projects_root() / safe(channel_id) / safe(project_id)
    if not (d / "project.json").exists():
        raise KeyError(project_id)
    return d


def read_project(d: Path) -> dict:
    try:
        return json.loads((d / "project.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def list_projects(channel_id: str | None = None) -> list[dict]:
    root = projects_root()
    if not root.exists():
        return []
    dirs = root.glob(f"{safe(channel_id)}/*/project.json" if channel_id else "*/*/project.json")
    out = [p for p in (read_project(f.parent) for f in dirs) if p]
    out.sort(key=lambda p: p.get("created_at", ""), reverse=True)
    return out


def delete_project(channel_id: str, project_id: str):
    shutil.rmtree(project_dir(channel_id, project_id))


# ------------------------------------------------------------------ ideas
def _ideas_file(channel_id: str) -> Path:
    d = data_root() / "ideas"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{safe(channel_id)}.json"


def list_ideas(channel_id: str) -> list[dict]:
    f = _ideas_file(channel_id)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


def _save_ideas(channel_id: str, ideas: list[dict]):
    f = _ideas_file(channel_id)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(ideas, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


def add_ideas(channel_id: str, items: list[dict]) -> list[dict]:
    ideas = list_ideas(channel_id)
    have = {i["topic"].strip().lower() for i in ideas}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for it in items:
        topic = str(it.get("topic", "")).strip()
        if topic and topic.lower() not in have:
            ideas.insert(0, {"id": uuid.uuid4().hex[:10], "topic": topic, "angle": str(it.get("angle", "")),
                             "score": it.get("score"), "source": it.get("source", "manual"), "created_at": now, "status": "new"})
            have.add(topic.lower())
    _save_ideas(channel_id, ideas)
    return ideas


def update_idea(channel_id: str, idea_id: str, **changes) -> list[dict]:
    ideas = list_ideas(channel_id)
    for i in ideas:
        if i["id"] == idea_id:
            i.update(changes)
    _save_ideas(channel_id, ideas)
    return ideas


def delete_idea(channel_id: str, idea_id: str) -> list[dict]:
    ideas = [i for i in list_ideas(channel_id) if i["id"] != idea_id]
    _save_ideas(channel_id, ideas)
    return ideas
