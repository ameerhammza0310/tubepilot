"""Free stock footage: Pexels and Pixabay (both free for commercial use, no attribution required).

If no key is set or nothing is found, a generated background is used so rendering never stops.
"""
from __future__ import annotations

import hashlib
import logging
import random
from dataclasses import asdict, dataclass
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter

from .config import Settings, hex_to_rgb

log = logging.getLogger(__name__)


@dataclass
class Asset:
    path: str
    kind: str  # "video" | "image"
    source: str  # pexels | pixabay | generated
    source_id: str
    page_url: str = ""
    author: str = ""

    def to_dict(self):
        return asdict(self)


class StockLibrary:
    def __init__(self, settings: Settings, cache_dir: Path, orientation: str = "landscape"):
        self.s = settings
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.orientation = orientation  # landscape | portrait
        self.used: set[str] = set()
        self.session = requests.Session()

    # ------------------------------------------------------------ public
    def find(self, query: str, count: int = 1, accent: str = "#6d1f2c") -> list[Asset]:
        found: list[Asset] = []
        for provider in (self._pexels_videos, self._pixabay_videos, self._pexels_photos, self._pixabay_photos):
            if len(found) >= count:
                break
            try:
                for cand in provider(query):
                    key = f"{cand['source']}:{cand['id']}"
                    if key in self.used:
                        continue
                    asset = self._download(cand)
                    if asset:
                        self.used.add(key)
                        found.append(asset)
                    if len(found) >= count:
                        break
            except requests.RequestException as e:
                log.warning("Stock search failed (%s): %s", provider.__name__, e)
        while len(found) < count:
            found.append(self._generated(query, accent, len(found)))
        return found

    # ------------------------------------------------------------ providers
    def _pexels_videos(self, query):
        if not self.s.pexels_api_key:
            return []
        r = self.session.get(
            "https://api.pexels.com/videos/search",
            params={"query": query, "per_page": 15, "orientation": self.orientation, "size": "medium"},
            headers={"Authorization": self.s.pexels_api_key},
            timeout=30,
        )
        r.raise_for_status()
        out = []
        for v in r.json().get("videos", []):
            if v.get("duration", 0) < 4:
                continue
            f = self._best_file(
                [{"url": x["link"], "w": x.get("width") or 0, "h": x.get("height") or 0} for x in v.get("video_files", []) if x.get("file_type") == "video/mp4"]
            )
            if f:
                out.append({"source": "pexels", "id": str(v["id"]), "url": f["url"], "kind": "video", "page": v.get("url", ""), "author": (v.get("user") or {}).get("name", "")})
        return out

    def _pixabay_videos(self, query):
        if not self.s.pixabay_api_key:
            return []
        r = self.session.get(
            "https://pixabay.com/api/videos/",
            params={"key": self.s.pixabay_api_key, "q": query[:100], "per_page": 15, "safesearch": "true"},
            timeout=30,
        )
        r.raise_for_status()
        out = []
        for v in r.json().get("hits", []):
            if v.get("duration", 5) < 4:
                continue
            files = [{"url": x["url"], "w": x.get("width") or 0, "h": x.get("height") or 0} for x in (v.get("videos") or {}).values() if x.get("url")]
            f = self._best_file(files)
            if f:
                out.append({"source": "pixabay", "id": str(v["id"]), "url": f["url"], "kind": "video", "page": v.get("pageURL", ""), "author": v.get("user", "")})
        return out

    def _pexels_photos(self, query):
        if not self.s.pexels_api_key:
            return []
        r = self.session.get(
            "https://api.pexels.com/v1/search",
            params={"query": query, "per_page": 10, "orientation": self.orientation},
            headers={"Authorization": self.s.pexels_api_key},
            timeout=30,
        )
        r.raise_for_status()
        return [
            {"source": "pexels", "id": f"p{p['id']}", "url": p["src"]["large2x"], "kind": "image", "page": p.get("url", ""), "author": p.get("photographer", "")}
            for p in r.json().get("photos", [])
        ]

    def _pixabay_photos(self, query):
        if not self.s.pixabay_api_key:
            return []
        r = self.session.get(
            "https://pixabay.com/api/",
            params={"key": self.s.pixabay_api_key, "q": query[:100], "image_type": "photo", "per_page": 10, "safesearch": "true",
                    "orientation": "vertical" if self.orientation == "portrait" else "horizontal"},
            timeout=30,
        )
        r.raise_for_status()
        return [
            {"source": "pixabay", "id": f"p{p['id']}", "url": p["largeImageURL"], "kind": "image", "page": p.get("pageURL", ""), "author": p.get("user", "")}
            for p in r.json().get("hits", []) if p.get("largeImageURL")
        ]

    # ------------------------------------------------------------ helpers
    def _best_file(self, files):
        """Smallest file that is still at least 1080p in the short side (or the biggest available)."""
        portrait = self.orientation == "portrait"
        files = [f for f in files if f["w"] and f["h"] and ((f["h"] > f["w"]) == portrait or f["w"] == f["h"])] or files
        if not files:
            return None
        short = lambda f: min(f["w"], f["h"])  # noqa: E731
        good = [f for f in files if short(f) >= 1080 and short(f) <= 1440]
        return min(good, key=short) if good else max(files, key=short)

    def _download(self, cand) -> Asset | None:
        ext = ".mp4" if cand["kind"] == "video" else ".jpg"
        path = self.cache_dir / f"{cand['source']}_{cand['id']}{ext}"
        if not path.exists():
            try:
                with self.session.get(cand["url"], stream=True, timeout=120) as r:
                    r.raise_for_status()
                    tmp = path.with_suffix(".part")
                    with open(tmp, "wb") as f:
                        for chunk in r.iter_content(1 << 20):
                            f.write(chunk)
                    tmp.rename(path)
            except requests.RequestException as e:
                log.warning("Download failed %s: %s", cand["url"], e)
                return None
        return Asset(str(path), cand["kind"], cand["source"], cand["id"], cand.get("page", ""), cand.get("author", ""))

    def _generated(self, query: str, accent: str, n: int) -> Asset:
        """A soft abstract gradient; used only when no stock footage is available."""
        w, h = (1920, 1080) if self.orientation == "landscape" else (1080, 1920)
        seed = int(hashlib.md5(f"{query}{n}".encode()).hexdigest()[:8], 16)
        rnd = random.Random(seed)
        base = hex_to_rgb(accent)
        img = Image.new("RGB", (w, h), (18, 14, 16))
        d = ImageDraw.Draw(img)
        for _ in range(6):
            r = rnd.randint(h // 4, h)
            x, y = rnd.randint(-r // 2, w), rnd.randint(-r // 2, h)
            mix = rnd.random()
            dark = (28, 24, 30)
            k = 0.15 + 0.3 * mix  # mostly dark, a hint of the accent colour
            col = tuple(int(d0 * (1 - k) + c * k) for d0, c in zip(dark, base))
            d.ellipse([x - r, y - r, x + r, y + r], fill=col)
        img = img.filter(ImageFilter.GaussianBlur(radius=w // 12))
        path = self.cache_dir / f"generated_{seed}_{self.orientation}.jpg"
        img.save(path, quality=92)
        return Asset(str(path), "image", "generated", str(seed))
