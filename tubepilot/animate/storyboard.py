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

from . import icons

log = logging.getLogger(__name__)

SHAPES = ("title", "number", "icons", "flow", "compare", "timeline", "bars", "trend", "myth", "quote", "cycle", "mindmap")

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
- Labels are short (max 3-5 words), in the viewer's language, no full sentences, no full stops.
- icon: one of these names: {vocab}; or 1-2 plain words for any other object (e.g. "salt", "printing press").
- Vary the shapes: never the same shape 3 times in a row. Do not repeat the narration word for word on screen.
- A scene that opens a chapter starts with a "title" shot holding the chapter name.

Reply with JSON only: {{"scenes":[{{"scene":<number>,"shots":[...]}}]}}

SCENES:
{scenes}
"""


# ------------------------------------------------------------------ cleaning
def _s(v, n=60) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip().strip(".")[:n]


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
    if shape == "compare":
        left, right = _item(sh.get("left")), _item(sh.get("right"))
        if not left or not right:
            return None
        w = str(sh.get("winner", "none")).lower()
        out.update(left=left, right=right, winner=w if w in ("left", "right") else "none")
        return out
    limits = {"icons": (1, 3), "flow": (2, 4), "timeline": (2, 5), "bars": (2, 5), "cycle": (3, 4), "mindmap": (2, 4)}
    lo, hi = limits[shape]
    need = ("year",) if shape == "timeline" else ("value",) if shape == "bars" else ("label", "icon")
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


# ------------------------------------------------------------------ the AI director
def _ask(llm, look: str, batch: list[tuple[int, object]]) -> dict[int, list[dict]]:
    lines = []
    for i, sc in batch:
        head = f"Scene {i}" + (f" (opens chapter: {sc.chapter})" if sc.chapter else "")
        lines.append(f"{head}:\n{sc.narration.strip()}")
    look_words = {"motion": "premium motion graphics", "whiteboard": "hand-drawn whiteboard animation"}.get(look, look)
    prompt = GUIDE.format(look=look_words, vocab=", ".join(icons.vocabulary()), scenes="\n\n".join(lines))
    data = llm.complete_json(prompt, temperature=0.5)
    out: dict[int, list[dict]] = {}
    for s in (data or {}).get("scenes", []):
        try:
            i = int(s.get("scene"))
        except (TypeError, ValueError):
            continue
        shots = [x for x in (clean_shot(sh) for sh in s.get("shots", [])) if x]
        if shots:
            shots[0]["from"] = ""
            out[i] = shots[:5]
    return out


def plan(scenes, llm=None, look: str = "motion") -> list[list[dict]]:
    """A storyboard for every scene: a list of shots per scene."""
    boards: dict[int, list[dict]] = {}
    if llm is not None and getattr(llm, "name", "") != "offline":
        numbered = list(enumerate(scenes))
        for k in range(0, len(numbered), 4):
            batch = numbered[k : k + 4]
            try:
                boards.update(_ask(llm, look, batch))
            except Exception as e:  # noqa: BLE001 - the rule-based director takes over
                log.warning("AI director failed for scenes %s: %s", [i for i, _ in batch], e)
    out = []
    for i, sc in enumerate(scenes):
        shots = boards.get(i) or auto_scene(sc, i == 0)
        if sc.chapter and i > 0 and shots[0]["shape"] != "title":
            shots.insert(0, {"shape": "title", "from": "", "text": sc.chapter[:48], "key": ""})
        out.append(shots)
    return out


def save(path, boards):
    path.write_text(json.dumps(boards, indent=1, ensure_ascii=False), encoding="utf-8")


def load(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [[s for s in (clean_shot(x) for x in shots) if s] for shots in data]
    except (OSError, ValueError, TypeError):
        return None
