"""AI images for thumbnails, from free services.

Providers, tried in this order when IMAGE_PROVIDER is "auto":
  - gemini:       Google Gemini image models ("Nano Banana"), with the Gemini key you already use for writing.
                  Best quality, and it can draw the thumbnail words itself. Google may not give a free image
                  allowance on every key; when it refuses, Nuria says so and moves on to the next service.
  - cloudflare:   Cloudflare Workers AI, FLUX.1 schnell. Free daily allowance (10,000 "neurons" a day,
                  about 100 pictures, or a few thumbnails with words). Needs a free Cloudflare account ID + API token.
  - pollinations: Pollinations.ai. Works without any key ("best effort": slower, one image at a time;
                  it stamps a small logo at the bottom, which Nuria cuts off by asking for a taller picture);
                  a free key from enter.pollinations.ai removes the logo and makes it steadier.
If every provider fails, the thumbnail falls back to the best frame of the video.
"""
from __future__ import annotations

import base64
import logging
import random
import re
import time
from io import BytesIO
from urllib.parse import quote

import requests
from PIL import Image

from .config import Settings

log = logging.getLogger(__name__)

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_PAUSE = 6 * 3600  # after "no image allowance on this key", skip Gemini for this long
CF_MODEL = "@cf/black-forest-labs/flux-1-schnell"  # pictures without words (cheap)
# Whole thumbnails, words included (free daily Cloudflare allowance: 10,000 "neurons"):
CF_LUCID = "@cf/leonardo/lucid-origin"  # Leonardo Lucid Origin: "renders text with accuracy"; ~2,700 neurons at 1024x576
CF_KLEIN = "@cf/black-forest-labs/flux-2-klein-9b"  # FLUX.2 klein 9B: good text, native 1280x720, ~1,400 neurons
POLLINATIONS_KEYLESS = "https://image.pollinations.ai/prompt/"
POLLINATIONS_KEYED = "https://gen.pollinations.ai/image/"
TIMEOUT = 150


class ImageGenError(Exception):
    pass


class NoAllowance(ImageGenError):
    """The key works but Google gives it no image allowance (needs a paid plan)."""


class UsedUp(ImageGenError):
    """Today's free pictures are used up (Cloudflare gives a new allowance every day at 00:00 UTC)."""


class Busy(ImageGenError):
    """The service is busy or rate limiting us for a moment. The allowance is not used up."""


_gemini_models: dict[str, tuple[float, list[str]]] = {}  # key -> (when, image models best first)
_gemini_paused: dict[str, tuple[float, str]] = {}  # key -> (until, why)


def gemini_ready(s: Settings) -> bool:
    if not s.gemini_api_key:
        return False
    until, _ = _gemini_paused.get(s.gemini_api_key, (0, ""))
    return time.time() >= until


def gemini_pause_reason(s: Settings) -> str:
    until, why = _gemini_paused.get(s.gemini_api_key or "", (0, ""))
    return why if time.time() < until else ""


def providers(s: Settings) -> list[str]:
    choice = (s.image_provider or "auto").lower()
    if choice == "off":
        return []
    cf_ready = bool(s.cloudflare_account_id and s.cloudflare_api_token)
    if choice == "gemini":
        return ["gemini"] if s.gemini_api_key else []
    if choice == "cloudflare":
        return ["cloudflare"] if cf_ready else []
    if choice == "pollinations":
        return ["pollinations"]
    # keyless Pollinations now gives small (768 px), messy pictures: a clean video frame is better than that,
    # so on auto it is only used with a Pollinations key
    return ((["gemini"] if gemini_ready(s) else []) + (["cloudflare"] if cf_ready else []) +
            (["pollinations"] if s.pollinations_api_key else []))


def word_engines(s: Settings) -> list[str]:
    """Services that can draw a whole thumbnail with readable words, best first."""
    order = providers(s)
    out = ["gemini"] if "gemini" in order else []
    if "cloudflare" in order:
        out += ["cf-lucid", "cf-klein"]
    return out


def can_draw_words(s: Settings) -> bool:
    return bool(word_engines(s))


def _cf_message(r: requests.Response) -> str:
    try:
        errs = r.json().get("errors") or []
        return "; ".join(str(e.get("message", e)) for e in errs) or r.text[:200]
    except ValueError:
        return r.text[:200]


def _cf_error(r: requests.Response) -> ImageGenError:
    msg = _cf_message(r)
    low = msg.lower()
    # both of these arrive as HTTP 429: only the first one means today's pictures are gone
    if "daily free allocation" in low or "neurons" in low and "limit" in low:
        return UsedUp("Cloudflare: today's free allowance is used up (it resets every day)")
    if r.status_code == 429:
        return Busy(f"Cloudflare is busy: {msg}")
    return ImageGenError(f"Cloudflare: {msg} (HTTP {r.status_code})")


def _cf_image(r: requests.Response) -> Image.Image:
    if r.status_code != 200:
        raise _cf_error(r)
    if r.headers.get("content-type", "").startswith("image/"):
        return Image.open(BytesIO(r.content)).convert("RGB")
    img = (r.json().get("result") or {}).get("image")
    if not img:
        raise ImageGenError("Cloudflare returned no image")
    return Image.open(BytesIO(base64.b64decode(img))).convert("RGB")


def _cf_url(s: Settings, model: str) -> str:
    return f"https://api.cloudflare.com/client/v4/accounts/{s.cloudflare_account_id}/ai/run/{model}"


def _cf_run(s: Settings, model: str, fields: dict, form: bool = False) -> Image.Image:
    """One picture from a Cloudflare Workers AI model.

    Cloudflare checks the fields strictly, and a model's list of fields can change (FLUX.1 schnell stopped taking
    "seed"): a field it refuses ("Additional or unevaluated properties '/seed' at '/' not allowed") is left out
    and the picture asked for again, so one refused extra never stops the pictures."""
    fields, auth = dict(fields), {"Authorization": f"Bearer {s.cloudflare_api_token}"}
    busy = 0
    for _ in range(7):
        if form:
            r = requests.post(_cf_url(s, model), headers=auth, timeout=TIMEOUT,
                              files={k: (None, str(v)) for k, v in fields.items()})
        else:
            r = requests.post(_cf_url(s, model), headers=auth, json=fields, timeout=TIMEOUT)
        if r.status_code == 400:
            msg = _cf_message(r)
            refused = []
            if "properties" in msg.lower():
                refused = [k for k in re.findall(r"'/(\w+)'", msg) if k in fields and k != "prompt"]
            if refused:
                log.info("Cloudflare %s does not take %s; asking again without", model, refused)
                for k in refused:
                    fields.pop(k)
                continue
        if r.status_code == 429 and busy < 3 and isinstance(_cf_error(r), Busy):
            busy += 1
            time.sleep(20 * busy)
            continue
        break
    return _cf_image(r)


def draw(s: Settings, engine: str, prompt: str, size: tuple[int, int] = (1280, 720), seed: int | None = None) -> Image.Image:
    """A whole thumbnail (words included) from one engine of word_engines(), fitted to `size`."""
    seed = seed if seed is not None else random.randint(1, 2**31 - 1)
    if engine == "gemini":
        img = gemini_image(s, prompt)
    elif engine == "cf-lucid":
        img = _cf_run(s, CF_LUCID, {"prompt": prompt[:2500], "width": 1024, "height": 576, "steps": 16,
                                    "guidance": 4.5, "seed": seed})
    elif engine == "cf-klein":
        img = _cf_run(s, CF_KLEIN, {"prompt": prompt[:2500], "width": 1280, "height": 720, "seed": seed}, form=True)
    else:
        raise ImageGenError(f"unknown engine {engine}")
    return cover(img, size)


def check_words(s: Settings, img: Image.Image, words: str) -> tuple[bool, str]:
    """Gemini (free text model, it can see pictures) checks the words are spelled exactly and the thumbnail is clean.

    Returns (ok, problems). Without a Gemini key, or when the check itself fails, the picture is accepted."""
    if not s.gemini_api_key:
        return True, "not checked (no Gemini key)"
    try:
        from .llm import Gemini

        model = s.gemini_model if s.gemini_model not in ("", "auto") else Gemini(s.gemini_api_key).model
        buf = BytesIO()
        img.convert("RGB").resize((768, 432)).save(buf, "JPEG", quality=88)
        ask = (f"This is a YouTube thumbnail. Its words must read exactly: \"{words}\" (capital letters do not matter).\n"
               "Check it strictly. text_ok = every one of those words is there, spelled exactly right, readable, and there "
               "are no other words, letters or numbers anywhere (no garbled or fake letters). clean = it looks professional "
               "and clear (no logos, watermarks, borders, duplicated or melted words, broken faces or hands).\n"
               'Reply with JSON only: {"text_ok": true/false, "clean": true/false, "problems": "short"}' if words else
               "This is a YouTube thumbnail that must contain NO words. text_ok = there are no letters, words or numbers "
               "anywhere. clean = it looks professional (no logos, watermarks, borders, broken faces or hands).\n"
               'Reply with JSON only: {"text_ok": true/false, "clean": true/false, "problems": "short"}')
        body = {"contents": [{"role": "user", "parts": [
                    {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}},
                    {"text": ask}]}],
                "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}}
        r = requests.post(f"{GEMINI_BASE}/models/{model}:generateContent", params={"key": s.gemini_api_key}, json=body, timeout=90)
        if r.status_code != 200:
            return True, f"not checked (Gemini HTTP {r.status_code})"
        import json as _json

        txt = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"] if not p.get("thought"))
        v = _json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
        ok = bool(v.get("text_ok")) and bool(v.get("clean"))
        return ok, str(v.get("problems", ""))[:200]
    except Exception as e:  # noqa: BLE001 - never block a thumbnail because the checker failed
        log.warning("Thumbnail check failed: %s", e)
        return True, "not checked"


def _gemini_image_models(key: str) -> list[str]:
    hit = _gemini_models.get(key)
    if hit and time.time() - hit[0] < 24 * 3600:
        return hit[1]
    r = requests.get(f"{GEMINI_BASE}/models", params={"key": key, "pageSize": 200}, timeout=30)
    if r.status_code != 200:
        if "api key not valid" in r.text.lower() or r.status_code in (401, 403):
            raise ImageGenError("Gemini: the key is not valid (check the Gemini key in Settings)")
        raise ImageGenError(f"Gemini: cannot list models (HTTP {r.status_code})")
    names = [m["name"].split("/", 1)[1] for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    names = [n for n in names if n.startswith("gemini") and "image" in n and "imagen" not in n]

    def score(n: str):
        ver = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
        return ("preview" not in n and "exp" not in n, "flash" in n, float(ver.group(1)) if ver else 0, -len(n))

    names.sort(key=score, reverse=True)
    if not names:
        raise ImageGenError("Gemini: this key has no image models")
    _gemini_models[key] = (time.time(), names)
    return names


def _no_allowance(r: requests.Response) -> bool:
    t = r.text.lower()
    if r.status_code == 429:
        return "limit: 0" in t or "free_tier" in t or "free tier" in t
    return r.status_code in (400, 403) and ("billing" in t or "paid" in t or "not available in your" in t)


def gemini_image(s: Settings, prompt: str, image: Image.Image | None = None) -> Image.Image:
    """One picture from Gemini. With `image`, Gemini edits that picture as the prompt says."""
    key = s.gemini_api_key
    if not key:
        raise ImageGenError("Gemini: no key")
    parts = [{"text": prompt[:6000]}]
    if image is not None:
        buf = BytesIO()
        image.convert("RGB").save(buf, "JPEG", quality=92)
        parts.append({"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}})
    last, refused = "", 0
    models = _gemini_image_models(key)
    for model in models[:3]:
        body = {"contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"], "imageConfig": {"aspectRatio": "16:9"}}}
        for attempt in range(3):
            r = requests.post(f"{GEMINI_BASE}/models/{model}:generateContent", params={"key": key}, json=body, timeout=TIMEOUT)
            if r.status_code == 400 and "imageconfig" in r.text.lower() and "imageConfig" in body["generationConfig"]:
                del body["generationConfig"]["imageConfig"]  # older models do not know it
                continue
            if r.status_code in (500, 502, 503, 504) or (r.status_code == 429 and not _no_allowance(r)):
                last = f"{model}: busy (HTTP {r.status_code})"
                time.sleep(10 * (attempt + 1))
                continue
            break
        if r.status_code == 200:
            data = r.json()
            for c in data.get("candidates") or []:
                for p in (c.get("content") or {}).get("parts") or []:
                    blob = p.get("inlineData") or p.get("inline_data")
                    if blob and str(blob.get("mimeType", blob.get("mime_type", ""))).startswith("image/"):
                        return Image.open(BytesIO(base64.b64decode(blob["data"]))).convert("RGB")
            why = ((data.get("candidates") or [{}])[0].get("finishReason") or
                   (data.get("promptFeedback") or {}).get("blockReason") or "no picture in the answer")
            last = f"{model}: {why}"
            continue
        if _no_allowance(r):
            refused += 1
            last = f"{model}: no free image allowance on this key"
            continue
        if r.status_code in (401, 403):
            raise ImageGenError(f"Gemini: the key was refused (HTTP {r.status_code})")
        last = f"{model}: HTTP {r.status_code} {r.text[:160]}"
    if refused and refused == min(3, len(models)):
        why = ("Google gives this Gemini key no free allowance for pictures (Gemini pictures need a paid plan "
               "on the key). Nuria uses the free services instead.")
        _gemini_paused[key] = (time.time() + GEMINI_PAUSE, why)
        raise NoAllowance(why)
    raise ImageGenError(f"Gemini: {last}")


def available(s: Settings) -> bool:
    return bool(providers(s))


def _cloudflare(s: Settings, prompt: str) -> Image.Image:
    # FLUX.1 schnell takes only "prompt" (at most 2,048 characters) and "steps" (at most 8); it draws 1024x1024.
    # About 96 neurons a picture at 8 steps: the free 10,000 a day make about 100 pictures.
    return _cf_run(s, CF_MODEL, {"prompt": prompt[:2000], "steps": 8})


LOGO_STRIP = 0.12  # Pollinations without a key stamps its logo along the bottom; ask taller and cut it off


def _pollinations(s: Settings, prompt: str, seed: int, size: tuple[int, int]) -> Image.Image:
    keyless = not s.pollinations_api_key
    h = round(size[1] * (1 + LOGO_STRIP)) if keyless else size[1]
    params = {"width": size[0], "height": h, "seed": seed, "nologo": "true", "private": "true", "model": "flux", "enhance": "false"}
    if s.pollinations_api_key:
        url, headers = POLLINATIONS_KEYED + quote(prompt[:1500], safe=""), {"Authorization": f"Bearer {s.pollinations_api_key}"}
    else:
        url, headers = POLLINATIONS_KEYLESS + quote(prompt[:1500], safe=""), {}
    last = ""
    for attempt in range(3):
        try:
            r = requests.get(url, params=params, headers=headers, timeout=TIMEOUT)
        except requests.RequestException as e:
            last = "could not reach Pollinations" if isinstance(e, requests.ConnectionError) else str(e)[:120]
        else:
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/"):
                img = Image.open(BytesIO(r.content)).convert("RGB")
                if keyless:  # keep the top part only: the logo sits in the bottom strip
                    img = img.crop((0, 0, img.width, round(img.height * (1 - LOGO_STRIP / (1 + LOGO_STRIP)) - 2)))
                return img
            last = f"HTTP {r.status_code} {r.text[:120]}"
            if r.status_code in (401, 402, 403):
                break
        time.sleep(16 * (attempt + 1))  # the free tier allows one request at a time, ~15 s apart
    raise ImageGenError(f"Pollinations: {last}")


def generate(s: Settings, prompt: str, size: tuple[int, int] = (1280, 720), seed: int | None = None,
             skip: tuple[str, ...] = ()) -> tuple[Image.Image, str]:
    """Returns (image cropped to `size`, provider name). Raises ImageGenError when every provider failed."""
    order = [p for p in providers(s) if p not in skip] or providers(s)
    if not order:
        raise ImageGenError("AI images are turned off, or the chosen service is missing its key")
    seed = seed if seed is not None else random.randint(1, 2**31 - 1)
    errors, used_up, only_allowance, busy = [], False, True, False
    for name in order:
        try:
            if name == "gemini":
                img = gemini_image(s, prompt)
            elif name == "cloudflare":
                img = _cloudflare(s, prompt)
            else:
                img = _pollinations(s, prompt, seed, size)
            return cover(img, size), name
        except (ImageGenError, requests.RequestException, OSError, ValueError) as e:
            log.warning("AI image from %s failed: %s", name, e)
            errors.append(str(e))
            used_up = used_up or isinstance(e, UsedUp)
            busy = busy or isinstance(e, Busy)
            only_allowance = only_allowance and isinstance(e, (UsedUp, NoAllowance))
    if used_up and only_allowance:  # nothing is broken: today's free pictures are simply gone
        raise UsedUp(" | ".join(errors))
    if busy:
        raise Busy(" | ".join(errors))
    raise ImageGenError(" | ".join(errors))


def cover(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Scale and centre-crop to exactly `size` (like CSS background-size: cover)."""
    w, h = img.size
    k = max(size[0] / w, size[1] / h)
    img = img.resize((max(size[0], round(w * k)), max(size[1], round(h * k))), Image.LANCZOS)
    x, y = (img.width - size[0]) // 2, (img.height - size[1]) // 2
    return img.crop((x, y, x + size[0], y + size[1]))
