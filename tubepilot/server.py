"""The dashboard: a small web server (FastAPI) + the background render worker.

Run:  python -m tubepilot serve            (then open http://SERVER:8000)
The first visit asks you to create a password. Everything else needs that login.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import logging
import secrets
import shutil
import threading
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, publish, store
from .config import (
    CHANNEL_LOOKS, EDITABLE_KEYS, OWNER, VOICE_PRESETS, Settings, account_dir, account_exists, check_voice, data_root,
    list_accounts, migrate_legacy_layout, read_account, read_system, slugify, voice_language, write_account, write_system,
)
from .languages import LANGUAGES
from .human_voice import AUDIO_EXT, input_dir, missing_scenes, whisper_available, write_teleprompter
from . import assistant, motion
from .pipeline import Project, new_project
from .script import VideoScript
from .worker import Worker, enqueue, reset_all, reset_render

PUBLISH_TARGETS = {"youtube", "instagram"}

log = logging.getLogger(__name__)
WEB = Path(__file__).resolve().parent / "web"
COOKIE = "tp_session"
SESSION_DAYS = 30
worker = Worker()


# ------------------------------------------------------------------ auth helpers
def _secret() -> bytes:
    sysd = read_system()
    if not sysd.get("secret"):
        sysd["secret"] = secrets.token_hex(32)
        write_system(sysd)
    return bytes.fromhex(sysd["secret"])


def _hash_pw(pw: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${h.hex()}"


def _check_pw(pw: str, stored: str) -> bool:
    try:
        _, salt, _h = stored.split("$")
        return hmac.compare_digest(_hash_pw(pw, bytes.fromhex(salt)), stored)
    except ValueError:
        return False


def _sign(aid: str, exp: int, gen: int) -> str:
    mac = hmac.new(_secret(), f"{aid}|{exp}|{gen}".encode(), hashlib.sha256).hexdigest()
    return f"{aid}.{exp}.{gen}.{mac}"


def _session_account(token: str | None) -> str | None:
    """The account a session cookie belongs to, or None if it is missing, expired or forged."""
    try:
        aid, exp, gen, _mac = (token or "").split(".")
        if int(exp) < time.time() or not account_exists(aid):
            return None
        # "gen" changes when the password changes, which logs out every other device.
        if int(gen) != read_account(aid).get("session_gen", 0):
            return None
        return aid if hmac.compare_digest(_sign(aid, int(exp), int(gen)), token) else None
    except (ValueError, AttributeError):
        return None


def _set_session(resp: Response, request: Request, aid: str):
    exp = int(time.time()) + SESSION_DAYS * 86400
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    token = _sign(aid, exp, read_account(aid).get("session_gen", 0))
    resp.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=https)


def account(request: Request) -> str:
    """FastAPI dependency: the logged-in account id (every data call is scoped to it)."""
    aid = _session_account(request.cookies.get(COOKIE))
    if not aid:
        raise HTTPException(401, "Please log in")
    return aid


_attempts: dict[str, list[float]] = defaultdict(list)


def _rate_limit(request: Request):
    ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "?").split(",")[0].strip()
    now = time.time()
    _attempts[ip] = [t for t in _attempts[ip] if now - t < 900]
    if len(_attempts[ip]) >= 10:
        raise HTTPException(429, "Too many attempts. Try again in 15 minutes.")
    _attempts[ip].append(now)


# ------------------------------------------------------------------ app
@asynccontextmanager
async def lifespan(_app: FastAPI):
    if migrate_legacy_layout():
        log.info("Moved existing data into the owner account")
    _secret()
    worker.start()
    yield
    worker.stop()


app = FastAPI(title="by Nuria", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/assets/") and "cache-control" not in resp.headers:
        # the browser asks every time whether its copy is still current (a tiny request when it is), so an
        # update shows at the next refresh instead of hours later
        resp.headers["Cache-Control"] = "no-cache"
    return resp


class PasswordChange(BaseModel):
    current: str
    new: str


class Login(BaseModel):
    password: str
    account: str = OWNER


@app.get("/api/auth")
def auth_state(request: Request):
    aid = _session_account(request.cookies.get(COOKIE))
    return {
        "setup_needed": not read_account(OWNER).get("password_hash") if OWNER in list_accounts() or not list_accounts() else False,
        "logged_in": bool(aid),
        "account": {"id": aid, "name": read_account(aid).get("name", aid)} if aid else None,
        "version": __version__,
    }


@app.post("/api/setup")
def setup(body: Login, request: Request, response: Response):
    """First visit only: create the owner account's password."""
    acc = read_account(OWNER)
    if acc.get("password_hash"):
        raise HTTPException(400, "Already set up")
    if len(body.password) < 8:
        raise HTTPException(400, "Use at least 8 characters")
    acc.update({"name": acc.get("name", "Owner"), "password_hash": _hash_pw(body.password), "session_gen": 0,
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    write_account(OWNER, acc)
    _set_session(response, request, OWNER)
    return {"ok": True}


@app.post("/api/login")
def login(body: Login, request: Request, response: Response):
    _rate_limit(request)
    aid = (body.account or OWNER).strip().lower()
    stored = read_account(aid).get("password_hash", "") if account_exists(aid) else ""
    if not stored or not _check_pw(body.password, stored):
        raise HTTPException(401, "Wrong account or password")
    _set_session(response, request, aid)
    return {"ok": True}


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE)
    return {"ok": True}


@app.post("/api/password")
def change_password(body: PasswordChange, request: Request, response: Response, aid: str = Depends(account)):
    _rate_limit(request)
    acc = read_account(aid)
    if not _check_pw(body.current, acc.get("password_hash", "")):
        raise HTTPException(401, "Current password is wrong")
    if len(body.new) < 8:
        raise HTTPException(400, "Use at least 8 characters")
    acc["password_hash"] = _hash_pw(body.new)
    acc["session_gen"] = acc.get("session_gen", 0) + 1  # log out every other device
    write_account(aid, acc)
    _set_session(response, request, aid)
    return {"ok": True}


# ------------------------------------------------------------------ overview
def _summary(p: dict) -> dict:
    out = p.get("outputs", {})
    thumb = out.get("thumbnail")
    preview = None
    if p.get("id") and p.get("channel") and p.get("status") == "ready" and not p.get("cleaned"):
        preview = out.get("preview") or out.get("video")
        if not preview and p.get("format") == "short" and out.get("shorts"):
            preview = out["shorts"][0].get("file")
    return {
        "preview_url": f"/media/{p['channel']}/{p['id']}/{preview}?v={p.get('updated_at', '')}" if preview else None,
        "id": p.get("id"), "channel": p.get("channel"), "topic": p.get("topic"), "title": p.get("title") or p.get("topic"),
        "status": p.get("status"), "detail": p.get("detail", ""), "review": p.get("review", "pending"),
        "created_at": p.get("created_at"), "updated_at": p.get("updated_at"), "duration": p.get("duration"),
        "voice_mode": p.get("voice_mode", "ai"), "shorts": len(out.get("shorts", [])), "look": p.get("look", "footage"),
        "auto_look": p.get("auto_look"), "kind": p.get("kind", "general"), "format": p.get("format", "long"),
        "thumbnail": f"/media/{p.get('channel')}/{p.get('id')}/{thumb}?v={p.get('updated_at', '')}" if thumb else None,
    }


def _worker_info(aid: str) -> dict:
    cur = worker.current
    mine = worker.queue(aid)
    return {"rendering_mine": bool(cur and cur[0] == aid), "busy": bool(cur), "queued": len(mine)}


@app.get("/api/overview")
def overview(channel: str | None = None, aid: str = Depends(account)):
    projects = store.list_projects(aid, channel)
    count = lambda f: sum(1 for p in projects if f(p))  # noqa: E731
    return {
        "counts": {
            "ready": count(lambda p: p.get("status") == "ready" and p.get("review") == "pending"),
            "working": count(lambda p: p.get("status") not in ("ready", "failed", "needs_voice")),
            "needs_voice": count(lambda p: p.get("status") == "needs_voice"),
            "approved": count(lambda p: p.get("review") == "approved"),
        },
        "projects": [_summary(p) for p in projects[:50]],
        "worker": _worker_info(aid),
    }


# ------------------------------------------------------------------ projects
class NewProject(BaseModel):
    channel: str
    topic: str
    voice_mode: str | None = None
    look: str | None = None  # auto | footage | motion | whiteboard (default: the channel's)
    format: str | None = None  # long | short (default: what the channel makes)
    make_shorts: bool = True
    quiz: str | None = None  # quiz channels: "geography:capitals", or "auto" (the subject used least lately)
    idea_id: str | None = None
    thumb_idea: str = ""       # what the thumbnail picture should show (optional)
    thumb_text: str = ""       # the words on it (optional; the AI writes them otherwise)
    thumb_look_words: str = ""  # how the words should look, in plain words (optional)


def _clean_thumb_text(t: str) -> str:
    lines = [" ".join(x.split()) for x in (t or "").replace("\r", "").split("\n")]
    return "\n".join(x for x in lines if x)[:200]


class ProjectPatch(BaseModel):
    title: str | None = None
    description: str | None = None
    tags: list[str] | None = None
    review: str | None = None
    review_note: str | None = None


def _dir(aid: str, channel: str, pid: str) -> Path:
    try:
        return store.project_dir(aid, channel, pid)
    except (KeyError, ValueError):
        raise HTTPException(404, "Project not found") from None


@app.post("/api/projects")
def create_project(body: NewProject, aid: str = Depends(account)):
    from . import quiz

    topic = body.topic.strip()
    try:
        ch = store.get_channel(aid, body.channel)
    except (KeyError, ValueError):
        raise HTTPException(404, "Channel not found") from None
    quiz_pick = None
    if ch.kind == "quiz":  # the questions come from the subject and theme, not from a typed topic
        q_topic, _, q_theme = (body.quiz or "auto").partition(":")
        if q_topic in quiz.THEMES and q_theme in dict(quiz.THEMES[q_topic]):
            quiz_pick = (q_topic, q_theme)
            topic = dict(quiz.THEMES[q_topic])[q_theme]
        else:
            topic = topic or "Quiz"
    story_auto = ch.kind == "stories" and len(topic) < 4
    if story_auto:
        topic = "A new story"
    if len(topic) < 4:
        raise HTTPException(400, "Write a topic first")
    if body.voice_mode not in (None, "ai", "human"):
        raise HTTPException(400, "voice_mode must be ai or human")
    if body.look not in (None, "", *CHANNEL_LOOKS):
        raise HTTPException(400, "look must be auto, footage, motion or whiteboard")
    if body.format not in (None, "", "long", "short"):
        raise HTTPException(400, "format must be long or short")
    if ch.kind == "general" and len(topic) > 2400:
        raise HTTPException(400, "Keep the brief under 2,400 characters, including the angle.")
    p = new_project(Settings.load(aid), ch, topic if ch.kind == "general" else topic[:200],
                    body.voice_mode, body.look or None, body.format or None)
    if body.idea_id and ch.kind == "general":
        idea = next((it for it in store.list_ideas(aid, ch.id) if it["id"] == body.idea_id), {})
        if idea.get("news_date"):
            p.data["news_date"] = idea["news_date"]
        p.data["editorial_test"] = idea.get("test", "")
        p.save()
    if quiz_pick or story_auto:
        if quiz_pick:
            p.data.update(quiz_topic=quiz_pick[0], quiz_theme=quiz_pick[1])
        p.data["story_idea_auto"] = story_auto
        p.save()
    req = {"idea": body.thumb_idea.strip()[:400], "text": _clean_thumb_text(body.thumb_text),
           "look_words": body.thumb_look_words.strip()[:500]}
    if any(req.values()):
        p.data["thumb_request"] = req
        p.save()
    if body.idea_id:
        store.update_idea(aid, ch.id, body.idea_id, status="used", project=p.data["id"])
    enqueue(p.dir, body.make_shorts)
    worker.poke()
    return _summary(p.data)


_previews_tried: set[str] = set()  # one attempt per video per server start


def _backfill_preview(d: Path, data: dict):
    """Videos made before previews existed get one, built once in the background."""
    out = data.get("outputs", {})
    key = str(d)
    if not out.get("video") or out.get("preview") or data.get("status") != "ready" or key in _previews_tried:
        return
    _previews_tried.add(key)

    def go():
        try:
            from .media_tools import make_preview
            make_preview(d / out["video"], d / "preview.mp4")
            pr = Project(d)
            if pr.data.get("outputs", {}).get("video") == out["video"]:
                pr.data["outputs"]["preview"] = "preview.mp4"
                pr.save()
        except Exception as e:  # noqa: BLE001
            log.warning("Preview for %s failed: %s", d.name, e)

    threading.Thread(target=go, daemon=True).start()


@app.get("/api/projects/{channel}/{pid}")
def get_project(channel: str, pid: str, aid: str = Depends(account)):
    d = _dir(aid, channel, pid)
    data = store.read_project(d)
    if data:
        _backfill_preview(d, data)
    script = None
    sf = d / "script.json"
    if sf.exists():
        script = VideoScript.from_dict(__import__("json").loads(sf.read_text(encoding="utf-8"))).to_dict()
    voice = []
    if script:
        folder = input_dir(d)
        for i in range(1, len(script["scenes"]) + 1):
            f = next((folder / f"scene_{i:03d}{e}" for e in AUDIO_EXT if (folder / f"scene_{i:03d}{e}").exists()), None)
            voice.append({"scene": i, "file": f"/media/{channel}/{pid}/voice_in/{f.name}?v={int(f.stat().st_mtime)}" if f else None})
    base = f"/media/{channel}/{pid}/"
    out = data.get("outputs", {})
    v = data.get("updated_at", "")
    media = {
        "video": base + out["video"] + f"?v={v}" if out.get("video") else None,
        "preview": base + out["preview"] + f"?v={v}" if out.get("preview") and (d / out["preview"]).exists() else None,
        "thumbnail": base + out["thumbnail"] + f"?v={v}" if out.get("thumbnail") else None,
        "shorts": [{**s, "url": base + s["file"] + f"?v={v}"} for s in out.get("shorts", [])],
        "thumbs": [{**t, "url": base + t["file"]} for t in data.get("thumbs", []) if (d / t["file"]).exists()],
    }
    from . import imagegen
    media["thumb_ai"] = imagegen.providers(Settings.load(aid))
    return {"project": data, "summary": _summary(data), "script": script, "voice": voice, "media": media,
            "full_take": any((input_dir(d) / f"full{e}").exists() for e in AUDIO_EXT)}


@app.patch("/api/projects/{channel}/{pid}")
def patch_project(channel: str, pid: str, body: ProjectPatch, aid: str = Depends(account)):
    pr = Project(_dir(aid, channel, pid))
    if body.review is not None and body.review not in ("pending", "approved", "rejected"):
        raise HTTPException(400, "bad review value")
    was = pr.data.get("review")
    for k, val in body.model_dump(exclude_none=True).items():
        pr.data[k] = [t.strip() for t in val if t.strip()][:30] if k == "tags" else val
    if body.review is not None and body.review != was:
        pr.data["reviewed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    pr.save()
    out = _summary(pr.data)
    if body.review == "approved" and was != "approved" and pr.data.get("status") == "ready":
        # approving puts it on the channel's posting plan (if YouTube is connected and nothing is scheduled yet)
        from . import autopost

        d = pr.dir
        if not any(j.get("target") == "youtube" for j in publish.list_jobs(d)):
            try:
                out["scheduled"] = _plan_view(aid, autopost.schedule(aid, d))
                worker.poke_publisher()
            except (ValueError, KeyError) as e:
                out["schedule_note"] = str(e)
    return out


def _plan_view(aid: str, jobs: list[dict]) -> list[dict]:
    from .autopost import _parse, _tz

    tz = _tz(Settings.load(aid).timezone)
    return [{"item": j["item"], "at": j["at"], "local": _parse(j["at"]).astimezone(tz).strftime("%a %d %b, %H:%M")} for j in jobs]


@app.post("/api/projects/{channel}/{pid}/publish/plan")
def publish_on_plan(channel: str, pid: str, aid: str = Depends(account)):
    """Put this video and its Shorts on the channel's posting plan (next free days and Short times)."""
    from . import autopost

    d = _dir(aid, channel, pid)
    try:
        jobs = autopost.schedule(aid, d)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    if jobs:
        worker.poke_publisher()
    return {"scheduled": _plan_view(aid, jobs)}


@app.post("/api/projects/{channel}/{pid}/render")
def rerender(channel: str, pid: str, fresh: bool = False, look: str | None = None, scratch: bool = False,
             aid: str = Depends(account)):
    """Continue (after recording voice / after a failure) or, with fresh=true, re-edit from scratch.
    With look=footage|motion|whiteboard the video is made again in that look."""
    d = _dir(aid, channel, pid)
    data = store.read_project(d)
    if worker.is_current(aid, channel, pid):
        raise HTTPException(409, "It is rendering right now")
    _no_active_publish(d)
    if look is not None:
        if look not in CHANNEL_LOOKS:
            raise HTTPException(400, "look must be auto, footage, motion or whiteboard")
        if data.get("kind", "general") != "general":
            raise HTTPException(400, "Quiz and story videos always have their own look")
        pr = Project(d)
        pr.data["look"] = look
        for k in ("look_note", "auto_look", "look_reason"):
            pr.data.pop(k, None)
        pr.save()
        fresh = True
    if data.get("voice_mode") == "human" and (d / "script.json").exists():
        n = len(__import__("json").loads((d / "script.json").read_text(encoding="utf-8"))["scenes"])
        if missing_scenes(d, n):
            raise HTTPException(400, "Record every scene first")
    if scratch:
        reset_all(d)
    elif fresh:
        reset_render(d)
    enqueue(d)
    worker.poke()
    return {"ok": True}


@app.post("/api/projects/{channel}/{pid}/voice-mode")
def switch_voice(channel: str, pid: str, mode: str, aid: str = Depends(account)):
    if mode not in ("ai", "human"):
        raise HTTPException(400, "mode must be ai or human")
    d = _dir(aid, channel, pid)
    if worker.is_current(aid, channel, pid):
        raise HTTPException(409, "It is rendering right now")
    _no_active_publish(d)
    pr = Project(d)
    pr.data["voice_mode"] = mode
    pr.save()
    reset_render(d)
    sf = d / "script.json"
    if mode == "human" and sf.exists():
        write_teleprompter(d, VideoScript.from_dict(__import__("json").loads(sf.read_text(encoding="utf-8"))).scenes)
    enqueue(d)
    worker.poke()
    return {"ok": True}


@app.post("/api/projects/{channel}/{pid}/voice/{scene}")
async def upload_voice(channel: str, pid: str, scene: int, file: UploadFile = File(...), aid: str = Depends(account)):
    d = _dir(aid, channel, pid)
    ext = Path(file.filename or "").suffix.lower()
    if ext not in AUDIO_EXT:
        ext = ".webm" if "webm" in (file.content_type or "") else ".m4a" if "mp4" in (file.content_type or "") else ""
    if not ext:
        raise HTTPException(400, "Unsupported audio format")
    if not 1 <= scene <= 500:
        raise HTTPException(400, "bad scene number")
    folder = input_dir(d)
    for e in AUDIO_EXT:
        (folder / f"scene_{scene:03d}{e}").unlink(missing_ok=True)
    target = folder / f"scene_{scene:03d}{ext}"
    size = 0
    with open(target, "wb") as f:
        while chunk := await file.read(1 << 20):
            size += len(chunk)
            if size > 80 << 20:
                f.close()
                target.unlink(missing_ok=True)
                raise HTTPException(413, "Recording too large (80 MB max)")
            f.write(chunk)
    return {"ok": True, "file": f"/media/{channel}/{pid}/voice_in/{target.name}?v={int(time.time())}"}


@app.delete("/api/projects/{channel}/{pid}/voice/{scene}")
def delete_voice(channel: str, pid: str, scene: int, aid: str = Depends(account)):
    folder = input_dir(_dir(aid, channel, pid))
    for e in AUDIO_EXT:
        (folder / f"scene_{scene:03d}{e}").unlink(missing_ok=True)
    return {"ok": True}


@app.delete("/api/projects/{channel}/{pid}")
def remove_project(channel: str, pid: str, aid: str = Depends(account)):
    if worker.is_current(aid, channel, pid):
        raise HTTPException(409, "It is rendering right now")
    d = _dir(aid, channel, pid)
    if any(j["status"] == "running" for j in publish.list_jobs(d)):
        raise HTTPException(409, "It is uploading right now")
    store.delete_project(aid, channel, pid)
    return {"ok": True}


class ThumbIn(BaseModel):
    look: dict | None = None
    look_words: str = ""
    text: str | None = None
    idea: str = ""
    layout: str | None = None
    source: str | None = None
    text_color: str | None = None
    new_picture: bool = True
    from_version: int | None = None
    ai_words: bool | None = None


_thumb_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)


@app.post("/api/projects/{channel}/{pid}/thumbnail")
def make_thumb(channel: str, pid: str, body: ThumbIn, aid: str = Depends(account)):
    """Make a new thumbnail version: new words/position keep the picture; new_picture makes a new one."""
    from . import thumbnail

    d = _dir(aid, channel, pid)
    if worker.is_current(aid, channel, pid):
        raise HTTPException(409, "This video is being edited right now. Change the thumbnail when it is finished.")
    _no_active_publish(d)
    text = None if body.text is None else _clean_thumb_text(body.text)
    if body.layout is not None and body.layout not in thumbnail.LAYOUTS:
        raise HTTPException(400, "Unknown text position")
    if body.source is not None and body.source not in thumbnail.SOURCES:
        raise HTTPException(400, "Unknown picture source")
    if body.text_color and not __import__("re").match(r"^#[0-9a-fA-F]{6}$", body.text_color):
        raise HTTPException(400, "Text colour must look like #FFFFFF")
    lock = _thumb_locks[str(d)]
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "A thumbnail for this video is already being made")
    try:
        rec = thumbnail.remake(d, Settings.load(aid), _channel_or_404(aid, channel), text=text, idea=body.idea[:400],
                               layout=body.layout, source=body.source, text_color=body.text_color,
                               new_picture=body.new_picture, from_version=body.from_version,
                               look=body.look, look_words=body.look_words[:500], ai_words=body.ai_words)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    finally:
        lock.release()
    if text is not None:  # remember the words for the next re-edit
        sf = d / "script.json"
        if sf.exists():
            js = __import__("json")
            sc = js.loads(sf.read_text(encoding="utf-8"))
            sc["thumbnail_text"] = text
            sf.write_text(js.dumps(sc, indent=1, ensure_ascii=False), encoding="utf-8")
    return rec


class PromptIn(BaseModel):
    text: str | None = None
    idea: str = ""
    look: dict | None = None
    new_idea: bool = False


@app.post("/api/projects/{channel}/{pid}/thumbnail/prompt")
def thumb_prompt(channel: str, pid: str, body: PromptIn, aid: str = Depends(account)):
    """A ready-to-paste prompt for Gemini / ChatGPT: the channel's fixed style + this video's topic and words."""
    import json as js

    from . import thumbnail

    d = _dir(aid, channel, pid)
    ch = _channel_or_404(aid, channel)
    data = store.read_project(d) or {}
    script = js.loads((d / "script.json").read_text(encoding="utf-8")) if (d / "script.json").exists() else {}
    topic, title = data.get("topic", script.get("topic", "")), data.get("title", script.get("title", ""))
    text = _clean_thumb_text(body.text) if body.text is not None else script.get("thumbnail_text", "")
    idea = body.idea.strip()[:400]
    if not idea:
        idea = data.get("thumb_chat_idea", "") if not body.new_idea else ""
        if not idea:
            llm = None
            try:
                from .llm import get_llm

                llm = get_llm(Settings.load(aid))
                llm = None if getattr(llm, "name", "") == "offline" else llm
            except Exception:  # noqa: BLE001
                llm = None
            idea = thumbnail.scene_idea(llm, topic, title, ch.niche, ch.thumb_style)
            pr = __import__("tubepilot.pipeline", fromlist=["Project"]).Project(d)
            pr.data["thumb_chat_idea"] = idea
            pr.save()
    return {"prompt": thumbnail.chat_prompt(ch, topic=topic, title=title, text=text, idea=idea, look=body.look),
            "idea": idea}


@app.post("/api/projects/{channel}/{pid}/thumbnail/upload")
async def thumb_upload(channel: str, pid: str, file: UploadFile = File(...), aid: str = Depends(account)):
    """Use a thumbnail made in Gemini, ChatGPT, Canva...: it becomes a new version and is used right away."""
    from . import thumbnail

    d = _dir(aid, channel, pid)
    if worker.is_current(aid, channel, pid):
        raise HTTPException(409, "This video is being edited right now. Add the thumbnail when it is finished.")
    _no_active_publish(d)
    data = await file.read((15 << 20) + 1)
    if len(data) > 15 << 20:
        raise HTTPException(413, "Picture too large (15 MB max)")
    try:
        return thumbnail.add_upload(d, data, note="uploaded")
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


class LookIn(BaseModel):
    words: str
    base: dict | None = None


@app.post("/api/thumbnail-look")
def thumb_look(body: LookIn, aid: str = Depends(account)):
    """Turn 'how the text should look' (plain words) into settings the screen can show and adjust."""
    from . import thumbnail
    from .llm import get_llm

    llm = None
    try:
        llm = get_llm(Settings.load(aid))
        if getattr(llm, "name", "") == "offline":
            llm = None
    except Exception:  # noqa: BLE001 - keyword reading is used instead
        llm = None
    return thumbnail.look_from_words(llm, body.words, body.base)


@app.post("/api/projects/{channel}/{pid}/thumbnail/{n}")
def pick_thumb(channel: str, pid: str, n: int, aid: str = Depends(account)):
    from . import thumbnail

    d = _dir(aid, channel, pid)
    _no_active_publish(d)
    try:
        return thumbnail.use_version(d, n)
    except ValueError as e:
        raise HTTPException(404, str(e)) from None


@app.get("/media/{channel}/{pid}/{path:path}")
def media(channel: str, pid: str, path: str, download: int = 0, aid: str = Depends(account)):
    d = _dir(aid, channel, pid)
    parts = Path(path).parts
    allowed = (len(parts) == 1 and (parts[0] in ("video.mp4", "preview.mp4", "thumbnail.jpg", "teleprompter.txt") or (parts[0].startswith("short_") and parts[0].endswith(".mp4")))) or (
        len(parts) == 2 and parts[0] in ("voice_in", "thumbs") and store.SAFE.match(parts[1])
    )
    f = (d / path).resolve()
    if not allowed or not f.is_file() or d.resolve() not in f.parents:
        raise HTTPException(404, "Not found")
    if download:  # "Save as" with a readable name, e.g. why-inflation-happens-short-2.mp4
        title = (store.read_project(d) or {}).get("title") or pid
        stem = slugify(title, 70) + ("" if parts[0] == "video.mp4" else "-" + Path(parts[-1]).stem.replace("_", "-"))
        return FileResponse(f, filename=stem + f.suffix, headers={"Cache-Control": "private, max-age=3600"})
    return FileResponse(f, headers={"Cache-Control": "private, max-age=3600"})


# ------------------------------------------------------------------ channels
@app.get("/api/channels")
def channels(aid: str = Depends(account)):
    from .styles import STYLES

    return {"channels": [{**c.to_dict(), "connections": publish.connection_summary(aid, c.id)} for c in store.list_channels(aid)],
            "styles": list(STYLES), "publish_keys": _publish_keys(aid), "voices": VOICE_PRESETS,
            "languages": [[k, v["label"]] for k, v in LANGUAGES.items()],
            "quiz_themes": {k: [list(t) for t in v] for k, v in quiz_themes().items()}}


def quiz_themes() -> dict:
    from .quiz import THEMES

    return THEMES


VOICE_SAMPLES = {
    "stories": "Once upon a time, in a little house by the sea, lived a curious penguin called Pip. "
               "Every night, Pip looked up at the stars, and made a wish.",
    "quiz": "Question five. What is the capital city of Australia? Is it Sydney, Melbourne, Canberra, or Perth? "
            "Three, two, one... It's Canberra!",
    "general": "Every year, the money in your savings account buys a little less. Here is why that happens, "
               "and what you can do about it.",
}
# Hindi and Urdu samples: everyday speech with English words, written in the voice's own script (see languages.py)
VOICE_SAMPLES_MIXED = {
    "hi": {
        "general": "हर साल आपके सेविंग्स अकाउंट का पैसा थोड़ी कम चीज़ें ख़रीद पाता है। चलिए समझते हैं कि ऐसा क्यों होता है, "
                   "और आप इसके बारे में क्या कर सकते हैं।",
        "stories": "समंदर के किनारे एक छोटे से घर में, पिप नाम का एक बहुत क्यूरियस पेंगुइन रहता था। "
                   "हर रात पिप तारों को देखता, और एक विश माँगता।",
    },
    "ur": {
        "general": "ہر سال آپ کے سیونگز اکاؤنٹ کا پیسہ تھوڑی کم چیزیں خرید پاتا ہے۔ چلیے سمجھتے ہیں کہ ایسا کیوں ہوتا ہے، "
                   "اور آپ اس کے بارے میں کیا کر سکتے ہیں۔",
        "stories": "سمندر کے کنارے ایک چھوٹے سے گھر میں، پِپ نام کا ایک بہت کیوریس پینگوئن رہتا تھا۔ "
                   "ہر رات پِپ تاروں کو دیکھتا، اور ایک وِش مانگتا۔",
    },
}


@app.get("/api/voice-sample")
def voice_sample(voice: str, rate: str = "+0%", pitch: str = "+0Hz", kind: str = "general", lang: str = "",
                 aid: str = Depends(account)):
    """A few seconds of a voice reading a line made for the channel type (and language), to hear it before choosing."""
    import hashlib

    from .languages import normalize
    from .tts import NATURAL, synthesize

    try:
        voice, rate, pitch = check_voice(voice, rate, pitch)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    kind = kind if kind in VOICE_SAMPLES else "general"
    lang = normalize(lang) if lang else voice_language(voice)
    mixed = VOICE_SAMPLES_MIXED.get(lang, {})
    line = mixed.get(kind) or mixed.get("general") or VOICE_SAMPLES[kind]
    folder = account_dir(aid) / "cache" / "voice_samples"
    folder.mkdir(parents=True, exist_ok=True)
    wav = folder / (hashlib.sha1(f"{voice}|{rate}|{pitch}|{kind}|{lang}".encode()).hexdigest()[:16] + ".wav")
    if not wav.exists():
        old = sorted(folder.glob("*.wav"), key=lambda f: f.stat().st_mtime)
        for f in old[:-40]:  # keep the folder small
            f.unlink(missing_ok=True)
        try:
            sp = synthesize(line, wav, voice, rate, pitch=pitch, tries=2)
        except Exception as e:  # noqa: BLE001
            wav.unlink(missing_ok=True)
            log.warning("Voice sample failed for %s: %s", voice, e)
            raise HTTPException(502, "The voice service did not answer, or that voice name does not exist. Try again in a minute.") from None
        if sp.engine != NATURAL:
            wav.unlink(missing_ok=True)
            raise HTTPException(502, "The voice service did not answer")
    return FileResponse(wav, media_type="audio/wav", headers={"Cache-Control": "private, max-age=86400"})


@app.post("/api/channels")
def create_channel(body: dict, aid: str = Depends(account)):
    try:
        return store.save_channel(aid, body).to_dict()
    except (TypeError, ValueError) as e:
        raise HTTPException(400, str(e)) from None


@app.put("/api/channels/{cid}")
def update_channel(cid: str, body: dict, aid: str = Depends(account)):
    try:
        store.get_channel(aid, cid)
        return store.save_channel(aid, body, cid).to_dict()
    except KeyError:
        raise HTTPException(404, "Channel not found") from None
    except (TypeError, ValueError) as e:
        raise HTTPException(400, str(e)) from None


@app.delete("/api/channels/{cid}")
def remove_channel(cid: str, aid: str = Depends(account)):
    from .worker import BUSY

    _channel_or_404(aid, cid)
    if any(p.get("status") in BUSY for p in store.list_projects(aid, cid)):
        raise HTTPException(409, "A video of this channel is still being made. Wait for it to finish, then delete.")
    store.delete_channel(aid, cid)
    return {"ok": True}


@app.get("/api/queue/{cid}")
def publish_queue(cid: str, aid: str = Depends(account)):
    from . import autopost

    _channel_or_404(aid, cid)
    zone = autopost._tz(Settings.load(aid).timezone)
    rows = [{"id": j["id"], "at": j["at"], "local": autopost._parse(j["at"]).astimezone(zone).strftime("%a %d %b, %H:%M"),
             "short": autopost._is_short(p, j["item"]),
             "title": publish.items(p).get(j["item"], {}).get("title") or p.get("title", "")}
            for _d, p, j in autopost.channel_jobs(aid, cid) if j.get("status") == "scheduled"]
    return {"queue": sorted(rows, key=lambda r: autopost._parse(r["at"]))}


@app.post("/api/queue/{cid}/{jid}")
def move_post(cid: str, jid: str, step: int, aid: str = Depends(account)):
    from . import autopost

    _channel_or_404(aid, cid)
    autopost.move(aid, cid, jid, step)
    return publish_queue(cid, aid)


MODES = {"off": (False, False), "review": (True, False), "auto": (True, True)}


@app.post("/api/channels/{cid}/autopilot")
def set_autopilot(cid: str, mode: str, cancel_scheduled: bool = False, aid: str = Depends(account)):
    """Quick switch: off | review (makes videos, you approve) | auto (makes and posts by itself)."""
    if mode not in MODES:
        raise HTTPException(400, "mode must be off, review or auto")
    ch = _channel_or_404(aid, cid)
    on, post = MODES[mode]
    data = {**ch.to_dict(), "autopilot": on, "auto_publish": post}
    if on and not ch.auto_days:
        data["auto_days"] = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    ch = store.save_channel(aid, data, cid)
    cancelled = 0
    if cancel_scheduled and mode != "auto":
        from . import autopost

        for d, proj, j in autopost.channel_jobs(aid, cid):
            if proj.get("approved_by") == "autopilot" and j.get("status") == "scheduled" and publish.cancel_job(d, j["id"]):
                cancelled += 1
    return {"channel": ch.to_dict(), "cancelled": cancelled}


# ------------------------------------------------------------------ assistant
class AskIn(BaseModel):
    message: str
    history: list[dict] = []
    channel: str | None = None
    project: str | None = None


class ApplyIn(BaseModel):
    actions: list[dict]
    channel: str | None = None
    project: str | None = None


def _assistant_target(aid: str, channel: str | None, project: str | None):
    ch = None
    if channel:
        try:
            ch = store.get_channel(aid, channel)
        except KeyError:
            raise HTTPException(404, "Channel not found") from None
    d = _dir(aid, channel, project) if (channel and project) else None
    return ch, d


@app.post("/api/assistant/ask")
def assistant_ask(body: AskIn, aid: str = Depends(account)):
    if not body.message.strip():
        raise HTTPException(400, "Write a message first")
    ch, d = _assistant_target(aid, body.channel, body.project)
    return assistant.ask(Settings.load(aid), aid, body.message, body.history, ch, d)


@app.post("/api/assistant/apply")
def assistant_apply(body: ApplyIn, aid: str = Depends(account)):
    ch, d = _assistant_target(aid, body.channel, body.project)
    touches_video = d is not None and any(isinstance(a, dict) and a.get("type") not in (
        "add_guideline", "remove_guideline", "update_channel", "note_feature_request") for a in body.actions)
    if touches_video:
        if worker.is_current(aid, body.channel, body.project):
            raise HTTPException(409, "This video is being edited right now. Apply the changes when it is finished.")
        _no_active_publish(d)
    res = assistant.apply_actions(aid, ch, d, body.actions, Settings.load(aid))
    if res["rerender"] and d is not None:
        reset_render(d)
        enqueue(d)
        worker.poke()
    return res


@app.get("/api/assistant/wishlist")
def assistant_wishlist(aid: str = Depends(account)):
    return {"items": assistant.wishlist(aid)}


# ------------------------------------------------------------------ ideas
class IdeaIn(BaseModel):
    topic: str
    angle: str = ""


@app.get("/api/ideas/{cid}")
def ideas(cid: str, aid: str = Depends(account)):
    return {"ideas": store.list_ideas(aid, cid)}


@app.post("/api/ideas/{cid}")
def add_idea(cid: str, body: IdeaIn, aid: str = Depends(account)):
    return {"ideas": store.add_ideas(aid, cid, [{"topic": body.topic, "angle": body.angle}])}


@app.post("/api/ideas/{cid}/generate")
def gen_ideas(cid: str, aid: str = Depends(account)):
    from .ideas import generate_ideas
    from .llm import LLMError, get_llm

    try:
        ch = store.get_channel(aid, cid)
    except (KeyError, ValueError):
        raise HTTPException(404, "Channel not found") from None
    existing = [i["topic"] for i in store.list_ideas(aid, cid)] + [p.get("topic", "") for p in store.list_projects(aid, cid)]
    from .ideas import idea_context

    settings = Settings.load(aid)
    try:
        new = generate_ideas(ch, (llm := get_llm(settings)), existing, context=idea_context(aid, ch, settings, llm=llm))
    except LLMError as e:
        raise HTTPException(502, f"The AI could not answer: {e}") from None
    return {"ideas": store.add_ideas(aid, cid, new), "added": len(new)}


@app.delete("/api/ideas/{cid}/{iid}")
def remove_idea(cid: str, iid: str, aid: str = Depends(account)):
    return {"ideas": store.delete_idea(aid, cid, iid)}


# ------------------------------------------------------------------ analytics + learning
def _channel_or_404(aid: str, cid: str):
    try:
        return store.get_channel(aid, cid)
    except (KeyError, ValueError):
        raise HTTPException(404, "Channel not found") from None


def _analytics_view(aid: str, cid: str) -> dict:
    from . import analytics, autopost

    ch = _channel_or_404(aid, cid)
    data = analytics.read(aid, cid)
    s = Settings.load(aid)
    state = store.read_autopilot(aid).get(cid, {})
    return {
        "connected": publish.connection_summary(aid, cid)["youtube"]["connected"],
        "channel": data.get("channel"), "history": data.get("history", []), "updated_at": data.get("updated_at"),
        "error": data.get("error", ""), "permission_missing": bool(data.get("analytics_permission_missing")),
        "videos": analytics.rows(aid, cid), "lessons": data.get("lessons", []), "directions": data.get("directions", []),
        "learned": data.get("learned"), "learn_note": data.get("learn_note", ""), "research": data.get("research"),
        "has_research_key": bool(s.youtube_api_key), "upcoming": autopost.upcoming(aid, cid, s.timezone),
        "autopilot": {"on": ch.autopilot, "auto_publish": ch.auto_publish, "days": ch.auto_days, "make_time": ch.auto_time,
                      "post_time": ch.post_time, "short_times": ch.short_times, "last": state},
    }


@app.get("/api/analytics/{cid}")
def analytics_get(cid: str, aid: str = Depends(account)):
    return _analytics_view(aid, cid)


@app.post("/api/analytics/{cid}/{action}")
def analytics_action(cid: str, action: str, aid: str = Depends(account)):
    from . import analytics, learn, research
    from .llm import LLMError, get_llm

    ch = _channel_or_404(aid, cid)
    s = Settings.load(aid)
    try:
        if action == "refresh":
            analytics.refresh(aid, cid)
        elif action == "learn":
            learn.learn(aid, ch, get_llm(s), force=True)
        elif action == "research":
            research.run(aid, ch, s)
        else:
            raise HTTPException(404)
    except HTTPException:
        raise
    except (ValueError, LLMError) as e:
        raise HTTPException(400, str(e)) from None
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"YouTube did not answer: {e}"[:300]) from None
    return _analytics_view(aid, cid)


@app.delete("/api/analytics/{cid}/lessons/{index}")
def analytics_forget(cid: str, index: int, aid: str = Depends(account)):
    from . import learn

    _channel_or_404(aid, cid)
    learn.remove(aid, cid, index)
    return _analytics_view(aid, cid)


# ------------------------------------------------------------------ settings + system
def _mask(v: str) -> str:
    return "" if not v else ("•" * 6 + v[-4:] if len(v) > 8 else "•" * len(v))


@app.get("/api/settings")
def get_settings(request: Request, aid: str = Depends(account)):
    s = Settings.load(aid)
    values = {
        "GEMINI_API_KEY": s.gemini_api_key, "GROQ_API_KEY": s.groq_api_key, "PEXELS_API_KEY": s.pexels_api_key,
        "TAVILY_API_KEY": s.tavily_api_key, "PIXABAY_API_KEY": s.pixabay_api_key, "YOUTUBE_API_KEY": s.youtube_api_key,
        "LLM_PROVIDER": s.llm_provider, "GEMINI_MODEL": s.gemini_model, "GROQ_MODEL": s.groq_model,
        "GOOGLE_CLIENT_ID": s.google_client_id, "GOOGLE_CLIENT_SECRET": s.google_client_secret,
        "INSTAGRAM_APP_ID": s.instagram_app_id, "INSTAGRAM_APP_SECRET": s.instagram_app_secret,
        "IMAGE_PROVIDER": s.image_provider, "CLOUDFLARE_ACCOUNT_ID": s.cloudflare_account_id,
        "CLOUDFLARE_API_TOKEN": s.cloudflare_api_token, "POLLINATIONS_API_KEY": s.pollinations_api_key,
    }
    secret = lambda k: k.endswith(("_KEY", "_SECRET", "_TOKEN"))  # noqa: E731
    acc = read_account(aid)
    base = _base_url(request)
    return {"keys": {k: {"set": bool(v), "value": _mask(v) if secret(k) else v} for k, v in values.items()},
            "timezone": s.timezone, "account": {"id": aid, "name": acc.get("name", aid)},
            "publishing": {"youtube_audited": bool(acc.get("youtube_audited")), "base_url": base,
                           "public_problem": publish.public_base_problem(base),
                           "redirect": {t: f"{base}/api/connect/{t}/callback" for t in sorted(PUBLISH_TARGETS)}}}


@app.put("/api/settings")
def put_settings(body: dict, request: Request, aid: str = Depends(account)):
    from zoneinfo import ZoneInfo

    acc = read_account(aid)
    keys = acc.setdefault("keys", {})
    for k, v in (body.get("keys") or {}).items():
        if k not in EDITABLE_KEYS:
            continue
        if v is None:
            keys.pop(k, None)
        elif str(v).strip() and "•" not in str(v):
            keys[k] = str(v).strip()
    tz = body.get("timezone")
    if tz:
        try:
            ZoneInfo(tz)
        except Exception:  # noqa: BLE001
            raise HTTPException(400, f"Unknown timezone: {tz}") from None
        acc["timezone"] = tz
    if "youtube_audited" in body:
        acc["youtube_audited"] = bool(body["youtube_audited"])
    if "keep_days" in body:
        from . import housekeeping

        try:
            kd = int(body["keep_days"])
        except (TypeError, ValueError):
            kd = -1
        if kd not in housekeeping.KEEP_CHOICES:
            raise HTTPException(400, "Unknown number of days")
        acc["keep_days"] = kd
    write_account(aid, acc)
    return get_settings(request, aid)


@app.get("/api/system")
def system(aid: str = Depends(account)):
    s = Settings.load(aid)
    try:
        import edge_tts  # noqa: F401

        edge = True
    except ImportError:
        edge = False
    du = shutil.disk_usage(data_root())
    checks = [
        {"name": "FFmpeg (video editor)", "ok": bool(shutil.which("ffmpeg")), "required": True},
        {"name": "AI voice (edge-tts)", "ok": edge, "required": True},
        {"name": "AI writer key (Gemini or Groq)", "ok": bool(s.gemini_api_key or s.groq_api_key), "required": True},
        {"name": "Stock footage key (Pexels or Pixabay)", "ok": bool(s.pexels_api_key or s.pixabay_api_key), "required": True},
        {"name": "Motion graphics (HyperFrames)", "ok": motion.available(), "required": False,
         "note": "" if motion.available() else f"{motion.status()}; videos use the simpler built-in graphics"},
        {"name": "Your-voice timing (faster-whisper)", "ok": whisper_available(), "required": False},
        {"name": "Backup voice (espeak-ng)", "ok": bool(shutil.which("espeak-ng")), "required": False},
    ]
    return {"checks": checks, "disk": {"free_gb": round(du.free / 1e9, 1), "total_gb": round(du.total / 1e9, 1)},
            "worker": _worker_info(aid), "version": __version__}


@app.post("/api/system/test-ai")
def test_ai(aid: str = Depends(account)):
    from .llm import Offline, get_llm

    try:
        llm = get_llm(Settings.load(aid))
        if isinstance(llm, Offline):
            return {"ok": False, "message": "No AI key saved yet."}
        reply = llm.complete("Reply with exactly the word: ready", temperature=0)
        return {"ok": "ready" in reply.lower(), "message": f"{llm.name} answered: {reply.strip()[:60]}"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "message": str(e)[:300]}


@app.get("/api/storage")
def storage(aid: str = Depends(account)):
    from . import housekeeping

    return housekeeping.usage(aid)


@app.post("/api/storage/clean")
def storage_clean(aid: str = Depends(account)):
    """Clean up now: edit pieces, posted videos past the keep time, rejected videos, the stock cache."""
    from . import housekeeping

    r = housekeeping.run(busy=worker.current)
    return {**housekeeping.usage(aid), "freed_mb": r["freed_mb"], "cleaned": len(r["cleaned"])}


@app.post("/api/system/test-picture")
def test_picture(aid: str = Depends(account)):
    """Make one small test picture with the chosen picture services and say which one worked."""
    import base64 as b64
    from io import BytesIO

    from . import imagegen

    s = Settings.load(aid)
    order = imagegen.providers(s)
    if not order:
        return {"ok": False, "message": "AI pictures are off, or the chosen service has no key."}
    tried = []
    words = imagegen.word_engines(s)
    for name in words + [p for p in order if p not in ("gemini", "cloudflare")] + (["cloudflare"] if "cloudflare" in order else []):
        try:
            if name in words:
                img = imagegen.draw(s, name, "A YouTube thumbnail, 16:9: a shiny gold coin on a dark blue table, dramatic "
                                    "light. Write the words \"GOLD TEST\" very big in white bold letters on the left. "
                                    "No other text, no logos.", (640, 360))
                ok, problems = imagegen.check_words(s, img, "GOLD TEST")
                name = f"{name} ({'words checked: OK' if ok else 'words check: ' + problems})"
            else:
                img, _ = imagegen.generate(s, "a shiny gold coin on a dark blue table, dramatic light, no text",
                                           (640, 360), skip=tuple(p for p in order if p != name))
            buf = BytesIO()
            img.save(buf, "JPEG", quality=85)
            note = f" ({'; '.join(tried)})" if tried else ""
            return {"ok": True, "provider": name, "message": f"{name} made a picture{note}.",
                    "image": "data:image/jpeg;base64," + b64.b64encode(buf.getvalue()).decode()}
        except Exception as e:  # noqa: BLE001
            tried.append(f"{name}: {str(e)[:180]}")
    return {"ok": False, "message": " | ".join(tried)[:600]}


# ------------------------------------------------------------------ publishing
def _base_url(request: Request) -> str:
    return str(request.base_url).rstrip("/")


def _publish_keys(aid: str) -> dict:
    s = Settings.load(aid)
    return {"youtube": bool(s.google_client_id and s.google_client_secret),
            "instagram": bool(s.instagram_app_id and s.instagram_app_secret)}


def _no_active_publish(d: Path):
    if any(j["status"] == "running" for j in publish.list_jobs(d)):
        raise HTTPException(409, "It is uploading right now")


def _state(aid: str, provider: str, cid: str) -> str:
    exp, nonce = int(time.time()) + 900, secrets.token_hex(6)
    msg = f"{aid}.{provider}.{cid}.{exp}.{nonce}"
    return msg + "." + hmac.new(_secret(), b"oauth|" + msg.encode(), hashlib.sha256).hexdigest()[:32]


def _read_state(state: str) -> tuple[str, str, str] | None:
    try:
        aid, provider, cid, exp, nonce, mac = state.split(".")
        msg = f"{aid}.{provider}.{cid}.{exp}.{nonce}"
        good = hmac.new(_secret(), b"oauth|" + msg.encode(), hashlib.sha256).hexdigest()[:32]
        return (aid, provider, cid) if hmac.compare_digest(good, mac) and int(exp) > time.time() else None
    except ValueError:
        return None


@app.get("/api/connect/{provider}/start")
def connect_start(provider: str, channel: str, request: Request, aid: str = Depends(account)):
    from . import instagram, youtube

    if provider not in PUBLISH_TARGETS:
        raise HTTPException(404)
    try:
        store.get_channel(aid, channel)
    except (KeyError, ValueError):
        raise HTTPException(404, "Channel not found") from None
    s = Settings.load(aid)
    redirect = f"{_base_url(request)}/api/connect/{provider}/callback"
    state = _state(aid, provider, channel)
    if provider == "youtube":
        if not (s.google_client_id and s.google_client_secret):
            raise HTTPException(400, "Add your Google client ID and secret in Settings first")
        return {"url": youtube.auth_url(s.google_client_id, redirect, state)}
    if not (s.instagram_app_id and s.instagram_app_secret):
        raise HTTPException(400, "Add your Instagram app ID and secret in Settings first")
    if publish.public_base_problem(_base_url(request)):
        raise HTTPException(400, publish.public_base_problem(_base_url(request)))
    return {"url": instagram.auth_url(s.instagram_app_id, redirect, state)}


@app.get("/api/connect/{provider}/callback")
def connect_callback(provider: str, request: Request, state: str = "", code: str = "", error: str = "",
                     error_description: str = "", error_reason: str = ""):
    from urllib.parse import quote

    from . import instagram, youtube

    parsed = _read_state(state)
    aid = _session_account(request.cookies.get(COOKIE))
    if provider not in PUBLISH_TARGETS or not parsed or parsed[1] != provider or parsed[0] != aid:
        return RedirectResponse("/#/channels?connect_error=" + quote("The sign-in link expired. Try Connect again."), 303)
    cid = parsed[2]
    back = f"/#/channels/{quote(cid)}"
    if error or not code:
        msg = error_description or error_reason or error or "Cancelled"
        return RedirectResponse(f"{back}?connect_error=" + quote(msg[:200]), 303)
    s = Settings.load(aid)
    redirect = f"{_base_url(request)}/api/connect/{provider}/callback"
    try:
        if provider == "youtube":
            conn = youtube.exchange_code(s.google_client_id, s.google_client_secret, redirect, code)
        else:
            conn = instagram.exchange_code(s.instagram_app_id, s.instagram_app_secret, redirect, code)
    except (youtube.YouTubeError, instagram.InstagramError) as e:
        return RedirectResponse(f"{back}?connect_error=" + quote(str(e)[:300]), 303)
    except Exception as e:  # noqa: BLE001
        log.exception("Connecting %s failed", provider)
        return RedirectResponse(f"{back}?connect_error=" + quote(f"Could not connect: {e}"[:300]), 303)
    publish.save_connection(aid, cid, provider, conn)
    return RedirectResponse(f"{back}?connected={provider}", 303)


@app.delete("/api/connect/{provider}")
def disconnect(provider: str, channel: str, aid: str = Depends(account)):
    from . import youtube

    if provider not in PUBLISH_TARGETS:
        raise HTTPException(404)
    conn = publish.connections(aid, channel).get(provider)
    if conn and provider == "youtube":
        youtube.revoke(conn)
    publish.save_connection(aid, channel, provider, None)
    return publish.connection_summary(aid, channel)


def _local_to_utc(local: str, tz: str) -> str:
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    dt = datetime.fromisoformat(local)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(tz))
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _publish_view(aid: str, channel: str, d: Path) -> dict:
    data = store.read_project(d)
    return {"jobs": publish.list_jobs(d), "items": publish.items(data), "connections": publish.connection_summary(aid, channel),
            "keys": _publish_keys(aid), "audited": publish.youtube_audited(aid), "timezone": Settings.load(aid).timezone,
            "review": data.get("review"), "status": data.get("status"), "plan": _plan_of(aid, channel)}


def _plan_of(aid: str, channel: str) -> dict:
    try:
        ch = store.get_channel(aid, channel)
    except (KeyError, ValueError):
        return {}
    return {"days": ch.post_days, "time": ch.post_time, "shorts_per_day": ch.shorts_per_day, "short_times": ch.short_times}


class PublishRequest(BaseModel):
    jobs: list[dict]


@app.get("/api/projects/{channel}/{pid}/publish")
def publish_state(channel: str, pid: str, aid: str = Depends(account)):
    return _publish_view(aid, channel, _dir(aid, channel, pid))


@app.post("/api/projects/{channel}/{pid}/publish")
def publish_add(channel: str, pid: str, body: PublishRequest, request: Request, aid: str = Depends(account)):
    d = _dir(aid, channel, pid)
    data = store.read_project(d)
    if data.get("status") != "ready":
        raise HTTPException(400, "The video is not finished yet")
    if data.get("review") != "approved":
        raise HTTPException(400, "Approve the video first")
    conns = publish.connection_summary(aid, channel)
    tz = Settings.load(aid).timezone
    reqs = []
    for j in body.jobs[:20]:
        if not conns.get(j.get("target"), {}).get("connected"):
            raise HTTPException(400, f"Connect {j.get('target')} on the channel page first")
        reqs.append({**j, "at": _local_to_utc(j["at"], tz) if j.get("at") else None})
    try:
        publish.add_jobs(d, reqs, _base_url(request))
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    worker.poke_publisher()
    return _publish_view(aid, channel, d)


@app.post("/api/projects/{channel}/{pid}/publish/{jid}/{action}")
def publish_action(channel: str, pid: str, jid: str, action: str, aid: str = Depends(account)):
    d = _dir(aid, channel, pid)
    if action == "cancel":
        ok = publish.cancel_job(d, jid)
    elif action == "retry":
        ok = publish.retry_job(d, jid)
        worker.poke_publisher()
    else:
        raise HTTPException(404)
    if not ok:
        raise HTTPException(400, "That can't be changed now")
    return _publish_view(aid, channel, d)


@app.post("/api/projects/{channel}/{pid}/stats")
def publish_stats(channel: str, pid: str, aid: str = Depends(account)):
    d = _dir(aid, channel, pid)
    try:
        publish.refresh_stats(aid, d)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Could not get numbers: {e}"[:300]) from None
    return _publish_view(aid, channel, d)


@app.get("/pub/{token}/{name}")
def public_media(token: str, name: str):
    """Temporary link that lets Instagram download a Short. No login; expires after a few hours."""
    got = publish.read_public_token(token)
    if not got or got[3] != name:
        raise HTTPException(404)
    aid, channel, pid, file = got
    if not (file == "video.mp4" or (file.startswith("short_") and file.endswith(".mp4"))):
        raise HTTPException(404)
    try:
        f = store.project_dir(aid, channel, pid) / file
    except (KeyError, ValueError):
        raise HTTPException(404) from None
    if not f.is_file():
        raise HTTPException(404)
    return FileResponse(f, media_type="video/mp4", headers={"Cache-Control": "no-store"})


@app.exception_handler(ValueError)
async def bad_value(_req: Request, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


# ------------------------------------------------------------------ web app
app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")


# ------------------------------------------------------------------ public pages (Google asks for these)
_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · by Nuria</title><link rel="icon" href="/assets/favicon.svg?v=4" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Geist:wght@400..700&family=Geist+Mono:wght@400..500&display=swap" rel="stylesheet">
<style>body{{font:16px/1.7 Geist,Inter,system-ui,sans-serif;max-width:720px;margin:56px auto;padding:0 22px;color:#17150f;background:#efede8;-webkit-font-smoothing:antialiased}}
h1,h2{{font-weight:620;letter-spacing:-.035em;line-height:1.12}}h1{{font-size:40px;margin:30px 0 18px}}h2{{font-size:22px;margin:38px 0 8px}}
a{{color:#17150f;text-decoration:underline;text-decoration-color:rgba(45,33,14,.25);text-underline-offset:3px}}a:hover{{text-decoration-color:#b8852c}}
.mark{{display:inline-flex;align-items:center;gap:10px;text-decoration:none;color:#17150f}}.mark img{{width:30px;height:30px;border-radius:8px}}
.mark i{{font:12px "Geist Mono",monospace;font-style:normal;color:#8a8479}}.mark b{{font-weight:620;font-size:19px;letter-spacing:-.035em}}
.yt{{display:flex;gap:14px;align-items:flex-start;padding:18px 20px;margin:28px 0;border:1px solid rgba(45,33,14,.1);border-radius:14px;background:#fff;box-shadow:0 1px 2px rgba(45,33,14,.06)}}
.yt-badge{{flex:none;width:44px;height:30px;border-radius:8px;background:#ff0000;color:#fff;display:grid;place-items:center;font-size:14px}}
footer{{margin-top:48px;padding-top:18px;border-top:1px solid rgba(45,33,14,.12);color:#8a8479;font-size:14px}}</style></head>
<body><a class="mark" href="/"><img src="/assets/favicon.svg?v=4" alt=""><span><i>by</i> <b>Nuria</b></span></a>{body}<footer><a href="/about">About</a> · <a href="/privacy">Privacy policy</a> · <a href="/terms">Terms</a></footer></body></html>"""

_ABOUT = """<h1>About</h1>
<p><b>by Nuria</b> (formerly TubePilot) is a private, self-hosted tool that helps one creator make videos for their own YouTube channel:
it writes scripts, records an AI voice-over, edits the video with stock footage, makes a thumbnail and Shorts,
and uploads them to the creator's own channel at the times the creator chooses.</p>
<p>It is not a public service. Only the owner of this server can sign in.</p>
<div class="yt"><span class="yt-badge">&#9654;</span><div><b>Works with YouTube</b><br>
Nuria uses <b>YouTube API Services</b> to upload the owner's videos to their own YouTube channel and to read that
channel's statistics. By using Nuria you agree to the <a href="https://www.youtube.com/t/terms">YouTube Terms of Service</a>.
Read our <a href="/privacy"><b>Privacy policy</b></a> and <a href="/terms"><b>Terms of service</b></a>, and the
<a href="https://policies.google.com/privacy">Google Privacy Policy</a>.</div></div>
<p><a href="/">Sign in</a></p>"""

_PRIVACY = """<h1>Privacy policy</h1>
<p>Last updated: 19 December 2026.</p>
<p><b>by Nuria</b> (formerly TubePilot), called Nuria below, is a private tool run by the owner of this website for their own YouTube channel.
<b>Nuria uses YouTube API Services.</b> By using Nuria you agree to be bound by the
<a href="https://www.youtube.com/t/terms">YouTube Terms of Service</a>, and Google's handling of your data is described in the
<a href="https://policies.google.com/privacy">Google Privacy Policy</a> (http://www.google.com/policies/privacy).</p>
<h2>What Google and YouTube data Nuria accesses</h2>
<p>When the owner connects a YouTube channel, Nuria asks Google for permission to:</p>
<ul><li><b>Upload videos</b> (youtube.upload) to the connected channel, with their title, description and thumbnail, when the
owner approves them or turns on automatic posting;</li>
<li><b>Read the channel's details and video statistics</b> (youtube.readonly), such as the channel name and the views, likes
and comment counts of its videos;</li>
<li><b>Read YouTube Analytics reports</b> (yt-analytics.readonly) for that channel, such as watch time and audience retention.</li></ul>
<p>Nuria also searches public YouTube videos in the owner's niche (titles and view counts) to suggest topics.</p>
<h2>How the data is used, stored and shared</h2>
<p>The data is used only to publish the owner's videos and to show the owner how their videos perform, so the tool can suggest
better topics. It is stored only on this server, in files readable only by the Nuria service. The access token is stored
the same way and is used only to make the requests listed above. The data is <b>never sold, never shared</b> with any other
person or company, and never used for advertising.</p>
<p>Nuria's use and transfer of information received from Google APIs adheres to the
<a href="https://developers.google.com/terms/api-services-user-data-policy">Google API Services User Data Policy</a>,
including the Limited Use requirements.</p>
<h2>Other services</h2>
<p>Video scripts and thumbnail picture descriptions may be sent to AI services (such as Google Gemini, Groq, Cloudflare or
Pollinations) to write text and make pictures. No YouTube or Google account data is sent to them.</p>
<h2>Cookies and device information</h2>
<p>Nuria places one cookie in the browser: a sign-in session cookie, so the owner stays signed in. It is not used for
tracking or advertising, and no other information is stored on or collected from the user's device. Nuria does not use
any third-party cookies or analytics.</p>
<h2>Revoking access and deleting data</h2>
<p>Access can be revoked at any time: in Nuria (Channels &rarr; Disconnect), or on the Google security settings page at
<a href="https://security.google.com/settings/security/permissions">security.google.com/settings/security/permissions</a>.
Disconnecting deletes the stored access token at once.</p>
<p>YouTube data stored by Nuria (statistics and analytics reports) is deleted when the channel or the account is deleted
from Nuria. On request, all stored YouTube data is deleted within 7 days. Nuria refreshes stored statistics at least
every 30 days and does not keep YouTube data it can no longer refresh: if access is revoked, the stored YouTube data is
deleted within 30 days.</p>
<h2>Contact</h2>
<p>Questions or deletion requests: use the support email shown on the Google sign-in screen for this app.</p>"""

_TERMS = """<h1>Terms of service</h1>
<p>Last updated: 19 December 2026.</p>
<h2>About by Nuria</h2>
<p><b>by Nuria</b> (formerly TubePilot), called Nuria below, is a private, self-hosted tool that its owner uses to make videos and publish them to their own YouTube channel.
It is not offered to the public.</p>
<h2>YouTube</h2>
<p>Nuria uses YouTube API Services. By using Nuria you agree to be bound by the
<a href="https://www.youtube.com/t/terms">YouTube Terms of Service</a>. How Google handles data is described in the
<a href="https://policies.google.com/privacy">Google Privacy Policy</a>. How Nuria handles data is described in our
<a href="/privacy">Privacy policy</a>.</p>
<h2>Use</h2>
<p>Nuria may only be used to publish content the user has the right to publish, in line with YouTube's Community
Guidelines and policies. It is not used to post comments, change other channels, or collect anyone else's data.</p>
<h2>Revoking access</h2>
<p>You can stop Nuria's access to YouTube at any time in Nuria (Disconnect) or at
<a href="https://security.google.com/settings/security/permissions">security.google.com/settings/security/permissions</a>.</p>
<h2>No warranty</h2>
<p>The tool is provided as is, without any warranty.</p>"""


@app.get("/about", include_in_schema=False)
def about_page():
    return HTMLResponse(_PAGE.format(title="About", body=_ABOUT))


@app.get("/privacy", include_in_schema=False)
def privacy_page():
    return HTMLResponse(_PAGE.format(title="Privacy policy", body=_PRIVACY))


@app.get("/terms", include_in_schema=False)
def terms_page():
    return HTMLResponse(_PAGE.format(title="Terms", body=_TERMS))


# install as a phone/desktop app ("Add to Home screen"): the manifest and a service worker that only
# passes requests through (nothing is cached, so the app always shows live data)
_SW = """self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", () => {});
"""


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(WEB / "assets" / "manifest.webmanifest", media_type="application/manifest+json",
                        headers={"Cache-Control": "no-cache"})


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    return Response(_SW, media_type="text/javascript", headers={"Cache-Control": "no-cache"})


_page: dict = {}


def _index_html() -> str:
    """The page, with the app's script and style addressed by version, so a browser never keeps an old copy
    of them after an update."""
    files = [WEB / "index.html", WEB / "assets" / "app.js", WEB / "assets" / "app.css"]
    key = tuple((f.stat().st_mtime_ns, f.stat().st_size) for f in files)
    if _page.get("key") != key:
        import hashlib

        tag = hashlib.sha1(repr(key).encode()).hexdigest()[:10]
        html = files[0].read_text(encoding="utf-8")
        for name in ("app.js", "app.css"):
            html = html.replace(f'/assets/{name}"', f'/assets/{name}?v={tag}"')
        _page.update(key=key, html=html)
    return _page["html"]


@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str):
    if full_path.startswith(("api/", "media/", "pub/")):
        raise HTTPException(404)
    return HTMLResponse(_index_html(), headers={"Cache-Control": "no-cache"})
