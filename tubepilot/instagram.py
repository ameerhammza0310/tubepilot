"""Instagram: connect a Professional (Creator or Business) account and post Shorts as Reels.

Uses the "Instagram API with Instagram Login" (no Facebook Page needed). The account owner
creates a free Meta app once and pastes its Instagram app ID and secret in Settings
(see docs/CONNECT-ACCOUNTS.md).

Instagram downloads the video itself from a web address, so TubePilot gives it a private,
temporary link to the file on this server (see server.py: /pub/...).
"""
from __future__ import annotations

import time
from urllib.parse import urlencode

import requests

AUTH_URL = "https://www.instagram.com/oauth/authorize"
TOKEN_URL = "https://api.instagram.com/oauth/access_token"
GRAPH = "https://graph.instagram.com"
SCOPES = "instagram_business_basic,instagram_business_content_publish"
CAPTION_MAX = 2200


class InstagramError(Exception):
    pass


def _err(r: requests.Response) -> str:
    try:
        j = r.json()
        e = j.get("error", j)
        if isinstance(e, dict):
            msg = e.get("error_user_msg") or e.get("message") or e.get("error_message") or r.text[:200]
            code = e.get("code")
            return f"{msg} (code {code})" if code else str(msg)
        return str(e)[:200]
    except ValueError:
        return f"HTTP {r.status_code}: {r.text[:200]}"


# ------------------------------------------------------------------ connect
def auth_url(app_id: str, redirect_uri: str, state: str) -> str:
    return AUTH_URL + "?" + urlencode({"client_id": app_id, "redirect_uri": redirect_uri, "response_type": "code",
                                       "scope": SCOPES, "state": state, "enable_fb_login": "0", "force_reauth": "true"})


def exchange_code(app_id: str, app_secret: str, redirect_uri: str, code: str) -> dict:
    code = code.split("#")[0]  # Instagram appends "#_" to the code
    r = requests.post(TOKEN_URL, data={"client_id": app_id, "client_secret": app_secret, "grant_type": "authorization_code",
                                       "redirect_uri": redirect_uri, "code": code}, timeout=30)
    if r.status_code != 200:
        raise InstagramError(f"Instagram refused the sign-in: {_err(r)}")
    j = r.json()
    short = (j.get("data") or [j])[0]
    # Swap the 1-hour token for a 60-day one.
    r = requests.get(f"{GRAPH}/access_token", params={"grant_type": "ig_exchange_token", "client_secret": app_secret,
                                                      "access_token": short["access_token"]}, timeout=30)
    if r.status_code != 200:
        raise InstagramError(f"Could not get long-term Instagram access: {_err(r)}")
    long = r.json()
    conn = {"access_token": long["access_token"], "expires_at": time.time() + int(long.get("expires_in", 5_184_000)),
            "refreshed_at": time.time(), "connected_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    conn.update(profile(conn["access_token"]))
    return conn


def profile(token: str) -> dict:
    r = requests.get(f"{GRAPH}/me", params={"fields": "user_id,username,account_type", "access_token": token}, timeout=30)
    if r.status_code != 200:
        raise InstagramError(f"Could not read your Instagram profile: {_err(r)}")
    j = r.json()
    if j.get("account_type") == "PERSONAL":
        raise InstagramError("This is a personal Instagram account. Switch it to Professional (Creator or Business) first.")
    return {"user_id": str(j.get("user_id") or j.get("id")), "username": j.get("username", "")}


def ensure_fresh(conn: dict) -> bool:
    """Long-lived tokens last 60 days; renew when under 20 days are left. Returns True if conn changed."""
    if time.time() > conn.get("expires_at", 0):
        raise InstagramError("Instagram permission expired. Connect Instagram again on the channel page.")
    if conn["expires_at"] - time.time() > 20 * 86400 or time.time() - conn.get("refreshed_at", 0) < 86400:
        return False
    r = requests.get(f"{GRAPH}/refresh_access_token", params={"grant_type": "ig_refresh_token",
                                                              "access_token": conn["access_token"]}, timeout=30)
    if r.status_code != 200:
        return False  # still valid for a while; try again tomorrow
    j = r.json()
    conn.update(access_token=j["access_token"], expires_at=time.time() + int(j.get("expires_in", 5_184_000)),
                refreshed_at=time.time())
    return True


# ------------------------------------------------------------------ publish
def caption(title: str, description: str, hashtags: list[str]) -> str:
    first = (description or "").strip().split("\n\n")[0]
    tags = " ".join("#" + "".join(ch for ch in t if ch.isalnum()) for t in hashtags if t.strip())[:300]
    text = "\n\n".join(x for x in (title.strip(), first, tags) if x)
    return text[:CAPTION_MAX]


def publish_reel(conn: dict, video_url: str, text: str, cover_url: str | None = None, wait: float = 900,
                 poll: float = 10, progress=None) -> dict:
    """Create a Reel container from a public video URL, wait for Instagram to process it, publish it."""
    token, uid = conn["access_token"], conn["user_id"]
    params = {"media_type": "REELS", "video_url": video_url, "caption": text, "share_to_feed": "true", "access_token": token}
    if cover_url:
        params["cover_url"] = cover_url
    r = requests.post(f"{GRAPH}/{uid}/media", data=params, timeout=60)
    if r.status_code != 200:
        raise InstagramError(f"Instagram refused the Reel: {_err(r)}")
    container = r.json()["id"]
    deadline = time.time() + wait
    while True:
        r = requests.get(f"{GRAPH}/{container}", params={"fields": "status_code,status", "access_token": token}, timeout=30)
        st = r.json().get("status_code") if r.status_code == 200 else None
        if st == "FINISHED":
            break
        if st in ("ERROR", "EXPIRED"):
            raise InstagramError(f"Instagram could not process the video: {r.json().get('status', st)}")
        if time.time() > deadline:
            raise InstagramError("Instagram took too long to process the video")
        if progress:
            progress(0.5)
        time.sleep(poll)
    r = requests.post(f"{GRAPH}/{uid}/media_publish", data={"creation_id": container, "access_token": token}, timeout=60)
    if r.status_code != 200:
        raise InstagramError(f"Instagram did not publish the Reel: {_err(r)}")
    media_id = r.json()["id"]
    link = ""
    r = requests.get(f"{GRAPH}/{media_id}", params={"fields": "permalink", "access_token": token}, timeout=30)
    if r.status_code == 200:
        link = r.json().get("permalink", "")
    return {"id": media_id, "url": link}


def stats(conn: dict, media_ids: list[str]) -> dict[str, dict]:
    out = {}
    for mid in media_ids[:30]:
        r = requests.get(f"{GRAPH}/{mid}", params={"fields": "like_count,comments_count", "access_token": conn["access_token"]},
                         timeout=30)
        if r.status_code != 200:
            continue
        j = r.json()
        item = {"likes": j.get("like_count", 0), "comments": j.get("comments_count", 0)}
        r = requests.get(f"{GRAPH}/{mid}/insights", params={"metric": "views", "access_token": conn["access_token"]}, timeout=30)
        if r.status_code == 200:
            for m in r.json().get("data", []):
                if m.get("name") == "views":
                    item["views"] = (m.get("values") or [{}])[0].get("value", m.get("total_value", {}).get("value", 0))
        out[mid] = item
    return out
