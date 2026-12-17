"""AI images for thumbnails, from free services.

Providers, tried in this order when IMAGE_PROVIDER is "auto":
  - cloudflare:   Cloudflare Workers AI, FLUX.1 schnell. Free daily allowance (10,000 "neurons" a day,
                  plenty for a few thumbnails). Needs a free Cloudflare account ID + API token.
  - pollinations: Pollinations.ai. Works without any key ("best effort": slower, one image at a time;
                  it stamps a small logo at the bottom, which TubePilot cuts off by asking for a taller picture);
                  a free key from enter.pollinations.ai removes the logo and makes it steadier.
If every provider fails, the thumbnail falls back to the best frame of the video.
"""
from __future__ import annotations

import base64
import logging
import random
import time
from io import BytesIO
from urllib.parse import quote

import requests
from PIL import Image

from .config import Settings

log = logging.getLogger(__name__)

CF_MODEL = "@cf/black-forest-labs/flux-1-schnell"
POLLINATIONS_KEYLESS = "https://image.pollinations.ai/prompt/"
POLLINATIONS_KEYED = "https://gen.pollinations.ai/image/"
TIMEOUT = 150


class ImageGenError(Exception):
    pass


def providers(s: Settings) -> list[str]:
    choice = (s.image_provider or "auto").lower()
    if choice == "off":
        return []
    cf_ready = bool(s.cloudflare_account_id and s.cloudflare_api_token)
    if choice == "cloudflare":
        return ["cloudflare"] if cf_ready else []
    if choice == "pollinations":
        return ["pollinations"]
    return (["cloudflare"] if cf_ready else []) + ["pollinations"]


def available(s: Settings) -> bool:
    return bool(providers(s))


def _cloudflare(s: Settings, prompt: str, seed: int) -> Image.Image:
    url = f"https://api.cloudflare.com/client/v4/accounts/{s.cloudflare_account_id}/ai/run/{CF_MODEL}"
    r = requests.post(url, json={"prompt": prompt[:2000], "steps": 8, "seed": seed},
                      headers={"Authorization": f"Bearer {s.cloudflare_api_token}"}, timeout=TIMEOUT)
    if r.status_code != 200:
        try:
            errs = r.json().get("errors") or []
            msg = "; ".join(str(e.get("message", e)) for e in errs) or r.text[:200]
        except ValueError:
            msg = r.text[:200]
        raise ImageGenError(f"Cloudflare: {msg} (HTTP {r.status_code})")
    if r.headers.get("content-type", "").startswith("image/"):
        return Image.open(BytesIO(r.content)).convert("RGB")
    body = r.json()
    img = (body.get("result") or {}).get("image")
    if not img:
        raise ImageGenError("Cloudflare returned no image")
    return Image.open(BytesIO(base64.b64decode(img))).convert("RGB")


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
            last = str(e)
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


def generate(s: Settings, prompt: str, size: tuple[int, int] = (1280, 720), seed: int | None = None) -> tuple[Image.Image, str]:
    """Returns (image cropped to `size`, provider name). Raises ImageGenError when every provider failed."""
    order = providers(s)
    if not order:
        raise ImageGenError("AI images are turned off, or Cloudflare is chosen but its keys are missing")
    seed = seed if seed is not None else random.randint(1, 2**31 - 1)
    errors = []
    for name in order:
        try:
            img = _cloudflare(s, prompt, seed) if name == "cloudflare" else _pollinations(s, prompt, seed, size)
            return cover(img, size), name
        except (ImageGenError, requests.RequestException, OSError, ValueError) as e:
            log.warning("AI image from %s failed: %s", name, e)
            errors.append(str(e))
    raise ImageGenError(" | ".join(errors))


def cover(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Scale and centre-crop to exactly `size` (like CSS background-size: cover)."""
    w, h = img.size
    k = max(size[0] / w, size[1] / h)
    img = img.resize((max(size[0], round(w * k)), max(size[1], round(h * k))), Image.LANCZOS)
    x, y = (img.width - size[0]) // 2, (img.height - size[1]) // 2
    return img.crop((x, y, x + size[0], y + size[1]))
