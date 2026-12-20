"""YouTube: connect a channel (OAuth) and upload videos, Shorts and thumbnails.

Uses plain HTTPS calls (no Google library). The account owner creates a free Google Cloud
"OAuth client" once and pastes its ID and secret in Settings (see docs/CONNECT-ACCOUNTS.md).

Note: Google locks uploads from new API projects to *private* until the project passes
YouTube's free API audit. Nuria uploads as private until Settings says the audit passed.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path
from urllib.parse import urlencode

import requests

log = logging.getLogger(__name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD_API = "https://www.googleapis.com/upload/youtube/v3"
SCOPES = ("https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly "
          "https://www.googleapis.com/auth/yt-analytics.readonly")
CHUNK = 8 * 1024 * 1024  # must be a multiple of 256 KB
EDUCATION = "27"


class YouTubeError(Exception):
    pass


def _err(r: requests.Response) -> str:
    try:
        e = r.json().get("error", {})
        if isinstance(e, dict):
            reason = (e.get("errors") or [{}])[0].get("reason", "")
            return f"{e.get('message', r.text[:200])}{f' ({reason})' if reason else ''}"
        return f"{e}: {r.json().get('error_description', '')}"
    except ValueError:
        return f"HTTP {r.status_code}: {r.text[:200]}"


# ------------------------------------------------------------------ connect
def auth_url(client_id: str, redirect_uri: str, state: str) -> str:
    return AUTH_URL + "?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true", "state": state,
    })


def exchange_code(client_id: str, client_secret: str, redirect_uri: str, code: str) -> dict:
    r = requests.post(TOKEN_URL, data={"code": code, "client_id": client_id, "client_secret": client_secret,
                                       "redirect_uri": redirect_uri, "grant_type": "authorization_code"}, timeout=30)
    if r.status_code != 200:
        raise YouTubeError(f"Google refused the sign-in: {_err(r)}")
    tok = r.json()
    if not tok.get("refresh_token"):
        raise YouTubeError("Google did not give a long-term permission. Remove this app (it is listed under the name you gave "
                           "it in Google Cloud) at myaccount.google.com/permissions and connect again.")
    conn = {"refresh_token": tok["refresh_token"], "access_token": tok["access_token"],
            "expires_at": time.time() + int(tok.get("expires_in", 3600)) - 60,
            "connected_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    conn.update(channel_info(conn["access_token"]))
    return conn


def channel_info(access_token: str) -> dict:
    r = requests.get(f"{API}/channels", params={"part": "snippet", "mine": "true"},
                     headers={"Authorization": f"Bearer {access_token}"}, timeout=30)
    if r.status_code != 200:
        raise YouTubeError(f"Could not read your channel: {_err(r)}")
    items = r.json().get("items") or []
    if not items:
        raise YouTubeError("This Google account has no YouTube channel yet. Create one on youtube.com first.")
    return {"channel_id": items[0]["id"], "channel_title": items[0]["snippet"]["title"]}


def access_token(conn: dict, client_id: str, client_secret: str) -> str:
    """A valid access token; refreshes it (and updates conn in place) when it has expired."""
    if conn.get("access_token") and conn.get("expires_at", 0) > time.time():
        return conn["access_token"]
    r = requests.post(TOKEN_URL, data={"client_id": client_id, "client_secret": client_secret,
                                       "refresh_token": conn["refresh_token"], "grant_type": "refresh_token"}, timeout=30)
    if r.status_code != 200:
        if "invalid_grant" in r.text:
            raise YouTubeError("YouTube permission expired or was removed. Connect YouTube again on the channel page. "
                               "(If this happens every 7 days, set the Google app to 'In production'.)")
        raise YouTubeError(f"Could not refresh YouTube access: {_err(r)}")
    tok = r.json()
    conn["access_token"] = tok["access_token"]
    conn["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
    return conn["access_token"]


def revoke(conn: dict):
    try:
        requests.post(REVOKE_URL, params={"token": conn.get("refresh_token", "")}, timeout=15)
    except requests.RequestException:
        pass


# ------------------------------------------------------------------ upload
def _clean(text: str, limit: int) -> str:
    text = (text or "").replace("<", "‹").replace(">", "›")  # YouTube rejects < and >
    return text[:limit]


def _tags(tags: list[str]) -> list[str]:
    out, total = [], 0
    for t in tags or []:
        t = _clean(t.replace(",", " ").strip(), 100)
        cost = len(t) + (2 if " " in t else 0) + 1
        if t and total + cost <= 480:
            out.append(t)
            total += cost
    return out


def upload(token: str, video: Path, title: str, description: str, tags: list[str], privacy: str = "private",
           publish_at: str | None = None, language: str = "en", synthetic: bool = True, progress=None,
           for_kids: bool = False) -> str:
    """Upload a video with a resumable upload. Returns the YouTube video id. `for_kids` marks it "made for kids"
    (required by law for videos aimed at children)."""
    status = {"privacyStatus": "private" if publish_at else privacy, "selfDeclaredMadeForKids": bool(for_kids),
              "containsSyntheticMedia": synthetic, "embeddable": True}
    if publish_at:
        status["publishAt"] = publish_at
    meta = {"snippet": {"title": _clean(title, 100) or "Untitled", "description": _clean(description, 4900),
                        "tags": _tags(tags), "categoryId": EDUCATION, "defaultLanguage": language,
                        "defaultAudioLanguage": language}, "status": status}
    size = video.stat().st_size
    auth = {"Authorization": f"Bearer {token}"}
    r = requests.post(f"{UPLOAD_API}/videos", params={"uploadType": "resumable", "part": "snippet,status"}, json=meta,
                      headers={**auth, "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)}, timeout=60)
    if r.status_code != 200 or "Location" not in r.headers:
        raise YouTubeError(f"YouTube refused the upload: {_err(r)}")
    url = r.headers["Location"]
    start, failures = 0, 0
    with open(video, "rb") as f:
        while start < size:
            f.seek(start)
            chunk = f.read(CHUNK)
            end = start + len(chunk) - 1
            try:
                r = requests.put(url, data=chunk, headers={**auth, "Content-Range": f"bytes {start}-{end}/{size}"}, timeout=300)
            except requests.RequestException as e:
                r, err = None, str(e)
            if r is not None and r.status_code in (200, 201):
                if progress:
                    progress(1.0)
                return r.json()["id"]
            if r is not None and r.status_code == 308:
                rng = r.headers.get("Range")  # "bytes=0-12345"
                start = int(rng.split("-")[1]) + 1 if rng else 0
                failures = 0
                if progress:
                    progress(start / size)
                continue
            if r is not None and r.status_code < 500 and r.status_code != 429:
                raise YouTubeError(f"Upload failed: {_err(r)}")
            failures += 1
            if failures > 6:
                raise YouTubeError(f"Upload kept failing: {err if r is None else _err(r)}")
            time.sleep(min(60, 2 ** failures))
            start = _resume_point(url, auth, size)
    raise YouTubeError("Upload ended without an answer from YouTube")


def _resume_point(url: str, auth: dict, size: int) -> int:
    try:
        r = requests.put(url, headers={**auth, "Content-Range": f"bytes */{size}"}, timeout=60)
        if r.status_code == 308 and r.headers.get("Range"):
            return int(r.headers["Range"].split("-")[1]) + 1
    except requests.RequestException:
        pass
    return 0


def set_thumbnail(token: str, video_id: str, image: Path) -> str | None:
    """Returns None on success, or a short reason (custom thumbnails need a phone-verified channel)."""
    r = requests.post(f"{UPLOAD_API}/thumbnails/set", params={"videoId": video_id}, data=image.read_bytes(),
                      headers={"Authorization": f"Bearer {token}", "Content-Type": "image/jpeg"}, timeout=120)
    return None if r.status_code == 200 else _err(r)


def stats(token: str, ids: list[str]) -> dict[str, dict]:
    if not ids:
        return {}
    r = requests.get(f"{API}/videos", params={"part": "statistics,status", "id": ",".join(ids[:50])},
                     headers={"Authorization": f"Bearer {token}"}, timeout=30)
    if r.status_code != 200:
        raise YouTubeError(_err(r))
    out = {}
    for it in r.json().get("items", []):
        s = it.get("statistics", {})
        out[it["id"]] = {"views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                         "comments": int(s.get("commentCount", 0)), "privacy": it.get("status", {}).get("privacyStatus")}
    return out


def privacy_of(token: str, video_id: str) -> str | None:
    """What YouTube actually set (it can keep a video private whatever was asked: channel restrictions, or an
    API project that still needs its audit). None when it cannot be read."""
    try:
        r = requests.get(f"{API}/videos", params={"part": "status", "id": video_id},
                         headers={"Authorization": f"Bearer {token}"}, timeout=30)
        items = r.json().get("items", []) if r.status_code == 200 else []
        return items[0].get("status", {}).get("privacyStatus") if items else None
    except (requests.RequestException, ValueError):
        return None


def watch_url(video_id: str, short: bool = False) -> str:
    return f"https://youtube.com/shorts/{video_id}" if short else f"https://youtu.be/{video_id}"
