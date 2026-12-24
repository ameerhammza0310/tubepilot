"""The director: turns the script into a storyboard, picture by picture, tied to the words of the voice.

Every scene is split into shots. Each shot has a shape (a number that lands, a process that flows, a
comparison...) and every part of it has an anchor: the words in the narration that name it. The
animation reveals that part on that word, and its sound plays on that frame, so the picture tells the
story with the voice instead of decorating it.

The AI writes the storyboard; when no AI is available a rule-based director does it from the script.
"""
from __future__ import annotations

import json
import logging
import re

from . import doodles, icons

log = logging.getLogger(__name__)

BASE_SHAPES = ("title", "number", "icons", "flow", "compare", "timeline", "bars", "trend", "myth", "quote", "cycle", "mindmap")
STORY_SHAPES = ("kinetic", "transfer", "multiply", "donut", "checklist", "waffle", "split", "circuit", "focus")  # motion graphics only
DOODLE_SHAPES = ("person", "map")  # whiteboard only
SHAPES = BASE_SHAPES + STORY_SHAPES + DOODLE_SHAPES
VERSION = 2  # bump when the director changes: storyboards made by an older one are planned again
LOOK_VERSION = {"whiteboard": 3, "motion": 1}  # a change for one look only (its storyboards alone are planned again)

GUIDE = """You are the director of an animated explainer video ({look}). For each scene below, plan the
pictures that tell the story while the voice speaks. The voice is the clock: every part appears on the word
that names it.

Shapes (pick the one that SHOWS the sentence; never a slide of text):
- title: {{"shape":"title","text":"max 6 words","key":"one word of text to highlight"}}  (chapter openers, big claims)
- number: {{"shape":"number","value":"$31 trillion","label":"max 5 words","icon":"...","at":"words"}}  (a number from the narration, made physical)
- icons: {{"shape":"icons","items":[{{"icon":"...","label":"max 3 words","at":"words"}}]}}  (1-3 things being named)
- flow: {{"shape":"flow","items":[{{"icon":"...","label":"...","at":"words"}}]}}  (2-4 steps, cause -> effect, A becomes B)
- compare: {{"shape":"compare","left":{{"icon":"...","label":"...","value":"optional","at":"words"}},"right":{{...}},"winner":"left|right|none"}}
- timeline: {{"shape":"timeline","items":[{{"year":"1971","label":"max 3 words","at":"words"}}]}}  (2-5 dates in order)
- bars: {{"shape":"bars","title":"max 5 words","items":[{{"label":"...","value":"40%","at":"words"}}]}}  (2-5 values compared)
- trend: {{"shape":"trend","title":"max 5 words","direction":"up|down","label":"end label","at":"words"}}  (something rising or falling over time)
- myth: {{"shape":"myth","wrong":"the wrong idea, max 6 words","right":"the truth, max 6 words","at_wrong":"words","at_right":"words"}}
- quote: {{"shape":"quote","text":"short quote from the narration","by":"who"}}
- cycle: {{"shape":"cycle","items":[{{"icon":"...","label":"...","at":"words"}}]}}  (3-4 steps that loop: a spiral, a vicious circle)
- mindmap: {{"shape":"mindmap","center":"max 3 words","items":[{{"icon":"...","label":"...","at":"words"}}]}}  (2-4 reasons, parts or effects of one idea)

Rules:
- Each scene gets 1-4 shots, a new shot about every 15-25 spoken words. Shot 1 of a scene starts with the scene.
  Every later shot has "from": 2-4 words copied EXACTLY from the narration where that shot begins.
- Every "at" is 1-3 words copied EXACTLY from that scene's narration: the words that name that part.
  Parts appear in the order they are spoken.
- Numbers, years and names only from the narration. Never invent data.
- Labels are short (max 3-5 words), in Roman letters (the same words and language as the captions), no full
  sentences, no full stops.
- icon: one of these names: {vocab}; or 1-2 plain words for any other object (e.g. "salt", "printing press").
- Vary the shapes: never the same shape 3 times in a row. Do not repeat the narration word for word on screen.
- A scene that opens a chapter starts with a "title" shot holding the chapter name.

Reply with JSON only: {{"scenes":[{{"scene":<number>,"shots":[...]}}]}}

SCENES:
{scenes}
"""

_BASE_LINES = GUIDE[GUIDE.index("- title:"):GUIDE.index("\n\nRules:")]

DOODLE_LINES = """
- person: {{"shape":"person","mood":"one of: {moods}","say":"optional speech bubble, max 6 words","bubble":"say|think","at":"words","say_at":"words"}}
  (a person feeling, thinking or saying something: the viewer, a saver, a worker, a shop owner; at most one shot in four)
- map: {{"shape":"map","items":[{{"country":"Japan","label":"max 3 words","value":"optional number from the narration","at":"words"}}]}}
  (1-3 countries the narration names; only real country names)"""

MOTION_GUIDE = """You are the motion designer of a premium animated explainer video. The voice is the clock and the
pictures tell the story WITH it, like a film: a NEW picture for EVERY sentence (a long sentence gets one picture per
clause), so something new happens on screen every 2-5 seconds. Show what the sentence says happening: money moving,
things multiplying, numbers landing, lines rising, sides compared. Plain words on screen are the exception.

Shapes:
- waffle: same fields as donut. A 100-cell grid for an exact whole percentage share, never growth rates.
- split: same fields as compare. Two panels showing different outcomes or competing arguments, no forced winner.
- circuit: same fields as flow. A pulse travels between 2-4 steps of a mechanism as they are named.
- focus: same fields as kinetic. A short key phrase enlarged in a viewfinder, for a pivotal question or caveat.
- kinetic: {{"shape":"kinetic","text":"4-9 words copied EXACTLY from the sentence","key":"one word of text to mark","icon":"..."}}
  (the sentence's key words appear as they are spoken; for claims, questions and turning points; at most every other shot)
- transfer: {{"shape":"transfer","a":{{"icon":"...","label":"max 3 words","at":"words"}},"b":{{"icon":"...","label":"max 3 words","at":"words"}},"token":"what moves: coin, cash, package...","label":"max 4 words","at":"words"}}
  (money, goods, data or people going from a to b: paying, lending, buying, selling, sending, investing, trading)
- multiply: {{"shape":"multiply","icon":"...","value":"optional number from the narration","label":"max 4 words","at":"words"}}
  (scale and spread: millions of people, more and more traders, everyone doing it)
- donut: {{"shape":"donut","value":"40%","label":"max 5 words","at":"words"}}  (a share or a percentage from the narration)
- checklist: {{"shape":"checklist","title":"optional, max 4 words","items":[{{"label":"max 5 words","at":"words"}}]}}  (2-4 rules, needs or steps)
""" + _BASE_LINES + """

Rules:
- One shot per sentence (or per clause of a long sentence): about one shot per 6-14 spoken words. Never one picture
  for a whole scene.
- Every shot except the first of a scene has "from": the first 2-4 words of its sentence, copied EXACTLY.
- Every "at" is 1-3 words copied EXACTLY from that scene's narration: the words that name that part. Parts appear in
  the order they are spoken.
- Prefer shapes that SHOW (transfer, multiply, number, donut, trend, flow, compare, icons) over text. Never the same
  shape twice in a row; kinetic at most every other shot.
- Numbers, years and names only from the narration. Never invent data.
- Labels are short (max 3-5 words), in Roman letters (the same words and language as the captions), no full
  sentences, no full stops.
- icon / token: one of these names: {vocab}; or 1-2 plain words for any other object (e.g. "salt", "printing press").
- A scene that opens a chapter starts with a "title" shot holding the chapter name.

Reply with JSON only: {{"scenes":[{{"scene":<number>,"shots":[...]}}]}}

SCENES:
{scenes}
"""


# ------------------------------------------------------------------ cleaning
def _s(v, n=60) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip().strip(".")[:n]


def _words(v, n=48) -> str:
    """Like _s, but never cuts a word in half."""
    full = re.sub(r"\s+", " ", str(v or "")).strip()
    out = _s(full, n)
    if len(full.strip(".")) > n and " " in out:
        out = out.rsplit(" ", 1)[0].rstrip(",;:")
    return out


def _icon(v) -> str:
    name = icons.find(_s(v, 40))
    return name or ""


def _item(d, need=("label",)) -> dict | None:
    if not isinstance(d, dict):
        return None
    out = {"label": _s(d.get("label"), 32), "at": _s(d.get("at"), 40)}
    if "icon" in d or "label" in d:
        out["icon"] = _icon(d.get("icon") or d.get("label"))
    if d.get("value") not in (None, ""):
        out["value"] = _s(d.get("value"), 16)
    if d.get("year") not in (None, ""):
        out["year"] = _s(d.get("year"), 12)
    if not any(out.get(k) for k in need):
        return None
    return out


def clean_shot(sh: dict) -> dict | None:
    """Check one shot from the AI; None when it cannot be drawn."""
    if not isinstance(sh, dict):
        return None
    shape = str(sh.get("shape", "")).lower().strip()
    if shape not in SHAPES:
        return None
    out = {"shape": shape, "from": _s(sh.get("from"), 60)}
    if shape == "title":
        out["text"] = _s(sh.get("text"), 48)
        out["key"] = _s(sh.get("key"), 24)
        return out if out["text"] else None
    if shape == "number":
        out.update(value=_s(sh.get("value"), 16), label=_s(sh.get("label"), 40), icon=_icon(sh.get("icon")), at=_s(sh.get("at"), 40))
        return out if out["value"] and any(c.isdigit() for c in out["value"]) else None
    if shape == "quote":
        out.update(text=_s(sh.get("text"), 140), by=_s(sh.get("by"), 40))
        return out if out["text"] else None
    if shape == "myth":
        out.update(wrong=_s(sh.get("wrong"), 48), right=_s(sh.get("right"), 48),
                   at_wrong=_s(sh.get("at_wrong"), 40), at_right=_s(sh.get("at_right"), 40))
        return out if out["wrong"] and out["right"] else None
    if shape == "trend":
        out.update(title=_s(sh.get("title"), 40), label=_s(sh.get("label"), 24), at=_s(sh.get("at"), 40),
                   direction="down" if str(sh.get("direction", "")).lower().startswith("d") else "up")
        return out if out["title"] or out["label"] else None
    if shape in ("compare", "split"):
        left, right = _item(sh.get("left")), _item(sh.get("right"))
        if not left or not right:
            return None
        w = str(sh.get("winner", "none")).lower()
        out.update(left=left, right=right, winner=w if w in ("left", "right") else "none")
        return out
    if shape == "person":
        bubble = "think" if str(sh.get("bubble", "")).lower().startswith("t") else "say"
        out.update(mood=doodles.clean_mood(sh.get("mood")), say=_words(sh.get("say"), 48), bubble=bubble,
                   label=_words(sh.get("label"), 40), at=_s(sh.get("at"), 40), say_at=_s(sh.get("say_at"), 40))
        return out
    if shape == "map":
        items = []
        for it in (sh.get("items") or [])[:3]:
            if not isinstance(it, dict):
                continue
            c = doodles.find_country(_s(it.get("country") or it.get("label"), 48))
            if not c or any(i["country"] == c["a3"] for i in items):
                continue
            item = {"country": c["a3"], "label": _s(it.get("label"), 26) or doodles.display(c), "at": _s(it.get("at"), 40)}
            if it.get("value") not in (None, ""):
                item["value"] = _s(it.get("value"), 16)
            items.append(item)
        if not items:
            return None
        out["items"] = items
        return out
    if shape in ("kinetic", "focus"):
        words = _s(sh.get("text"), 80).split()[:10]
        out.update(text=" ".join(words), key=_s(sh.get("key"), 24), at=_s(sh.get("at"), 40),
                   icon=_icon(sh.get("icon")) if sh.get("icon") else "")
        return out if len(words) >= 2 else None
    if shape == "transfer":
        a, b = _item(sh.get("a"), ("label", "icon")), _item(sh.get("b"), ("label", "icon"))
        if not a or not b:
            return None
        out.update(a=a, b=b, token=_icon(sh.get("token") or "coin") or "coin", label=_s(sh.get("label"), 32), at=_s(sh.get("at"), 40))
        return out
    if shape == "multiply":
        value = _s(sh.get("value"), 16)
        out.update(icon=_icon(sh.get("icon") or sh.get("label")) or "users", label=_s(sh.get("label"), 32), at=_s(sh.get("at"), 40),
                   value=value if any(c.isdigit() for c in value) else "")
        return out
    if shape in ("donut", "waffle"):
        value = _s(sh.get("value"), 12)
        if shape == "waffle" and not re.fullmatch(r"(?:100|[1-9]?[0-9])\s*%?", value):
            return None
        digits = re.sub(r"[^\d.]", "", value)
        try:
            ok = 0 < float(digits) <= 100
        except ValueError:
            ok = False
        out.update(value=value if "%" in value else value + "%", label=_s(sh.get("label"), 40), at=_s(sh.get("at"), 40))
        return out if ok else None
    limits = {"icons": (1, 3), "flow": (2, 4), "circuit": (2, 4), "timeline": (2, 5), "bars": (2, 5), "cycle": (3, 4), "mindmap": (2, 4), "checklist": (2, 4)}
    lo, hi = limits[shape]
    need = ("year",) if shape == "timeline" else ("value",) if shape == "bars" else ("label",) if shape == "checklist" else ("label", "icon")
    items = [x for x in (_item(i, need) for i in (sh.get("items") or [])) if x][:hi]
    if shape == "bars":
        items = [i for i in items if any(c.isdigit() for c in i.get("value", ""))]
    if len(items) < lo:
        return None
    out["items"] = items
    if shape == "bars":
        out["title"] = _s(sh.get("title"), 40)
    if shape == "mindmap":
        out["center"] = _s(sh.get("center"), 28) or items[0]["label"]
    if shape == "checklist":
        out["title"] = _s(sh.get("title"), 32)
    return out


# ------------------------------------------------------------------ the rule-based director
_NUM = re.compile(r"[$€£₹¥]?\d[\d,.]*\s*(?:%|percent|thousand|million|billion|trillion|k\b)?", re.I)
_SENT = re.compile(r"(?<=[.!?])\s+")


def _number_in(text: str) -> str:
    for m in _NUM.finditer(text):
        tok = m.group(0).strip().rstrip(".,")
        digits = re.sub(r"\D", "", tok)
        if not digits:
            continue
        if re.fullmatch(r"\d{1,2}", tok):  # "3 reasons" is not worth a graphic
            continue
        return tok.replace(" percent", "%").replace("percent", "%")
    return ""


def _nouns_with_icons(text: str, limit: int = 3) -> list[dict]:
    seen, out = set(), []
    for raw in re.findall(r"[A-Za-z][A-Za-z'-]+", text):
        w = raw.lower().strip("'")
        if len(w) < 3 or w in icons.STOP:
            continue
        name = icons.SYNONYMS.get(w) or icons.SYNONYMS.get(w.rstrip("s")) or ""
        if not name or name in seen:
            continue
        seen.add(name)
        out.append({"icon": name, "label": raw.capitalize(), "at": raw})
        if len(out) >= limit:
            break
    return out


def _from_graphic(g: dict) -> dict | None:
    t = (g or {}).get("type")
    if t == "stat" and g.get("value"):
        return clean_shot({"shape": "number", "value": g["value"], "label": g.get("label", ""), "icon": g.get("label", ""), "at": ""})
    if t == "quote" and g.get("text"):
        return clean_shot({"shape": "quote", "text": g["text"], "by": g.get("by", "")})
    if t == "list" and g.get("items"):
        return clean_shot({"shape": "mindmap", "center": g.get("title") or "", "items": [{"label": i, "icon": i} for i in g["items"]]})
    if t == "compare":
        return clean_shot({"shape": "compare", "left": {"label": g.get("left", ""), "icon": g.get("left", "")},
                           "right": {"label": g.get("right", ""), "icon": g.get("right", "")}, "winner": "none"})
    return None


def auto_scene(scene, first: bool) -> list[dict]:
    """Storyboard one scene without AI."""
    shots: list[dict] = []
    if scene.chapter and not first:
        shots.append({"shape": "title", "from": "", "text": scene.chapter[:48], "key": ""})
    g = _from_graphic(scene.graphic)
    sentences = [s for s in _SENT.split(scene.narration.strip()) if s]
    chunks, cur = [], []
    for s in sentences:
        cur.append(s)
        if sum(len(x.split()) for x in cur) >= 16:
            chunks.append(" ".join(cur))
            cur = []
    if cur:
        chunks.append(" ".join(cur))
    for k, text in enumerate(chunks or [scene.narration]):
        start = " ".join(text.split()[:3])
        if g and k == 0:
            g = dict(g, **{"from": start if shots else ""})
            shots.append(g)
            continue
        num = _number_in(text)
        places = doodles.countries_in(text)
        if places:  # a country the voice names: its map, with the number if there is one
            items = [{"country": c["a3"], "label": doodles.display(c), "at": w} for w, c in places]
            if num and len(items) == 1:
                items[0]["value"] = num[:16]
            shots.append({"shape": "map", "from": start, "items": items})
            continue
        mood = doodles.mood_in(text)
        question = "?" in text
        if (mood or question) and not num and not any(s["shape"] == "person" for s in shots):
            shot = {"shape": "person", "from": start, "mood": mood or "confused", "at": " ".join(text.split()[:2])}
            if question:  # a question: the person wonders
                q = text[:text.index("?")].split()
                shot.update(say="?", bubble="think", say_at=" ".join(q[-2:]))
            elif scene.on_screen:
                shot["label"] = scene.on_screen[:40]
            shots.append(shot)
            continue
        if num:
            after = text[text.find(num) + len(num):].split()
            label = " ".join(w.strip(".,") for w in after[:4]) or (scene.on_screen or "")
            shots.append({"shape": "number", "from": start, "value": num[:16], "label": label[:40],
                          "icon": _icon(text), "at": num.split()[0]})
            continue
        things = _nouns_with_icons(text)
        if len(things) >= 2 and re.search(r"\b(then|becomes?|leads?|turns?|so|until|into)\b", text, re.I):
            shots.append({"shape": "flow", "from": start, "items": things})
        elif things:
            shots.append({"shape": "icons", "from": start, "items": things})
        else:
            words = scene.on_screen or " ".join(text.split()[:5])
            key = (scene.emphasis or [""])[0]
            shots.append({"shape": "title", "from": start, "text": words.strip(".,")[:48], "key": key})
    if shots:
        shots[0]["from"] = ""
    return shots


_MOVE = re.compile(r"\b(pay|pays|paid|paying|lend|lends|lent|lending|borrow\w*|buy|buys|bought|buying|sell|sells|sold|selling|"
                   r"send|sends|sent|give|gives|gave|flows?|flowing|invest\w*|trade|trades|traded|trading|exchange\w*|"
                   r"deposit\w*|transfer\w*|spend|spends|spent|move|moves|moved|swap\w*)\b", re.I)
_MANY = re.compile(r"\b(millions?|billions?|thousands?|everyone|everybody|more and more|crowds?|masses|the whole world|"
                   r"most people|all of us)\b", re.I)
MONEY_ICONS = {"cash-banknote", "currency-dollar", "currency-euro", "currency-pound", "currency-rupee", "currency-yen",
               "currency-bitcoin", "currency-ethereum", "coin", "coins", "moneybag", "gold-bars", "receipt", "receipt-tax",
               "percentage", "price-up", "tag", "file-dollar", "trending-up", "trending-down", "chart-line", "chart-candle",
               "pig-money", "wallet", "credit-card", "package"}
_MONEY = re.compile(r"money|cash|dollar|euro|pound|rupee|yen|coin|pay|paid|price|cost|fee|loan|lend|interest|profit|wage|salary|tax|invest", re.I)


def pieces(narration: str) -> list[tuple[int, str]]:
    """The narration cut into sentences, and long sentences into clauses: (character offset, text)."""
    out = []
    for m in re.finditer(r"[^.!?]+[.!?]*", narration):
        sent = m.group(0)
        if not sent.strip():
            continue
        base = m.start() + (len(sent) - len(sent.lstrip()))
        sent = sent.strip()
        if len(sent.split()) <= 16:
            out.append((base, sent))
            continue
        cut, last = [], 0
        for c in re.finditer(r"(,|;|:|\s-\s|\s—\s)\s*", sent):  # clause breaks, each part long enough to show
            if len(sent[last:c.start()].split()) >= 6 and len(sent[c.end():].split()) >= 5:
                cut.append((last, sent[last:c.start()]))
                last = c.end()
        cut.append((last, sent[last:]))
        out += [(base + a, t.strip()) for a, t in cut if t.strip()]
    return out


def _short_text(text: str, n: int = 9) -> str:
    words = [w for w in text.split() if w.strip(".,;:!?")]
    return " ".join(words[:n]).rstrip(".,;:")


def _key_word(text: str, emphasis: list[str]) -> str:
    words = [w.strip(".,;:!?\"'") for w in text.split()]
    for e_ in emphasis or []:
        for w in words:
            if w.lower() == str(e_).lower().strip():
                return w
    cand = [w for w in words if len(w) > 4 and w.lower() not in icons.STOP]
    return max(cand, key=len) if cand else ""


def auto_piece(text: str, scene, prev_shape: str = "") -> dict:
    """One shot for one sentence (or clause), without AI: the picture the sentence describes."""
    start = " ".join(text.split()[:3])
    num = _number_in(text)
    things = _nouns_with_icons(text)
    if num and ("%" in num or "percent" in text.lower()) and prev_shape != "donut":
        shot = clean_shot({"shape": "donut", "value": num, "label": " ".join(w.strip(".,") for w in text[text.find(num) + len(num):].split()[:5]),
                           "at": num.split()[0]})
        if shot:
            shot["from"] = start
            return shot
    if num and prev_shape != "number":
        if _MANY.search(text) and things:
            return {"shape": "multiply", "from": start, "icon": things[0]["icon"], "value": num[:16],
                    "label": things[0]["label"][:32], "at": num.split()[0]}
        after = text[text.find(num) + len(num):].split()
        return {"shape": "number", "from": start, "value": num[:16], "label": " ".join(w.strip(".,") for w in after[:4]),
                "icon": _icon(text), "at": num.split()[0]}
    many = _MANY.search(text)
    if many and prev_shape != "multiply":
        m = many.group(0)
        real = [t for t in things if not _MANY.fullmatch(t["label"])] or things
        icon = real[0]["icon"] if real else "users-group"
        return {"shape": "multiply", "from": start, "icon": icon, "value": "", "at": m,
                "label": " ".join(text[many.start():].split()[:3]).strip(".,")[:32]}
    move = _MOVE.search(text)
    if move and prev_shape != "transfer":
        # who gives, what moves, who gets: "A pays (money) to B"; money in the middle is what travels
        actors = [t for t in things if t["icon"] not in MONEY_ICONS]
        goods = [t for t in things if t["icon"] in MONEY_ICONS]
        if len(actors) >= 2:
            token = goods[0]["icon"] if goods else ("coin" if _MONEY.search(text) else "package")
            return {"shape": "transfer", "from": start, "a": actors[0], "b": actors[1], "token": token,
                    "label": move.group(0).lower(), "at": move.group(0)}
    if len(things) >= 2 and prev_shape not in ("icons", "flow"):
        flow = re.search(r"\b(then|becomes?|leads?|turns?|until|into)\b", text, re.I)
        return {"shape": "flow" if flow else "icons", "from": start, "items": things}
    short = _short_text(text)
    key = _key_word(short, scene.emphasis)
    icon = things[0]["icon"] if things else ""
    if prev_shape == "kinetic" and things:
        return {"shape": "icons", "from": start, "items": things[:1]}
    return {"shape": "kinetic", "from": start, "text": short, "key": key, "icon": icon, "at": " ".join(short.split()[:2])}


def auto_scene_dense(scene, first: bool) -> list[dict]:
    """Storyboard one scene without AI, one picture per sentence (motion graphics)."""
    shots: list[dict] = []
    if scene.chapter and not first:
        shots.append({"shape": "title", "from": "", "text": scene.chapter[:48], "key": ""})
    g = _from_graphic(scene.graphic)
    for k, (_off, text) in enumerate(pieces(scene.narration) or [(0, scene.narration)]):
        prev = shots[-1]["shape"] if shots else ""
        if g and k == 0:
            shots.append(dict(g, **{"from": " ".join(text.split()[:3]) if shots else ""}))
            continue
        if len(text.split()) < 4 and shots:
            continue  # too short to deserve its own picture
        shot = clean_shot(auto_piece(text, scene, prev)) or clean_shot(
            {"shape": "kinetic", "text": _short_text(text), "key": _key_word(text, scene.emphasis), "at": " ".join(text.split()[:2])})
        if shot:
            shot["from"] = " ".join(text.split()[:3])
            shots.append(shot)
    if shots:
        shots[0]["from"] = ""
    return shots


def densify(scene, shots: list[dict]) -> list[dict]:
    """The AI's storyboard, with a picture added for every sentence it left without one."""
    text_l = scene.narration.lower()
    parts = pieces(scene.narration)
    placed: list[tuple[float, dict]] = []
    last = 0.0
    for k, sh in enumerate(shots):
        f = (sh.get("from") or "").lower().strip()
        at = 0.0 if k == 0 else float(text_l.find(f)) if f and text_l.find(f) >= 0 else last + 0.1
        last = max(last, at)
        placed.append((at, sh))
    starts = sorted(p for p, _ in placed)
    for i, (off, piece) in enumerate(parts):
        end = parts[i + 1][0] if i + 1 < len(parts) else len(text_l) + 1
        if any(off - 2 <= p < end for p in starts) or len(piece.split()) < 6:
            continue
        prev = next((sh["shape"] for p, sh in reversed(placed) if p < off), "")
        shot = clean_shot(auto_piece(piece, scene, prev))
        if shot:
            shot["from"] = " ".join(piece.split()[:3])
            placed.append((off + 0.05, shot))
    placed.sort(key=lambda x: x[0])
    out = [sh for _, sh in placed]
    if out:
        out[0]["from"] = ""
    return out


# ------------------------------------------------------------------ the AI director
def _ask(llm, look: str, batch: list[tuple[int, object]]) -> dict[int, list[dict]]:
    lines = []
    dense = look == "motion"
    for i, sc in batch:
        head = f"Scene {i}" + (f" (opens chapter: {sc.chapter})" if sc.chapter else "")
        lines.append(f"{head}:\n{sc.narration.strip()}")
    look_words = {"motion": "premium motion graphics", "whiteboard": "hand-drawn whiteboard animation"}.get(look, look)
    if dense:
        prompt = MOTION_GUIDE.format(vocab=", ".join(icons.vocabulary()), scenes="\n\n".join(lines))
    else:
        guide = GUIDE
        if look == "whiteboard":
            guide = GUIDE.replace("\n\nRules:", DOODLE_LINES.replace("{moods}", ", ".join(doodles.MOODS)) + "\n\nRules:", 1)
        prompt = guide.format(look=look_words, vocab=", ".join(icons.vocabulary()), scenes="\n\n".join(lines))
    data = llm.complete_json(prompt, temperature=0.5)
    out: dict[int, list[dict]] = {}
    for s in (data or {}).get("scenes", []):
        try:
            i = int(s.get("scene"))
        except (TypeError, ValueError):
            continue
        if dense:
            allowed = BASE_SHAPES + STORY_SHAPES
        else:
            allowed = BASE_SHAPES + DOODLE_SHAPES if look == "whiteboard" else BASE_SHAPES
        shots = [x for x in (clean_shot(sh) for sh in s.get("shots", [])) if x and x["shape"] in allowed]
        shots = [x for k, x in enumerate(shots) if not (x["shape"] == "person" and k and shots[k - 1]["shape"] == "person")]
        if shots:
            shots[0]["from"] = ""
            out[i] = shots[:18] if dense else shots[:5]
    return out


def vary(boards):
    """Rotate compatible layouts across scene and LLM batch boundaries, keeping words and values."""
    recent = []
    pairs = (("kinetic", "focus"), ("flow", "circuit"), ("compare", "split"), ("donut", "waffle"))
    for shots in boards:
        for shot in shots:
            kind = shot["shape"]
            for a, b in pairs:
                if kind in (a, b) and kind in recent[-4:]:
                    alt = b if kind == a else a
                    if alt not in recent[-1:] and clean_shot({**shot, "shape": alt}):
                        shot["shape"] = alt
                    break
            recent.append(shot["shape"])
    return boards


def plan(scenes, llm=None, look: str = "motion") -> list[list[dict]]:
    """A storyboard for every scene: a list of shots per scene."""
    boards: dict[int, list[dict]] = {}
    dense = look == "motion"
    if llm is not None and getattr(llm, "name", "") != "offline":
        numbered = list(enumerate(scenes))
        per = 3 if dense else 4
        for k in range(0, len(numbered), per):
            batch = numbered[k : k + per]
            try:
                boards.update(_ask(llm, look, batch))
            except Exception as e:  # noqa: BLE001 - the rule-based director takes over
                log.warning("AI director failed for scenes %s: %s", [i for i, _ in batch], e)
    out = []
    for i, sc in enumerate(scenes):
        if dense:
            shots = densify(sc, boards[i]) if boards.get(i) else auto_scene_dense(sc, i == 0)
        else:
            shots = boards.get(i) or auto_scene(sc, i == 0)
        if not shots:
            shots = [{"shape": "title", "from": "", "text": _short_text(sc.narration), "key": ""}]
        if sc.chapter and i > 0 and shots[0]["shape"] != "title":
            shots.insert(0, {"shape": "title", "from": "", "text": sc.chapter[:48], "key": ""})
        out.append(shots)
    return vary(out) if dense else out


def save(path, boards):
    path.write_text(json.dumps(boards, indent=1, ensure_ascii=False), encoding="utf-8")


def load(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [[s for s in (clean_shot(x) for x in shots) if s] for shots in data]
    except (OSError, ValueError, TypeError):
        return None
