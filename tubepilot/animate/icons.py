"""Line drawings for the animations: 5,600+ Tabler Icons (MIT licence, see assets/anim/NOTICE.md) plus a
few of our own, found by plain words ("gold", "bank", "inflation").

Every icon is drawn on a 24 x 24 grid with round strokes, which is exactly what a pen can draw stroke by
stroke on a whiteboard, or what the motion engine draws on and fills.
"""
from __future__ import annotations

import gzip
import json
import re
from functools import lru_cache
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "anim"

# Our own drawings for things Tabler has no picture of (same 24 x 24 grid, stroke-only).
CUSTOM = {
    "gold-bars": ["M3 19l2 -5h6l2 5z", "M11 19l2 -5h6l2 5z", "M7 14l2 -5h6l2 5z", "M8 11.5h3", "M12 16.5h3"],
    "scroll": ["M7 4h11a2 2 0 0 1 2 2v1h-4", "M16 7v11a2 2 0 0 1 -2 2h-9a2 2 0 0 1 -2 -2v-1h9v1a2 2 0 0 0 2 2",
               "M7 4a2 2 0 0 0 -2 2v11", "M9 9h5", "M9 12h5"],
    "debt-chain": ["M8 12a3 3 0 1 1 0 -6h3", "M16 12a3 3 0 1 1 0 6h-3", "M9 15h6", "M9 9l6 0", "M5 20l3 -3", "M19 4l-3 3"],
    "price-up": ["M4 7h6a2 2 0 0 1 2 2v9a2 2 0 0 1 -2 2h-6", "M4 7v13", "M7 11v5", "M15 14l4 -4l4 4", "M19 10v10"],
}

# Plain words the script uses -> the best icon for them.
SYNONYMS = {
    "money": "cash-banknote", "cash": "cash-banknote", "banknote": "cash-banknote", "bill": "cash-banknote",
    "dollar": "currency-dollar", "dollars": "currency-dollar", "euro": "currency-euro", "pound": "currency-pound",
    "rupee": "currency-rupee", "yen": "currency-yen", "bitcoin": "currency-bitcoin", "crypto": "currency-bitcoin",
    "coin": "coin", "coins": "coins", "gold": "gold-bars", "silver": "coins", "bank": "building-bank",
    "central bank": "building-bank", "government": "building-bank", "state": "building-bank", "tax": "receipt-tax",
    "taxes": "receipt-tax", "debt": "debt-chain", "loan": "file-dollar", "interest": "percentage", "percent": "percentage",
    "inflation": "price-up", "prices": "price-up", "price": "tag", "savings": "pig-money", "save": "pig-money",
    "wallet": "wallet", "card": "credit-card", "credit": "credit-card", "shop": "building-store", "store": "building-store",
    "market": "building-store", "factory": "building-factory", "company": "building-skyscraper", "business": "briefcase",
    "job": "briefcase", "work": "briefcase", "salary": "cash-banknote", "wage": "cash-banknote", "wages": "cash-banknote",
    "house": "home", "home": "home", "rent": "home-dollar", "people": "users", "person": "user", "worker": "user",
    "family": "users", "world": "world", "country": "flag", "nation": "flag", "time": "clock", "year": "calendar",
    "history": "hourglass", "idea": "bulb", "think": "brain", "law": "gavel", "rule": "gavel", "trust": "shield-check",
    "safe": "shield-check", "risk": "alert-triangle", "danger": "alert-triangle", "war": "swords", "king": "crown",
    "empire": "crown", "trade": "arrows-exchange", "exchange": "arrows-exchange", "barter": "arrows-exchange",
    "growth": "trending-up", "rise": "trending-up", "up": "trending-up", "fall": "trending-down", "crash": "trending-down",
    "down": "trending-down", "chart": "chart-line", "stock": "chart-candle", "stocks": "chart-candle", "food": "bread",
    "bread": "bread", "grain": "wheat", "wheat": "wheat", "farm": "plant", "oil": "barrel", "fuel": "gas-station",
    "gas": "gas-station", "car": "car", "ship": "ship", "plane": "plane", "truck": "truck", "paper": "scroll",
    "contract": "contract", "print": "printer", "printing": "printer", "computer": "device-laptop", "phone": "device-mobile",
    "lock": "lock", "key": "key", "target": "target", "goal": "target", "win": "trophy", "rich": "diamond",
    "wealth": "diamond", "poor": "mood-sad", "happy": "mood-happy", "question": "question-mark", "why": "question-mark",
    "energy": "bolt", "power": "bolt", "fire": "flame", "growth plant": "seedling", "school": "school", "book": "book",
    "news": "news", "scale": "scale", "balance": "scale", "fair": "scale", "gift": "gift", "box": "package",
    "goods": "package", "product": "package", "cart": "shopping-cart", "buy": "shopping-cart", "spend": "shopping-cart",
    "farmer": "plant", "farmers": "plant", "smartphone": "device-mobile", "vote": "checkbox", "election": "checkbox",
    "doctor": "stethoscope", "health": "heartbeat", "city": "building-skyscraper", "town": "building-community",
    "merchant": "building-store", "salt": "salt", "cow": "milk", "animal": "paw", "water": "droplet",
    "calculator": "calculator", "math": "calculator", "check": "circle-check", "yes": "circle-check", "no": "circle-x",
    "forex": "arrows-exchange", "currencies": "coins", "currency": "coins", "investor": "user-dollar", "investors": "users",
    "trader": "user-dollar", "traders": "users", "broker": "building-bank", "profit": "trending-up", "profits": "trending-up",
    "loss": "trending-down", "losses": "trending-down", "invest": "chart-line", "investing": "chart-line",
    "investment": "chart-line", "portfolio": "briefcase", "share": "chart-candle", "shares": "chart-candle",
    "ethereum": "currency-ethereum", "blockchain": "link", "mining": "pick", "miners": "pick", "fees": "receipt",
    "fee": "receipt", "dividend": "moneybag", "dividends": "moneybag", "budget": "report-money", "income": "moneybag",
    "pie": "chart-pie", "robot": "robot", "computers": "device-laptop", "alarm": "alarm",
    "bomb": "bomb", "dead": "skull", "customers": "users", "customer": "user", "everyone": "users-group",
    "millions": "users-group", "billions": "users-group", "population": "users-group", "crowd": "users-group",
    "wrong": "circle-x", "receipt": "receipt", "vault": "vault", "treasure": "treasure-chest", "rocket": "rocket",
}

AVOID = re.compile(r"(^brand-|-off$|^letter-|^number-|-filled$|^square-|^circle-letter|^hexagon-|^badge-|^dots)")


@lru_cache(maxsize=1)
def _index() -> dict:
    data = json.loads(gzip.decompress((ASSETS / "icons.json.gz").read_bytes()))
    for name, paths in CUSTOM.items():
        data[name] = {"o": paths, "t": [], "c": "custom"}
    return data


def exists(name: str) -> bool:
    return name in _index()


def paths(name: str) -> list[str]:
    item = _index().get(name)
    return list(item["o"]) if item else []


STOP = set("a an and are as at be by for from has have in is it its of on or that the their this to was were with "
           "what when why how who all any more most much many not no nothing some very just".split())


def _words(text: str) -> list[str]:
    ws = [w for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP]
    out = []
    for w in ws:
        if len(w) > 3 and w.endswith("ies"):
            w = w[:-3] + "y"
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


@lru_cache(maxsize=4096)
def find(query: str) -> str:
    """The best icon for a word or short phrase, or '' when nothing fits well."""
    q = (query or "").strip().lower()
    if not q:
        return ""
    idx = _index()
    slug = re.sub(r"[^a-z0-9]+", "-", q).strip("-")
    if slug in idx:
        return slug
    if q in SYNONYMS:
        return SYNONYMS[q]
    words = _words(q)
    raw = [w for w in re.findall(r"[a-z]+", q) if w not in STOP]
    for w, one in list(zip(raw, words))[::-1]:  # the last noun is usually the thing ("paper money" -> money)
        if w in SYNONYMS:
            return SYNONYMS[w]
        if one in SYNONYMS:
            return SYNONYMS[one]
    best, best_score = "", 0.0
    for name, item in idx.items():
        if AVOID.search(name):
            continue
        parts = name.split("-")
        tags = set(item.get("t", []))
        score = 0.0
        for w in words:
            if w in parts:
                score += 3 if parts[0] == w else 2
            elif w in tags:
                score += 1.2
        if score <= 0:
            continue
        score -= 0.35 * (len(parts) - 1)  # prefer the plain version of an icon
        if score > best_score:
            best, best_score = name, score
    return best if best_score >= 1.5 else ""


def vocabulary() -> list[str]:
    """Icon names offered to the AI director (it may also write plain words)."""
    names = sorted(set(SYNONYMS.values()) | set(CUSTOM))
    return [n for n in names if n in _index()]
