"""Doodle people and country maps for the whiteboard look.

People: 16 Open Peeps characters by Pablo Stanley (CC0), each kept as its drawing plus the pen strokes that
draw it (traced once, offline, from the drawing's lines). Maps: every country's outline from Natural Earth
(public domain). Both are free for any use, monetised channels included; see assets/anim/NOTICE.md.
"""
from __future__ import annotations

import gzip
import json
import re
from functools import lru_cache

from .icons import ASSETS

MOODS = ("explain", "idea", "doubt", "calm", "worried", "shocked", "happy", "tired", "angry", "confused", "proud",
         "scared", "excited", "determined", "sad")

# words in the narration that show how someone feels
MOOD_WORDS = {
    "worried": "worried worry worries anxious anxiety nervous stress stressed afraid fear fears panic",
    "scared": "scared scary terrified panic panicked frightened",
    "shocked": "shocked shock shocking surprised surprise unbelievable",
    "happy": "happy glad joy enjoy enjoys smile rich wealthy lucky win wins winning celebrate",
    "excited": "excited exciting love loves dream dreams greedy greed hype",
    "angry": "angry anger furious annoyed hate hates unfair outraged rage",
    "sad": "sad poor poverty lose loses losing lost broke regret retirement retired",
    "tired": "tired exhausted struggle struggles struggling burnout overworked",
    "confused": "confused confusing confusion unsure wonder wondering puzzled",
    "doubt": "doubt doubts doubtful skeptical sceptical suspicious scam scams distrust",
    "idea": "idea ideas realise realize realised realized secret trick tip hack solution",
    "proud": "proud confident success successful smart wise",
    "calm": "calm relax relaxed peace comfortable safe safety",
    "determined": "decide decided determined discipline goal goals",
}
_MOOD_OF = {w: m for m, words in MOOD_WORDS.items() for w in words.split()}


@lru_cache(maxsize=1)
def people() -> dict:
    data = json.loads(gzip.decompress((ASSETS / "people.json.gz").read_bytes()))
    return {p["id"]: p for p in data["people"]}


def person_for(mood: str, seed: int = 0) -> dict:
    """A character for a mood (several moods have more than one, picked by seed)."""
    mood = (mood or "").lower().strip()
    cast = [p for p in people().values() if mood in p["moods"]] or [people()["explain"]]
    return cast[seed % len(cast)]


def clean_mood(v) -> str:
    v = re.sub(r"[^a-z]", "", str(v or "").lower())
    if v in MOODS:
        return v
    return _MOOD_OF.get(v, "explain")


def mood_in(text: str) -> str:
    """The feeling a sentence talks about, or ""."""
    for w in re.findall(r"[a-z]+", (text or "").lower()):
        if w in _MOOD_OF:
            return _MOOD_OF[w]
    return ""


@lru_cache(maxsize=1)
def countries() -> dict:
    """Every name a country goes by (lower case) -> the country."""
    data = json.loads(gzip.decompress((ASSETS / "countries.json.gz").read_bytes()))
    out = {}
    for c in data["countries"]:  # most populous first, so a shared name goes to the bigger country
        for k in c["keys"]:
            out.setdefault(k, c)
    return out


@lru_cache(maxsize=1)
def _by_code() -> dict:
    return {c["a3"]: c for c in countries().values()}


def by_code(a3: str) -> dict | None:
    """A country by its three-letter code (CHL)."""
    return _by_code().get((a3 or "").upper())


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9.\- ]", " ", (s or "").lower())).strip()


def find_country(name: str) -> dict | None:
    n = _norm(name)
    if not n:
        return None
    table = countries()
    if n in table:
        return table[n]
    n2 = re.sub(r"^the ", "", n)
    if n2 in table:
        return table[n2]
    if n2.endswith("'s") and n2[:-2] in table:
        return table[n2[:-2]]
    return None


_NAMES = {"georgia", "jordan", "chad"}  # also a person's name or a US state: left to the AI director
_THINGS = {"china", "turkey", "chile", "guinea", "niger", "jersey"}  # also a thing: only a capital mid-sentence counts
SHORT = {"USA": "USA", "GBR": "UK", "ARE": "UAE", "COD": "DR Congo", "CAF": "Central African Rep.", "BIH": "Bosnia",
         "DOM": "Dominican Rep.", "PRK": "North Korea", "KOR": "South Korea"}


def display(c: dict) -> str:
    return SHORT.get(c["a3"], c["name"])


def countries_in(text: str, limit: int = 3) -> list[tuple[str, dict]]:
    """Countries named in a sentence, in the order they are said: (the words used, country). Careful on
    purpose: only names written like names count ("Japan", "the United States", "USA"), never "us" or "can"."""
    text = text or ""
    found_words = list(re.finditer(r"[A-Za-z][A-Za-z.'\-]*", text))
    words = [m.group(0) for m in found_words]
    first = {k for k, m in enumerate(found_words) if not text[:m.start()].strip() or text[:m.start()].rstrip()[-1] in ".?!:\"\u201c"}
    found, seen, i = [], set(), 0
    while i < len(words) and len(found) < limit:
        hit = None
        for n in (4, 3, 2, 1):
            if i + n > len(words):
                continue
            ws = [w.rstrip(".") for w in words[i:i + n]]
            ws[-1] = re.sub(r"'s$", "", ws[-1])
            if not any(w[0].isupper() for w in ws):
                continue
            low = _norm(" ".join(ws))
            if n == 1:
                w = ws[0]
                if len(w) <= 3 and not w.isupper():
                    continue  # short words only as capitals: USA, UK, UAE (never "Can" or "And")
                if low in _NAMES or (low in _THINGS and i in first):
                    continue
            c = countries().get(low)
            if c:
                hit = (" ".join(ws), c, n)
                break
        if hit:
            if hit[1]["a3"] not in seen:
                seen.add(hit[1]["a3"])
                found.append((hit[0], hit[1]))
            i += hit[2]
        else:
            i += 1
    return found
