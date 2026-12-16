"""The dashboard: a small web server (FastAPI) + the background render worker.

Run:  python -m tubepilot serve            (then open http://SERVER:8000)
The first visit asks you to create a password. Everything else needs that login.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import shutil
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, store
from .config import (
    EDITABLE_KEYS, OWNER, Settings, account_exists, data_root, list_accounts, migrate_legacy_layout,
    read_account, read_system, write_account, write_system,
)
from .human_voice import AUDIO_EXT, input_dir, missing_scenes, whisper_available, write_teleprompter
from .pipeline import Project, new_project
from .script import VideoScript
from .worker import Worker, enqueue, reset_render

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


app = FastAPI(title="TubePilot", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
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
    return {
        "id": p.get("id"), "channel": p.get("channel"), "topic": p.get("topic"), "title": p.get("title") or p.get("topic"),
        "status": p.get("status"), "detail": p.get("detail", ""), "review": p.get("review", "pending"),
        "created_at": p.get("created_at"), "updated_at": p.get("updated_at"), "duration": p.get("duration"),
        "voice_mode": p.get("voice_mode", "ai"), "shorts": len(out.get("shorts", [])),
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
    make_shorts: bool = True
    idea_id: str | None = None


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
    topic = body.topic.strip()
    if len(topic) < 4:
        raise HTTPException(400, "Write a topic first")
    try:
        ch = store.get_channel(aid, body.channel)
    except (KeyError, ValueError):
        raise HTTPException(404, "Channel not found") from None
    if body.voice_mode not in (None, "ai", "human"):
        raise HTTPException(400, "voice_mode must be ai or human")
    p = new_project(Settings.load(aid), ch, topic[:200], body.voice_mode)
    if body.idea_id:
        store.update_idea(aid, ch.id, body.idea_id, status="used", project=p.data["id"])
    enqueue(p.dir, body.make_shorts)
    worker.poke()
    return _summary(p.data)


@app.get("/api/projects/{channel}/{pid}")
def get_project(channel: str, pid: str, aid: str = Depends(account)):
    d = _dir(aid, channel, pid)
    data = store.read_project(d)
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
        "thumbnail": base + out["thumbnail"] + f"?v={v}" if out.get("thumbnail") else None,
        "shorts": [{**s, "url": base + s["file"] + f"?v={v}"} for s in out.get("shorts", [])],
    }
    return {"project": data, "summary": _summary(data), "script": script, "voice": voice, "media": media,
            "full_take": any((input_dir(d) / f"full{e}").exists() for e in AUDIO_EXT)}


@app.patch("/api/projects/{channel}/{pid}")
def patch_project(channel: str, pid: str, body: ProjectPatch, aid: str = Depends(account)):
    pr = Project(_dir(aid, channel, pid))
    if body.review is not None and body.review not in ("pending", "approved", "rejected"):
        raise HTTPException(400, "bad review value")
    for k, val in body.model_dump(exclude_none=True).items():
        pr.data[k] = [t.strip() for t in val if t.strip()][:30] if k == "tags" else val
    pr.save()
    return _summary(pr.data)


@app.post("/api/projects/{channel}/{pid}/render")
def rerender(channel: str, pid: str, fresh: bool = False, aid: str = Depends(account)):
    """Continue (after recording voice / after a failure) or, with fresh=true, re-edit from scratch."""
    d = _dir(aid, channel, pid)
    data = store.read_project(d)
    if worker.is_current(aid, channel, pid):
        raise HTTPException(409, "It is rendering right now")
    if data.get("voice_mode") == "human" and (d / "script.json").exists():
        n = len(__import__("json").loads((d / "script.json").read_text(encoding="utf-8"))["scenes"])
        if missing_scenes(d, n):
            raise HTTPException(400, "Record every scene first")
    if fresh:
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
    _dir(aid, channel, pid)
    store.delete_project(aid, channel, pid)
    return {"ok": True}


@app.get("/media/{channel}/{pid}/{path:path}")
def media(channel: str, pid: str, path: str, aid: str = Depends(account)):
    d = _dir(aid, channel, pid)
    parts = Path(path).parts
    allowed = (len(parts) == 1 and (parts[0] in ("video.mp4", "thumbnail.jpg", "teleprompter.txt") or (parts[0].startswith("short_") and parts[0].endswith(".mp4")))) or (
        len(parts) == 2 and parts[0] == "voice_in" and store.SAFE.match(parts[1])
    )
    f = (d / path).resolve()
    if not allowed or not f.is_file() or d.resolve() not in f.parents:
        raise HTTPException(404, "Not found")
    return FileResponse(f, headers={"Cache-Control": "private, max-age=3600"})


# ------------------------------------------------------------------ channels
@app.get("/api/channels")
def channels(aid: str = Depends(account)):
    from .styles import STYLES

    return {"channels": [c.to_dict() for c in store.list_channels(aid)], "styles": list(STYLES)}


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
    try:
        new = generate_ideas(ch, get_llm(Settings.load(aid)), existing)
    except LLMError as e:
        raise HTTPException(502, f"The AI could not answer: {e}") from None
    return {"ideas": store.add_ideas(aid, cid, new), "added": len(new)}


@app.delete("/api/ideas/{cid}/{iid}")
def remove_idea(cid: str, iid: str, aid: str = Depends(account)):
    return {"ideas": store.delete_idea(aid, cid, iid)}


# ------------------------------------------------------------------ settings + system
def _mask(v: str) -> str:
    return "" if not v else ("•" * 6 + v[-4:] if len(v) > 8 else "•" * len(v))


@app.get("/api/settings")
def get_settings(aid: str = Depends(account)):
    s = Settings.load(aid)
    values = {
        "GEMINI_API_KEY": s.gemini_api_key, "GROQ_API_KEY": s.groq_api_key, "PEXELS_API_KEY": s.pexels_api_key,
        "PIXABAY_API_KEY": s.pixabay_api_key, "YOUTUBE_API_KEY": s.youtube_api_key,
        "LLM_PROVIDER": s.llm_provider, "GEMINI_MODEL": s.gemini_model, "GROQ_MODEL": s.groq_model,
    }
    secret = lambda k: k.endswith("_KEY")  # noqa: E731
    acc = read_account(aid)
    return {"keys": {k: {"set": bool(v), "value": _mask(v) if secret(k) else v} for k, v in values.items()},
            "timezone": s.timezone, "account": {"id": aid, "name": acc.get("name", aid)}}


@app.put("/api/settings")
def put_settings(body: dict, aid: str = Depends(account)):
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
    write_account(aid, acc)
    return get_settings(aid)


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


@app.exception_handler(ValueError)
async def bad_value(_req: Request, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


# ------------------------------------------------------------------ web app
app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str):
    if full_path.startswith(("api/", "media/")):
        raise HTTPException(404)
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})
