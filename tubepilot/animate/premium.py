"""Premium motion graphics: the whole film is designed motion, not footage with boxes on top.

Kinetic type that rises out of masks, numbers that count up and land, icons that draw themselves,
charts that grow, a timeline the camera travels along. Each chapter lives in its own world (a dark ink
ground, a warm paper ground, a flood of the channel's colour), and every change of picture has a cause
on screen: a colour flood opens a chapter, a whip carries the eye to the next idea, the old idea steps
out of the way before the new one arrives.

Python decides every time (from the storyboard on the clock); the page only plays the list of moves.
Every sound comes from the same list, so it lands on the frame its picture does.
"""
from __future__ import annotations

import colorsys
import html
import math
import random
import re

from ..graphics import parse_number
from . import icons
from .timeline import FPS, Clock, Shot, frame

FONTS = ("Poppins-Bold.ttf", "Poppins-SemiBold.ttf", "Anton-Regular.ttf")
EXIT = 0.38  # an idea steps out in this long (exits are shorter than arrivals)
PAN = 0.8  # the camera travels from one idea to the next in this long
SETTLE = 0.4  # a finished idea holds still this long before the camera leaves it

# how the film gets from one idea to the next, and how long each move takes
MOVES = {"slide": 0.8, "whip": 0.5, "push": 0.6, "pull": 0.6, "rise": 0.65, "sweep": 0.7}
CONTRAST = {"but", "however", "yet", "instead", "except", "although", "though", "unlike", "meanwhile", "actually", "still"}
VOID = {"img", "br", "input", "hr", "meta", "link"}


def _nw(w: str) -> str:
    return re.sub(r"[^a-z0-9$%€£]", "", (w or "").lower())


def e(s) -> str:
    return html.escape(str(s or ""), quote=True)


# ------------------------------------------------------------------ colour
def _rgb(hx: str):
    h = (hx or "#ffd400").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return tuple(int(h[i: i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return (1.0, 0.83, 0.0)


def _hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c * 255))):02x}" for c in rgb)


def _lum(rgb) -> float:
    def ch(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def palette(accent: str) -> dict:
    """The worlds of the film, built around the channel's colour."""
    a = _rgb(accent)
    h, l, s = colorsys.rgb_to_hls(*a)
    s = max(s, 0.55)
    hi = _hex(colorsys.hls_to_rgb(h, min(max(l, 0.5), 0.62), s))  # bright enough on dark grounds
    hi_dark = _hex(colorsys.hls_to_rgb(h, 0.34, min(1, s)))  # readable as text on paper
    deep = _hex(colorsys.hls_to_rgb(h, 0.11, min(0.6, s)))
    deep2 = _hex(colorsys.hls_to_rgb(h, 0.17, min(0.55, s)))
    flood = _hex(colorsys.hls_to_rgb(h, min(max(l, 0.45), 0.58), s))
    on_flood = "#101217" if _lum(_rgb(flood)) > 0.38 else "#fbf8f1"
    return {
        "ink": {"bg": "#0d1016", "bg2": "#1a2030", "fg": "#f4f0e8", "muted": "rgba(244,240,232,.62)",
                "line": "rgba(244,240,232,.18)", "hi": hi, "hi_text": hi, "on_hi": "#0d1016" if _lum(_rgb(hi)) > 0.35 else "#fbf8f1"},
        "paper": {"bg": "#f3eee4", "bg2": "#e6dece", "fg": "#15171c", "muted": "rgba(21,23,28,.6)",
                  "line": "rgba(21,23,28,.16)", "hi": hi, "hi_text": hi_dark, "on_hi": "#0d1016" if _lum(_rgb(hi)) > 0.35 else "#fbf8f1"},
        "deep": {"bg": deep, "bg2": deep2, "fg": "#f6f2ea", "muted": "rgba(246,242,234,.64)",
                 "line": "rgba(246,242,234,.2)", "hi": "#ffd84d" if abs(h - 0.14) > 0.08 else "#ffffff", "hi_text": "#ffd84d" if abs(h - 0.14) > 0.08 else "#ffffff",
                 "on_hi": "#111"},
        "flood": {"bg": flood, "bg2": _hex(colorsys.hls_to_rgb(h, max(0.3, min(max(l, 0.45), 0.58) - 0.1), s)), "fg": on_flood,
                  "muted": "rgba(16,18,23,.66)" if on_flood != "#fbf8f1" else "rgba(251,248,241,.7)",
                  "line": "rgba(0,0,0,.18)" if on_flood != "#fbf8f1" else "rgba(255,255,255,.25)",
                  "hi": on_flood, "hi_text": on_flood, "on_hi": flood},
    }


# ------------------------------------------------------------------ text
def _est(text: str, size: float, k: float = 0.56) -> float:
    """Rough width of text in Poppins (k = average advance in ems)."""
    caps = sum(1 for c in text if c.isupper())
    return size * (len(text) * k + caps * 0.12)


def fit(text: str, max_w: float, size: float, lines: int = 2, k: float = 0.56, floor: float = 0.0) -> float:
    """The largest font size (up to `size`) that fits text in `lines` lines of max_w."""
    floor = floor or size * 0.4
    while size > floor:
        n, cur = 1, ""
        for w in text.split():
            nxt = f"{cur} {w}".strip()
            if cur and _est(nxt, size, k) > max_w:
                n, cur = n + 1, w
            else:
                cur = nxt
        if n <= lines and _est(cur, size, k) <= max_w * 1.02:
            return size
        size *= 0.93
    return floor


def masked_words(text: str, key: str = "", cls: str = "") -> str:
    """Words that rise out of their own line (each word in a mask)."""
    key = (key or "").lower().strip(".,!?")
    out = []
    for w in (text or "").split():
        hot = key and w.lower().strip(".,!?:;\"'") == key
        out.append(f'<span class="wm"><span class="wi{" key" if hot else ""}{(" " + cls) if cls else ""}">{e(w)}</span></span>')
    return " ".join(out)


def icon_svg(name: str, cls: str = "ico", fill: bool = True) -> str:
    """A Tabler icon as line art the film can draw (and an optional solid version behind it)."""
    item = icons._index().get(name or "")
    if not item:
        return ""
    solid = ""
    if fill and item.get("f"):
        solid = f'<g class="solid">{"".join(f"<path d=\"{e(d)}\"/>" for d in item["f"])}</g>'
    lines = "".join(f'<path class="ln" d="{e(d)}"/>' for d in item["o"])
    return f'<svg class="{cls}" viewBox="0 0 24 24" aria-hidden="true">{solid}<g class="lines">{lines}</g></svg>'


# ------------------------------------------------------------------ the film
class Film:
    def __init__(self, clock: Clock, size, accent: str, seed: int, caption_space: bool):
        self.clock = clock
        self.W, self.H = size
        self.P = self.H > self.W
        self.u = min(self.W, self.H) / 100
        self.pal = palette(accent)
        self.rng = random.Random(seed)
        self.ops: list[dict] = []
        self.sounds: list[tuple] = []
        self.html: list[str] = []
        self.n = 0
        self.recent: list[str] = []
        self.kin_n = 0
        self.grounds: list[str] = []
        # captions get the lower part of the frame to themselves
        if caption_space and self.P:
            self.top, self.area_h = self.H * 0.06, self.H * 0.6
        elif caption_space:
            self.top, self.area_h = 0.0, self.H * 0.84
        else:
            self.top, self.area_h = 0.0, self.H

    # -------------------------------------------------------------- bookkeeping
    def nid(self, p="e") -> str:
        self.n += 1
        return f"{p}{self.n}"

    def op(self, kind: str, sel: str, t: float, d: float = 0.0, **kw):
        o = {"op": kind, "s": sel, "t": round(frame(max(0.0, t)), 4)}
        if d:
            o["d"] = round(d, 3)
        o.update(kw)
        self.ops.append(o)

    def arrive(self, sel, t, d=0.7, frm=None, to=None, ease="power3.out", stagger=0.0):
        self.op("ft", sel, t, d, f=frm or {"opacity": 0, "y": 40}, to=to or {"opacity": 1, "y": 0}, e=ease, st=stagger)

    def leave(self, sel, t, d=EXIT, to=None, ease="power2.in", stagger=0.0):
        self.op("to", sel, t, d, to=to or {"opacity": 0, "y": -30}, e=ease, st=stagger)

    def sound(self, t: float, kind: str, gain: float = 1.0, prio: int = 3, align: str = "onset"):
        """A sound for something that happens on screen at t (the sound starts one frame after its picture)."""
        choices = {
            "pop": ["pop", "pop_high", "pop_low"], "tick": ["tick", "click"], "whip": ["whoosh_fast"],
            "soft": ["whoosh_soft"], "flood": ["whoosh_deep"], "land": ["hit_soft"], "swell": ["swell"],
            "money": ["coin"], "percent": ["blip"], "number": ["pop_low", "pop"], "strike": ["hit_soft"],
            "keys": ["keys"],
        }[kind]
        fresh = [c for c in choices if c not in self.recent[-2:]] or choices
        name = fresh[0] if len(fresh) == 1 else self.rng.choice(fresh)
        self.recent.append(name)
        shift = 1 / FPS if align == "onset" else 0.0
        self.sounds.append((round(t + shift, 4), name, gain, prio, align))

    # -------------------------------------------------------------- worlds
    def worlds(self) -> list[str]:
        """Which world each shot lives in: chapters change world; chapter titles flood the screen."""
        out, chapter_world, chapter_no = [], "ink", 0
        order = ["ink", "paper", "deep", "ink", "paper"]
        last_scene = -1
        for sh in self.clock.shots:
            new_chapter = sh.scene != last_scene and any(abs(sh.start - c[0]) < 0.05 for c in self.clock.chapters) and sh.scene > 0
            if new_chapter:
                chapter_no += 1
                chapter_world = order[chapter_no % len(order)]
            last_scene = sh.scene
            if sh.shape == "title" and new_chapter:
                out.append("flood")
            else:
                out.append(chapter_world)
        return out

    # -------------------------------------------------------------- build
    def build(self):
        shots = self.clock.shots
        worlds = self.worlds()
        # grounds: one per run of shots in the same world
        runs, k = [], 0
        while k < len(shots):
            j = k
            while j + 1 < len(shots) and worlds[j + 1] == worlds[k]:
                j += 1
            runs.append((k, j, worlds[k]))
            k = j + 1
        for ri, (a, b, world) in enumerate(runs):
            t0 = shots[a].start
            t1 = shots[b].end if ri + 1 < len(runs) else self.clock.duration
            gid = self.nid("g")
            self.grounds.append(gid)
            p = self.pal[world]
            start = max(0.0, t0 - 0.7)
            self.html.append(
                f'<div id="{gid}" class="clip ground g-{world}" data-start="{frame(start):.3f}" data-duration="{frame(t1 + 0.2 - start):.3f}" '
                f'style="background:radial-gradient(ellipse at 28% 18%, {p["bg2"]} 0%, {p["bg"]} 62%);z-index:{ri + 1}">'
                f'<div class="pattern p-{world}" id="{gid}p"></div><div class="glow" id="{gid}o"></div>'
                f'<div class="bokeh" id="{gid}k">{self._bokeh(gid, start, t1)}</div></div>')
            self.op("ft", f"#{gid}p", start, max(1.0, t1 - start), f={"x": 0, "y": 0}, to={"x": -self.u * 6 * (1 + ri % 2), "y": -self.u * 4}, e="none")
            self.op("ft", f"#{gid}o", start, max(1.0, t1 - start), f={"xPercent": -8, "yPercent": -4}, to={"xPercent": 10, "yPercent": 6}, e="sine.inOut")
            if ri == 0:
                continue
            if world == "flood" or shots[a].scene != shots[a - 1].scene:
                # a colour flood opens the new chapter / world, from a different place each time
                cx, cy = ((50, 50), (12, 88), (88, 14), (50, 100), (0, 50))[ri % 5]
                self.op("ft", f"#{gid}", t0 - 0.6, 0.75, f={"clipPath": f"circle(0% at {cx}% {cy}%)"},
                        to={"clipPath": f"circle(150% at {cx}% {cy}%)"}, e="power3.inOut")
                self.sound(t0 - 0.6 + 0.4, "flood", 0.85, prio=8, align="peak")
            else:
                side = ("inset(0% 0% 0% 100%)", "inset(100% 0% 0% 0%)", "inset(0% 100% 0% 0%)", "inset(0% 0% 100% 0%)")[ri % 4]
                self.op("ft", f"#{gid}", t0 - 0.55, 0.6, f={"clipPath": side},
                        to={"clipPath": "inset(0% 0% 0% 0%)"}, e="expo.inOut")
                self.sound(t0 - 0.55 + 0.3, "whip", 0.55, prio=6, align="peak")
        for ri, (a, b, world) in enumerate(runs):
            self.camera_run(ri, a, b, worlds)
        return self

    def _bokeh(self, gid: str, start: float, end: float) -> str:
        """Soft lights drifting in the depth of the ground: the world is never completely still."""
        out = []
        for i in range(7):
            r = self.u * self.rng.uniform(7, 24)
            x, y = self.rng.uniform(-0.05, 1.0) * self.W, self.rng.uniform(-0.05, 1.0) * self.H
            bid = f"{gid}b{i}"
            out.append(f'<div class="bk" id="{bid}" style="left:{x - r:.0f}px;top:{y - r:.0f}px;width:{2 * r:.0f}px;height:{2 * r:.0f}px;'
                       f'opacity:{self.rng.uniform(0.05, 0.13):.3f}"></div>')
            self.op("ft", f"#{bid}", start, max(1.0, end - start), f={"x": 0, "y": 0},
                    to={"x": self.u * self.rng.uniform(-9, 9), "y": -self.u * self.rng.uniform(3, 12)}, e="sine.inOut")
        return "".join(out)

    def _pick_move(self, prev: Shot, sh: Shot, history: list[str]) -> str:
        """How the story gets from one idea to the next, read from what the voice is doing there: a turn
        ("but", "however") gets a colour sweep or a whip, a new thought pushes in, a list keeps rising,
        otherwise the camera travels (at most twice in a row, each time another way). No other move twice in a row."""
        first = _nw(sh.words[0].text) if sh.words else ""
        w = {"slide": 3.0, "rise": 2.0, "push": 1.6, "pull": 1.2, "whip": 1.0, "sweep": 0.35}
        if self.P:  # upright frames: travelling down already reads as "up", so lifting is an accent here
            w.update(rise=0.8, push=2.0, pull=1.6)
        if first in CONTRAST:
            w.update(sweep=4.0, whip=2.5, pull=1.5, slide=1.0)
        elif sh.scene != prev.scene:
            w.update(push=3.5, whip=2.5, slide=2.0)
        elif sh.shape in ("number", "donut", "multiply"):
            w.update(push=3.0, pull=2.2)
        elif sh.shape == prev.shape:
            w.update(rise=2.0 if self.P else 3.5)
        for m in history[-4:]:
            if m != "slide":  # the camera's travel is the film's home move; the others are accents
                w[m] *= 0.55
        if "sweep" in history[-6:]:  # the big moves stay rare, or they stop meaning anything
            w["sweep"] = 0.0
        if "whip" in history[-3:]:
            w["whip"] = 0.0
        if history and history[-1] != "slide":
            w[history[-1]] = 0.0
        if history[-2:] == ["slide", "slide"]:
            w["slide"] = 0.0
        names = list(w)
        return self.rng.choices(names, weights=[w[n] for n in names])[0]

    def _direction(self, last) -> tuple[int, int]:
        """Which way the camera travels: mostly onward, sometimes up, down or across, never back where it came from."""
        dirs = [(0, 1), (1, 0), (-1, 0), (1, 1), (-1, 1)] if self.P else [(1, 0), (0, 1), (1, 1), (1, -1), (0, -1)]
        weights = [1.4, 1.6, 1.6, 1, 1] if self.P else [3, 1.2, 1.2, 1, 0.8]
        if last:
            back = (-last[0], -last[1])
            weights = [0 if d in (last, back) else wt for d, wt in zip(dirs, weights)]
        return self.rng.choices(dirs, weights=weights)[0]

    def camera_run(self, ri: int, a: int, b: int, worlds: list[str]):
        """All ideas of one world on one canvas. Between two ideas the film makes a move: the camera travels
        (with a line drawing the way), whips, pushes through, pulls back, lifts the next idea in, or sweeps a
        band of colour across. The camera never leaves an idea before it is complete."""
        shots = self.clock.shots
        cid = self.nid("c")
        n = b - a + 1
        moves, dirs, pos, tps = [None], [None], [(0.0, 0.0)], [None]
        history, last_dir = [], None
        for k in range(a + 1, b + 1):
            m = self._pick_move(shots[k - 1], shots[k], history)
            history.append(m)
            px, py = pos[-1]
            if m in ("slide", "whip"):
                last_dir = self._direction(last_dir)
                dx, dy = last_dir
                pos.append((px + dx * self.W * 1.15, py + dy * self.H * 1.15))
            else:
                pos.append((px, py))
            moves.append(m)
            dirs.append(last_dir if m in ("slide", "whip") else None)
            sh = shots[k]
            md = MOVES[m]
            # the move ends as the idea's first part arrives, so the old idea stays until the move; but the old
            # idea is never left before its last part has been seen (a Short's hook stays its whole time)
            prev = shots[k - 1]
            first_part = sh.times[0] if sh.times else sh.start + 0.45
            floor = max(prev.start + 0.4, (prev.times[-1] + 0.8) if prev.times else 0.0)
            if prev.data.get("hook"):
                floor = max(floor, prev.end - 0.1)
            tps.append(min(max(floor, first_part - md - 0.1), sh.start + 0.3))
        parts, links, sids = [], [], []
        for j in range(n):
            k = a + j
            sh = shots[k]
            final = k == len(shots) - 1
            if final:
                deadline = self.clock.duration
            elif j + 1 < n:
                deadline = tps[j + 1]
            else:
                deadline = sh.end - EXIT
            x, y = pos[j]
            sid, html_ = self.shot(sh, worlds[k], k, x, y, first=j == 0, last_in_run=k == b, final=final, deadline=deadline)
            sids.append(sid)
            parts.append(html_)
        for j in range(n):
            k = a + j
            x, y = pos[j]
            if j == 0:
                self.op("set", f"#{cid}", max(0.0, shots[k].start - 0.9), to={"x": -x, "y": -y})
                continue
            links.append(self._move(moves[j], dirs[j], tps[j], cid, ri, sids[j - 1], sids[j], pos[j - 1], pos[j],
                                    shots[b].end + 0.4 if b + 1 < len(shots) else self.clock.duration, worlds[k]))
        self.html.append(f'<div class="camz" id="{cid}z" style="z-index:{20 + ri}"><div class="cam" id="{cid}">{"".join(links)}{"".join(parts)}</div></div>')

    def _move(self, m: str, d, tp: float, cid: str, ri: int, old: str, new: str, p0, p1, run_end: float, world: str) -> str:
        """One move between two ideas. Returns any line it draws on the canvas."""
        md = MOVES[m]
        x, y = p1
        ah = self.area_h
        if m in ("slide", "whip"):
            ease = "power3.inOut" if m == "slide" else "expo.inOut"
            self.op("to", f"#{cid}", tp, md, to={"x": -x, "y": -y}, e=ease)
            self.op("to", f"#{cid}z", tp, md / 2, to={"scale": 0.93 if m == "slide" else 0.97}, e="sine.inOut")
            self.op("to", f"#{cid}z", tp + md / 2, md / 2, to={"scale": 1.0}, e="sine.inOut")
            self.op("to", f"#{self.grounds[ri]}k", tp, md + 0.3, to={"x": -x * 0.05, "y": -y * 0.05}, e="power2.inOut")
            if m == "whip":  # the eye cannot follow it: a blur while it travels
                self.op("to", f"#{cid}z", tp + 0.06, md * 0.4, to={"filter": "blur(9px)"}, e="power2.in")
                self.op("to", f"#{cid}z", tp + md * 0.46, md * 0.45, to={"filter": "blur(0px)"}, e="power2.out")
                self.sound(tp + md / 2, "whip", 0.5, prio=4, align="peak")
                return ""
            return self._link(p0, p1, d, tp, run_end, world)
        if m == "push":  # through the old idea into the next one
            self.op("to", f"#{old}", tp, 0.45, to={"scale": 1.32, "opacity": 0}, e="power2.in")
            self.op("ft", f"#{new}", tp + 0.2, 0.6, f={"scale": 0.84, "opacity": 0}, to={"scale": 1, "opacity": 1}, e="power3.out")
            self.sound(tp + 0.3, "swell", 0.3, prio=3, align="peak")
        elif m == "pull":  # the old idea falls back, the next one comes forward
            self.op("to", f"#{old}", tp, 0.42, to={"scale": 0.8, "opacity": 0}, e="power2.in")
            self.op("ft", f"#{new}", tp + 0.2, 0.6, f={"scale": 1.16, "opacity": 0}, to={"scale": 1, "opacity": 1}, e="power3.out")
        elif m == "rise":  # the next idea lifts the old one out of frame
            self.op("to", f"#{old}", tp, 0.45, to={"y": -ah * 0.3, "opacity": 0}, e="power3.in")
            self.op("ft", f"#{new}", tp + 0.18, 0.62, f={"y": ah * 0.35, "opacity": 0}, to={"y": 0, "opacity": 1}, e="power3.out")
        elif m == "sweep":  # a band of colour crosses the screen and carries the turn in the story
            bid = self.nid("w")
            self.html.append(f'<div class="clip sweep w-{world}" data-start="{frame(max(0.0, tp - 0.05)):.3f}" data-duration="{frame(md + 0.15):.3f}" '
                             f'style="z-index:{45 + ri}"><div class="band" id="{bid}"></div></div>')
            self.op("ft", f"#{bid}", tp, md, f={"x": -self.W * 1.75}, to={"x": self.W * 1.15}, e="power2.inOut")
            self.op("set", f"#{old}", tp + md * 0.5, to={"opacity": 0})
            self.op("ft", f"#{new}", tp + md * 0.5, 0.01, f={"opacity": 0}, to={"opacity": 1}, e="none")
            self.sound(tp + md * 0.45, "whip", 0.55, prio=5, align="peak")
        return ""

    def _link(self, p0, p1, d, t: float, end: float, world: str) -> str:
        """The line the camera follows from one idea to the next, drawn as it travels. It runs between the
        frames, so it is seen while the camera travels and never sits on an idea."""
        (px, py), (x, y) = p0, p1
        dx, dy = d or ((0, 1) if self.P else (1, 0))
        # across: at the ideas' height; up or down: from the frame's edge, outside the picture
        cy0 = self.H / 2 if dy else self.top + self.area_h / 2
        hx, hy = self.W * 0.51, self.H * 0.52
        sx, sy = px + self.W / 2 + dx * hx, py + cy0 + dy * hy
        ex, ey = x + self.W / 2 - dx * hx, y + cy0 - dy * hy
        k = self.u * 6
        c = f"C{sx + dx * k:.0f} {sy + dy * k:.0f} {ex - dx * k:.0f} {ey - dy * k:.0f}"
        lid = self.nid("l")
        self.op("draw", f"#{lid}", t, PAN, e="power3.inOut")
        self.op("ride", f"#{lid}d", t, PAN, p=f"#{lid}", e="power3.inOut")
        self.op("to", f"#{lid}d", t + PAN, 0.35, to={"opacity": 0}, e="power1.out")
        return (f'<div class="clip link w-{world}" data-start="{frame(max(0.0, t - 0.05)):.3f}" data-duration="{frame(max(0.5, end - t + 0.05)):.3f}">'
                f'<svg width="1" height="1" style="overflow:visible"><path id="{lid}" class="thread" d="M{sx:.0f} {sy:.0f} {c} {ex:.0f} {ey:.0f}"/>'
                f'<circle id="{lid}d" class="tdot" r="{self.u * 1.1:.1f}" cx="{sx:.0f}" cy="{sy:.0f}"/></svg></div>')

    def shot(self, sh: Shot, world: str, k: int, x: float, y: float, first: bool, last_in_run: bool, final: bool,
             deadline: float | None = None) -> tuple[str, str]:
        sid = self.nid("s")
        a = max(0.0, sh.start - (0.1 if first else 0.45))
        end = self.clock.duration if final else sh.end + (0.05 if last_in_run else 0.5)
        i0, s0 = len(self.ops), len(self.sounds)
        inner = getattr(self, "_" + sh.shape, self._title)(sh, sid, world)
        if deadline is not None:
            self._finish_by(i0, s0, inner, deadline - SETTLE)
        # the camera leans in while the idea holds
        self.op("ft", f"#{sid}d", sh.start + 0.3, max(0.5, sh.end - sh.start), f={"scale": 1.0}, to={"scale": 1.03}, e="none")
        if last_in_run and not final:  # the next world floods in: the idea steps out of its way
            self.leave(f"#{sid} .out", sh.end - EXIT, EXIT, stagger=0.03)
        return sid, (f'<div id="{sid}" class="clip shot w-{world}" data-start="{frame(a):.3f}" data-duration="{frame(end - a):.3f}" '
                     f'style="left:{x:.0f}px;top:{y + self.top:.0f}px;height:{self.area_h:.0f}px"><div class="drift" id="{sid}d">{inner}</div></div>')

    # -------------------------------------------------------------- an idea is complete before the camera leaves
    @staticmethod
    def _inside(html_: str, el_id: str) -> str:
        """The markup of the element with this id (its own tag to its closing tag)."""
        i = html_.find(f'id="{el_id}"')
        if i < 0:
            return ""
        i = html_.rfind("<", 0, i)
        depth = 0
        for m in re.finditer(r"<(/?)([a-zA-Z][\w-]*)[^>]*?(/?)>", html_[i:]):
            closing, tag, selfclose = m.group(1), m.group(2).lower(), m.group(3)
            if closing:
                depth -= 1
            elif not selfclose and tag not in VOID:
                depth += 1
            if depth == 0:
                return html_[i: i + m.end()]
        return html_[i:]

    def _count(self, sel: str, html_: str) -> int:
        """How many elements an op moves (for its stagger)."""
        n = 0
        for part in sel.split(","):
            toks = part.split()
            if not toks:
                continue
            scope = self._inside(html_, toks[0][1:]) if toks[0].startswith("#") else html_
            if len(toks) == 1:
                n += 1 if scope else 0
                continue
            cls = toks[-1].lstrip(".").split(".")[0]
            n += sum(1 for c in re.findall(r'class="([^"]*)"', scope) if cls in c.split())
        return max(1, n)

    def _finish_by(self, i0: int, s0: int, html_: str, done: float):
        """Every animation of the idea ends by `done`: a build that would still be running when the film moves
        on (a long quote, a chart, a count) is played faster, so the idea is always seen complete."""
        for o in self.ops[i0:]:
            if o["op"] in ("float", "set") or o.get("rep"):
                continue
            d = o.get("d", 0.0)
            st = o.get("st") or 0
            if isinstance(st, dict):
                spread = st.get("amount", 0.0)
            else:
                spread = st * (self._count(o["s"], html_) - 1)
            total = d + spread
            if o["t"] + total <= done or total <= 0:
                if o["t"] > done:
                    o["t"] = round(frame(max(0.0, done - 0.05)), 4)
                continue
            t = min(o["t"], done - 0.3)
            f = max(0.05, done - t) / total
            o["t"] = round(frame(max(0.0, t)), 4)
            if d:
                o["d"] = round(max(0.12, d * f), 3)
            if isinstance(st, dict):
                o["st"] = dict(st, amount=round(spread * f, 3))
            elif st:
                o["st"] = round(st * f, 4)
        self.sounds[s0:] = [(min(sn[0], done), *sn[1:]) for sn in self.sounds[s0:]]

    def bob(self, sel: str, t: float, end: float, amp: float = 0.9):
        """A gentle idle bob for a picture that has landed (life while the voice talks)."""
        if end - t > 1.2:
            self.op("float", sel, t, end - t, a=-self.u * amp, per=round(self.rng.uniform(2.3, 3.1), 2))

    def word_times(self, sh: Shot, words: list[str], t0: float) -> list[float]:
        """When each written word is spoken (matched to the voice), so kinetic text lands on the voice."""
        spoken = [w for w in sh.words if w.end >= t0 - 0.2]
        out, j, last = [], 0, t0
        for w in words:
            n = _nw(w)
            hit = -1
            for i in range(j, min(j + 6, len(spoken))):
                h = _nw(spoken[i].text)
                if n and (h == n or (len(n) > 3 and len(h) > 3 and h[:4] == n[:4])):
                    hit = i
                    break
            if hit >= 0:
                t = max(last + (0.06 if out else 0.0), spoken[hit].start)
                j = hit + 1
            else:
                t = last + 0.2 if out else t0
            t = min(t, sh.end - 0.45)
            out.append(t)
            last = t
        return out

    # -------------------------------------------------------------- shapes
    def _title(self, sh: Shot, sid: str, world: str) -> str:
        d = sh.data
        text = d.get("text", "")
        size = fit(text, self.W * (0.84 if self.P else 0.74), self.u * (13 if self.P else 12.5), 3 if self.P else 2)
        chapter = next((c for c in self.clock.chapters if abs(c[0] - self.clock.scene_starts[sh.scene]) < 0.05 and c[1]), None)
        n_ch = [c[0] for c in self.clock.chapters].index(chapter[0]) + 1 if chapter else 0
        kicker = f'<div class="kick out" id="{sid}k"><span class="rule" id="{sid}r"></span>{"CHAPTER " + str(n_ch).zfill(2) if chapter and world == "flood" else "&nbsp;"}</div>'
        t0 = sh.times[0] if sh.times else sh.start + 0.45
        hook = bool(d.get("hook"))
        t0 = sh.start if hook else max(sh.start + 0.25, t0 - 0.2)  # a Short's hook is there from its first frame
        self.op("ft", f"#{sid}r", t0, 0.6, f={"scaleX": 0}, to={"scaleX": 1}, e="power3.inOut")
        self.arrive(f"#{sid}k", t0, 0.6, {"opacity": 0, "x": -20}, {"opacity": 1, "x": 0})
        if hook:
            self.op("ft", f"#{sid} .wi", t0, 0.5, f={"yPercent": 60, "opacity": 0.35}, to={"yPercent": 0, "opacity": 1}, e="power3.out", st=0.04)
        else:
            self.op("ft", f"#{sid} .wi", t0 + 0.15, 0.9, f={"yPercent": 115}, to={"yPercent": 0}, e="power4.out", st=0.07)
        if d.get("key"):
            self.op("ft", f"#{sid} .key", t0 + 0.75, 0.45, f={"backgroundSize": "0% 38%"}, to={"backgroundSize": "100% 38%"}, e="power2.out")
        if world == "flood":
            self.sound(t0 + 0.2, "land", 0.7, prio=7)
        return (f'<div class="center col">{kicker}<h1 class="title out" style="font-size:{size:.0f}px;max-width:{self.W * (0.86 if self.P else 0.78):.0f}px">'
                f'{masked_words(text, d.get("key", ""))}</h1></div>')

    def _number(self, sh: Shot, sid: str, world: str) -> str:
        d = sh.data
        value = d.get("value", "")
        num = parse_number(value)
        t0 = sh.times[0] if sh.times else sh.start + 0.45
        big = fit(value, self.W * (0.86 if self.P else 0.54), self.u * (36 if self.P else 34), 1, k=0.46)
        nid = f"{sid}n"
        if num and not num.is_year:
            start_v = 0.0 if num.value > 0 else num.value
            self.op("count", f"#{nid}", t0, 1.4, a=start_v, b=num.value, dec=num.decimals, pre=num.prefix, suf=num.suffix,
                    commas=num.commas, e="power2.out")
            shown = num.format(start_v)
        else:
            shown = value
        self.arrive(f"#{nid}", t0, 0.7, {"opacity": 0, "scale": 0.82, "y": 30}, {"opacity": 1, "scale": 1, "y": 0}, "power3.out")
        self.op("ft", f"#{sid}bar", t0 + 0.2, 1.2, f={"scaleX": 0}, to={"scaleX": 1}, e="power2.out")
        kind = "money" if re.search(r"[$€£¥₹]|dollar|cent|euro|pound|rupee", value + " " + d.get("label", ""), re.I) else \
            "percent" if "%" in value or "percent" in value.lower() else "number"
        self.sound(t0 + (1.4 if num and not num.is_year else 0.1), kind, 0.9, prio=6)
        lab = ""
        if d.get("label"):
            lab = f'<div class="label out" id="{sid}l">{e(d["label"])}</div>'
            self.arrive(f"#{sid}l", t0 + 0.35, 0.6)
        badge = ""
        ic = icon_svg(d.get("icon", ""))
        if ic:
            badge = f'<div class="badge out" id="{sid}b">{ic}</div>'
            self.arrive(f"#{sid}b", t0 + 0.25, 0.7, {"opacity": 0, "scale": 0.4, "rotation": -12}, {"opacity": 1, "scale": 1, "rotation": 0}, "back.out(1.6)")
            self.op("draw", f"#{sid}b .ln", t0 + 0.35, 0.8, st=0.08)
            self.op("ft", f"#{sid}b .solid", t0 + 0.95, 0.5, f={"opacity": 0, "scale": 0.6, "transformOrigin": "50% 50%"},
                    to={"opacity": 1, "scale": 1}, e="back.out(1.4)")
            self.bob(f"#{sid}b .ico", t0 + 1.2, sh.end)
        body = (f'<div class="numwrap"><div class="big out" id="{nid}" style="font-size:{big:.0f}px">{e(shown)}</div>'
                f'<div class="bar out" id="{sid}bar"></div>{lab}</div>')
        return f'<div class="{"center col" if self.P else "center row gap"}">{badge if self.P else ""}{body}{"" if self.P else badge}</div>'

    def _items_row(self, sh: Shot, sid: str, world: str, arrows: bool) -> str:
        items = sh.data["items"]
        n = len(items)
        parts = []
        for k, it in enumerate(items):
            t = sh.times[k] if k < len(sh.times) else sh.start + 0.5 + k * 0.6
            iid = f"{sid}i{k}"
            ic = icon_svg(it.get("icon", ""))
            disc = f'<div class="disc">{ic}</div>' if ic else f'<div class="disc word">{e(it.get("label", "")[:14])}</div>'
            lift = 0 if self.P else (-1) ** k * self.u * 2.4 * (n > 2)
            parts.append(f'<div class="item out" id="{iid}" style="--lift:{lift:.0f}px">{disc}'
                         f'{"<div class=lab>" + e(it.get("label", "")) + "</div>" if ic and it.get("label") else ""}</div>')
            self.arrive(f"#{iid}", t, 0.65, {"opacity": 0, "y": 50, "scale": 0.9}, {"opacity": 1, "y": 0, "scale": 1}, "back.out(1.3)")
            if ic:
                self.op("draw", f"#{iid} .ln", t + 0.1, 0.75, st=0.06)
                self.op("ft", f"#{iid} .solid", t + 0.6, 0.45, f={"opacity": 0}, to={"opacity": 1}, e="power1.out")
            self.bob(f"#{iid} .disc", t + 0.8, sh.end)
            self.sound(t, "pop" if not arrows else "tick", 0.7, prio=3)
            if arrows and k + 1 < n:
                aid = f"{sid}a{k}"
                parts.append(f'<svg class="arrow out" id="{aid}" viewBox="0 0 100 40"><path class="ar" d="M6 20 Q50 {6 if k % 2 else 34} 88 20"/>'
                             f'<path class="ar" d="M78 11 L90 20 L78 29"/></svg>')
                ta = sh.times[k + 1] if k + 1 < len(sh.times) else t + 0.6
                self.op("draw", f"#{aid} .ar", max(t + 0.3, ta - 0.45), 0.45, st=0.25, e="power2.inOut")
                self.op("set", f"#{aid}", max(t + 0.3, ta - 0.45), to={"opacity": 1})
        return f'<div class="items {"col" if self.P else "row"} n{n}">{"".join(parts)}</div>'

    def _icons(self, sh, sid, world):
        return self._items_row(sh, sid, world, arrows=False)

    def _flow(self, sh, sid, world):
        return self._items_row(sh, sid, world, arrows=True)

    def _compare(self, sh: Shot, sid: str, world: str) -> str:
        d = sh.data
        t = list(sh.times) + [sh.start + 0.5, sh.start + 1.5]
        sides = []
        for k, key in enumerate(("left", "right")):
            it = d[key]
            pid = f"{sid}{key[0]}"
            ic = icon_svg(it.get("icon", ""))
            val = f'<div class="val">{e(it["value"])}</div>' if it.get("value") else ""
            sides.append(f'<div class="side {key} out" id="{pid}"><div class="disc">{ic}</div><div class="lab big2">{e(it.get("label", ""))}</div>{val}</div>')
            frm = {"opacity": 0, "x": -60 if k == 0 else 60} if not self.P else {"opacity": 0, "y": -50 if k == 0 else 50}
            self.arrive(f"#{pid}", t[k], 0.7, frm, {"opacity": 1, "x": 0, "y": 0})
            if ic:
                self.op("draw", f"#{pid} .ln", t[k] + 0.1, 0.7, st=0.06)
                self.op("ft", f"#{pid} .solid", t[k] + 0.55, 0.45, f={"opacity": 0}, to={"opacity": 1})
            self.sound(t[k] + 0.05, "soft", 0.55, prio=4)
        self.op("ft", f"#{sid}div", sh.start + 0.3, 0.6, f={"scaleY" if not self.P else "scaleX": 0}, to={"scaleY" if not self.P else "scaleX": 1}, e="power3.inOut")
        self.arrive(f"#{sid}vs", sh.start + 0.55, 0.5, {"opacity": 0, "scale": 0.3}, {"opacity": 1, "scale": 1}, "back.out(2)")
        self.sound(sh.start + 0.55, "pop", 0.5, prio=2)
        if d.get("winner") in ("left", "right"):
            win, lose = (f"#{sid}l", f"#{sid}r") if d["winner"] == "left" else (f"#{sid}r", f"#{sid}l")
            tw = max(t[0], t[1]) + 0.9
            if tw < sh.end - 0.8:
                self.op("to", lose, tw, 0.5, to={"opacity": 0.32, "scale": 0.92}, e="power2.out")
                self.op("to", win, tw, 0.6, to={"scale": 1.08}, e="back.out(1.6)")
                self.sound(tw - 0.45, "swell", 0.5, prio=5)
                self.sound(tw + 0.05, "land", 0.75, prio=6)
        return (f'<div class="compare {"col" if self.P else "row"}">{sides[0]}<div class="divider out" id="{sid}div"></div>'
                f'<div class="vs out" id="{sid}vs">VS</div>{sides[1]}</div>')

    def _timeline(self, sh: Shot, sid: str, world: str) -> str:
        items = sh.data["items"]
        n = len(items)
        step = self.u * (40 if not self.P else 34)
        track_len = step * (n - 1)
        parts = []
        for k, it in enumerate(items):
            t = sh.times[k] if k < len(sh.times) else sh.start + 0.5 + k
            pid = f"{sid}p{k}"
            pos = k * step
            style = f"left:{pos:.0f}px" if not self.P else f"top:{pos:.0f}px"
            parts.append(f'<div class="stop out" id="{pid}" style="{style}"><div class="dot"></div>'
                         f'<div class="yr">{e(it.get("year", ""))}</div><div class="lab">{e(it.get("label", ""))}</div></div>')
            self.arrive(f"#{pid} .dot", t, 0.5, {"scale": 0}, {"scale": 1}, "back.out(2.2)")
            self.arrive(f"#{pid} .yr", t + 0.08, 0.6, {"opacity": 0, "y": 30}, {"opacity": 1, "y": 0})
            self.arrive(f"#{pid} .lab", t + 0.2, 0.6, {"opacity": 0, "y": 20}, {"opacity": 1, "y": 0})
            self.sound(t, "tick", 0.7, prio=3)
            # the camera travels along the line to the date being named
            shift = -(pos - track_len / 2)
            prop = "x" if not self.P else "y"
            if k == 0:
                self.op("set", f"#{sid}trk", sh.start, to={prop: shift})
            else:
                self.op("to", f"#{sid}trk", t - 0.45, 0.8, to={prop: shift}, e="power2.inOut")
                self.sound(t - 0.45 + 0.4, "soft", 0.3, prio=2, align="peak")
        line_t = sh.times[0] - 0.4 if sh.times else sh.start + 0.3
        self.op("ft", f"#{sid}ln", max(sh.start + 0.2, line_t), max(1.0, (sh.times[-1] if sh.times else line_t + 2) - line_t + 0.6),
                f={"scaleX" if not self.P else "scaleY": 0}, to={"scaleX" if not self.P else "scaleY": 1}, e="power1.inOut")
        ln_style = f"width:{track_len + step:.0f}px;left:{-step / 2:.0f}px" if not self.P else f"height:{track_len + step:.0f}px;top:{-step / 2:.0f}px"
        return (f'<div class="timeline {"v" if self.P else "h"} out"><div class="track" id="{sid}trk" style="--len:{track_len:.0f}px">'
                f'<div class="tline" id="{sid}ln" style="{ln_style}"></div>{"".join(parts)}</div></div>')

    def _bars(self, sh: Shot, sid: str, world: str) -> str:
        items = sh.data["items"]
        vals = []
        for it in items:
            num = parse_number(it.get("value", ""))
            vals.append(abs(num.value) if num else 0.0)
        top = max(vals) or 1.0
        n = len(items)
        cols = []
        for k, (it, v) in enumerate(zip(items, vals)):
            t = sh.times[k] if k < len(sh.times) else sh.start + 0.6 + k * 0.5
            bid = f"{sid}b{k}"
            h = max(0.04, v / top)
            num = parse_number(it.get("value", ""))
            cols.append(f'<div class="col1 out"><div class="bval" id="{bid}v">{e(it.get("value", ""))}</div>'
                        f'<div class="barbox"><div class="bar1 {"max" if v == top else ""}" id="{bid}" style="height:{h * 100:.1f}%"></div></div>'
                        f'<div class="lab">{e(it.get("label", ""))}</div></div>')
            self.op("ft", f"#{bid}", t, 0.9, f={"scaleY": 0}, to={"scaleY": 1}, e="power3.out")
            self.arrive(f"#{bid}v", t + 0.25, 0.5, {"opacity": 0, "y": 16}, {"opacity": 1, "y": 0})
            if num:
                self.op("count", f"#{bid}v", t, 0.9, a=0, b=num.value, dec=num.decimals, pre=num.prefix, suf=num.suffix, commas=num.commas, e="power3.out")
            self.sound(t + 0.05, "pop", 0.55 + 0.1 * k / max(1, n - 1), prio=3)
        title = f'<div class="ctitle out" id="{sid}t">{e(sh.data.get("title", ""))}</div>' if sh.data.get("title") else ""
        if title:
            self.arrive(f"#{sid}t", sh.start + 0.3, 0.6)
        self.op("ft", f"#{sid}base", sh.start + 0.25, 0.6, f={"scaleX": 0}, to={"scaleX": 1}, e="power3.inOut")
        return f'<div class="chart col">{title}<div class="bars n{n}">{"".join(cols)}</div><div class="base out" id="{sid}base"></div></div>'

    def _trend(self, sh: Shot, sid: str, world: str) -> str:
        d = sh.data
        up = d.get("direction", "up") == "up"
        w, h = (self.W * 0.7, self.area_h * 0.5) if not self.P else (self.W * 0.82, self.area_h * 0.42)
        pts = []
        rng = random.Random(len(d.get("title", "")) + 7)
        for i in range(31):
            p = i / 30
            base = p ** 1.7 if up else 1 - p ** 0.75
            wig = 0.05 * math.sin(p * 13 + rng.uniform(0, 3)) + 0.03 * math.sin(p * 29 + rng.uniform(0, 3))
            y = h - h * (0.08 + 0.8 * min(1, max(0, base + wig * (1 - p * 0.6))))
            pts.append((w * p, y))
        dpath = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts)
        area = dpath + f" L{w:.1f} {h:.1f} L0 {h:.1f} Z"
        t0 = sh.times[0] if sh.times else sh.start + 0.5
        t0 = max(sh.start + 0.5, t0 - 0.3)
        self.op("ft", f"#{sid}ax", sh.start + 0.2, 0.6, f={"opacity": 0}, to={"opacity": 1})
        self.op("draw", f"#{sid}ln", t0, 1.8, e="power1.inOut")
        self.op("ride", f"#{sid}dot", t0, 1.8, p=f"#{sid}ln", e="power1.inOut")
        self.op("ft", f"#{sid}ar", t0 + 0.9, 0.9, f={"opacity": 0}, to={"opacity": 1}, e="power1.out")
        self.sound(t0 - 0.2, "swell", 0.45, prio=4)
        lab = ""
        if d.get("label"):
            lab = f'<div class="tlab out" id="{sid}lab" style="left:{pts[-1][0]:.0f}px;top:{pts[-1][1]:.0f}px">{"&#9650;" if up else "&#9660;"} {e(d["label"])}</div>'
            self.arrive(f"#{sid}lab", t0 + 1.75, 0.6, {"opacity": 0, "scale": 0.6}, {"opacity": 1, "scale": 1}, "back.out(2)")
            self.sound(t0 + 1.8, "pop", 0.75, prio=5)
        title = f'<div class="ctitle out" id="{sid}t">{e(d.get("title", ""))}</div>' if d.get("title") else ""
        if title:
            self.arrive(f"#{sid}t", sh.start + 0.3, 0.6)
        colour = "var(--hi)" if up else "#ff5a4f"
        return (f'<div class="chart col">{title}<div class="plot out" style="width:{w:.0f}px;height:{h:.0f}px">'
                f'<svg width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.0f} {h:.0f}" style="overflow:visible">'
                f'<defs><linearGradient id="{sid}g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{colour}" stop-opacity=".38"/>'
                f'<stop offset="1" stop-color="{colour}" stop-opacity="0"/></linearGradient></defs>'
                f'<g id="{sid}ax" class="axes"><line x1="0" y1="{h:.0f}" x2="{w:.0f}" y2="{h:.0f}"/><line x1="0" y1="0" x2="0" y2="{h:.0f}"/></g>'
                f'<path id="{sid}ar" d="{area}" fill="url(#{sid}g)"/>'
                f'<path id="{sid}ln" class="trendline" d="{dpath}" style="stroke:{colour}"/>'
                f'<circle id="{sid}dot" class="head" r="{self.u * 1.1:.1f}" style="fill:{colour}"/></svg>{lab}</div></div>')

    def _myth(self, sh: Shot, sid: str, world: str) -> str:
        d = sh.data
        t = list(sh.times) + [sh.start + 0.5, sh.start + 2.5]
        size = fit(max(d["wrong"], d["right"], key=len), self.W * (0.84 if self.P else 0.7), self.u * 8.5, 2)
        self.arrive(f"#{sid}w", t[0], 0.6, {"opacity": 0, "y": 30}, {"opacity": 1, "y": 0})
        self.arrive(f"#{sid}tag1", t[0], 0.5, {"opacity": 0, "scale": 0.5}, {"opacity": 1, "scale": 1}, "back.out(2)")
        ts = t[0] + 0.9
        self.op("ft", f"#{sid}x", ts, 0.35, f={"scaleX": 0}, to={"scaleX": 1}, e="power4.out")
        self.op("to", f"#{sid}w", ts + 0.2, 0.5, to={"opacity": 0.38}, e="power1.out")
        self.sound(ts + 0.05, "strike", 0.7, prio=5)
        tr = max(t[1], ts + 0.6)
        self.arrive(f"#{sid}tag2", tr, 0.5, {"opacity": 0, "scale": 0.5}, {"opacity": 1, "scale": 1}, "back.out(2)")
        self.op("ft", f"#{sid}r .wi", tr + 0.05, 0.8, f={"yPercent": 115}, to={"yPercent": 0}, e="power4.out", st=0.05)
        self.sound(tr, "pop", 0.7, prio=4)
        return (f'<div class="myth col center"><div class="mrow out"><span class="tag bad" id="{sid}tag1">MYTH</span>'
                f'<div class="mtext" id="{sid}w" style="font-size:{size:.0f}px">{e(d["wrong"])}<span class="strike" id="{sid}x"></span></div></div>'
                f'<div class="mrow out"><span class="tag good" id="{sid}tag2">FACT</span>'
                f'<div class="mtext right" id="{sid}r" style="font-size:{size:.0f}px">{masked_words(d["right"])}</div></div></div>')

    def _quote(self, sh: Shot, sid: str, world: str) -> str:
        d = sh.data
        text = d.get("text", "")
        size = fit(text, self.W * (0.82 if self.P else 0.68), self.u * 7.6, 5 if self.P else 3, floor=self.u * 4.2)
        t0 = sh.times[0] if sh.times else sh.start + 0.45
        self.arrive(f"#{sid}m", t0 - 0.2, 0.7, {"opacity": 0, "scale": 0.6, "y": 30}, {"opacity": 1, "scale": 1, "y": 0}, "back.out(1.5)")
        words = len(text.split())
        span = min(2.6, max(0.8, words * 0.11))
        self.op("ft", f"#{sid}q .wi", t0, 0.7, f={"yPercent": 110, "opacity": 0}, to={"yPercent": 0, "opacity": 1}, e="power3.out", st=span / max(1, words))
        self.sound(t0, "soft", 0.4, prio=2)
        by = ""
        if d.get("by"):
            by = f'<div class="by out" id="{sid}by">— {e(d["by"])}</div>'
            self.arrive(f"#{sid}by", t0 + span + 0.3, 0.6, {"opacity": 0, "x": 30}, {"opacity": 1, "x": 0})
        return (f'<div class="quote col"><div class="qmark out" id="{sid}m">&ldquo;</div>'
                f'<div class="qtext out" id="{sid}q" style="font-size:{size:.0f}px">{masked_words(text)}</div>{by}</div>')

    def _ring(self, sh: Shot, sid: str, world: str, cycle: bool) -> str:
        d = sh.data
        items = d["items"]
        n = len(items)
        rx = self.W * 0.3 if not self.P else self.W * 0.3
        ry = self.area_h * (0.29 if not self.P else 0.27)
        if cycle and not self.P:
            rx = self.W * 0.22
        cx, cy = 0.0, 0.0
        spin = 0 if n % 2 else 180 / n
        parts, paths = [], []
        pos = []
        for k in range(n):
            a = math.radians(-90 + 360 * k / n + spin)
            pos.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        offs: list[float] = []
        if not cycle:  # no picture may touch the hub: push it out (upright frames push up or down)
            u = self.u
            hub_w = _est(d.get("center", ""), u * 5.4) / 2 + u * 4 + u * 2
            hub_h = u * 4.6 + u * 2
            disc = u * 9.5
            lim = self.area_h / 2 - disc - u * 6
            moved = []
            for (x, y), it in zip(pos, items):
                off = 0.0
                lab_w = 0.0
                if it.get("label") and icon_svg(it.get("icon", "")):
                    w = _est(it["label"], u * 4)
                    lines = max(1, math.ceil(w / (u * 44) - 0.15))  # the estimate runs a little wide
                    lab_w = min(w, u * 44)
                    off = (lines * u * 4 * 1.15 + u * 1.6) / 2  # the label shifts the picture off the node's centre
                offs.append(off)
                xmax = self.W / 2 - max(disc, lab_w / 2) - u * 2
                x = max(-xmax, min(xmax, x))
                for _ in range(60):
                    dy = y + (off if y < -u else -off)  # the picture's centre
                    if abs(x) > hub_w + disc or abs(dy) > hub_h + disc:
                        break
                    if self.P:
                        y += (1 if y >= 0 else -1) * u
                    else:
                        x, y = x * 1.03, y * 1.03
                moved.append((x, max(-lim, min(lim, y))))
            pos = moved
        for k, it in enumerate(items):
            x, y = pos[k]
            t = sh.times[k] if k < len(sh.times) else sh.start + 0.6 + k * 0.6
            iid = f"{sid}i{k}"
            ic = icon_svg(it.get("icon", ""))
            up = y < -self.u  # labels of upper nodes sit above their picture, away from the hub
            parts.append(f'<div class="node out{" up" if up else ""}" id="{iid}" style="left:calc(50% + {x:.0f}px);top:calc(50% + {y:.0f}px)"><div class="disc sm">{ic or e(it.get("label", "")[:10])}</div>'
                         f'<div class="lab">{e(it.get("label", "")) if ic else ""}</div></div>')
            self.arrive(f"#{iid}", t, 0.6, {"opacity": 0, "scale": 0.5}, {"opacity": 1, "scale": 1}, "back.out(1.8)")
            if ic:
                self.op("draw", f"#{iid} .ln", t + 0.1, 0.6, st=0.05)
                self.op("ft", f"#{iid} .solid", t + 0.5, 0.4, f={"opacity": 0}, to={"opacity": 1})
            self.sound(t, "pop", 0.6, prio=3)
            if cycle:
                x2, y2 = pos[(k + 1) % n]
                a0 = math.atan2(y, x)
                a1 = math.atan2(y2, x2)
                if a1 <= a0:
                    a1 += 2 * math.pi
                arc = [(rx * math.cos(a0 + (a1 - a0) * s), ry * math.sin(a0 + (a1 - a0) * s)) for s in [0.24 + 0.52 * i / 16 for i in range(17)]]
                pid = f"{sid}c{k}"
                paths.append(f'<path id="{pid}" class="ring" d="M{" L".join(f"{px:.1f} {py:.1f}" for px, py in arc)}" marker-end="url(#{sid}ah)"/>')
                self.op("draw", f"#{pid}", t + 0.35, 0.6, e="power2.inOut")
            else:  # a spoke from the edge of the hub to the edge of the picture (never through a label)
                pid = f"{sid}c{k}"
                lab_off = offs[k]
                dx, dy = x, y + (lab_off if up else -lab_off)
                dist = math.hypot(dx, dy) or 1.0
                ux, uy = dx / dist, dy / dist
                hub_w = _est(d.get("center", ""), self.u * 5.4) / 2 + self.u * 4
                hub_h = self.u * 4.6
                r0 = 1 / math.sqrt((ux / hub_w) ** 2 + (uy / hub_h) ** 2) + self.u * 1.5
                r1 = dist - self.u * 9.5 - self.u * 1.5
                if r1 - r0 > self.u * 3:
                    paths.append(f'<path id="{pid}" class="ring" d="M{ux * r0:.1f} {uy * r0:.1f} L{ux * r1:.1f} {uy * r1:.1f}"/>')
                    self.op("draw", f"#{pid}", t - 0.25, 0.4, e="power2.out")
        hub = ""
        if not cycle:
            hub = f'<div class="hub out" id="{sid}hub">{e(d.get("center", ""))}</div>'
            self.arrive(f"#{sid}hub", sh.start + 0.35, 0.6, {"opacity": 0, "scale": 0.6}, {"opacity": 1, "scale": 1}, "back.out(1.7)")
            self.sound(sh.start + 0.4, "pop", 0.5, prio=3)
        svg = (f'<svg class="links" viewBox="{-self.W / 2:.0f} {-self.area_h / 2:.0f} {self.W:.0f} {self.area_h:.0f}" width="{self.W:.0f}" height="{self.area_h:.0f}">'
               f'<defs><marker id="{sid}ah" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">'
               f'<path d="M0 0 L10 5 L0 10 z" class="ahead"/></marker></defs>{"".join(paths)}</svg>')
        return f'<div class="ringwrap out">{svg}{hub}{"".join(parts)}</div>'

    def _cycle(self, sh, sid, world):
        return self._ring(sh, sid, world, cycle=True)

    def _mindmap(self, sh, sid, world):
        return self._ring(sh, sid, world, cycle=False)


    # -------------------------------------------------------------- story shapes
    def _kinetic(self, sh: Shot, sid: str, world: str) -> str:
        """The sentence's own words, landing on the voice one by one, with its key word marked."""
        d = sh.data
        words = d.get("text", "").split()
        key = _nw(d.get("key", ""))
        ic = icon_svg(d.get("icon", ""))
        variant = self.kin_n % 3
        self.kin_n += 1
        pal = self.pal[world]
        t0 = sh.times[0] if sh.times else sh.start + 0.4
        times = self.word_times(sh, words, t0)
        text = " ".join(words)
        if self.P:
            size = fit(text, self.W * 0.84, self.u * 11, 4, k=0.6)
        else:
            size = fit(text, self.W * (0.54 if ic else 0.8), self.u * (9.5 if ic else 11), 3, k=0.6)
        spans, marked = [], False
        for k, (w, t) in enumerate(zip(words, times)):
            hot = bool(key) and not marked and _nw(w) == key
            marked = marked or hot
            wid = f"{sid}w{k}"
            spans.append(f'<span class="wm"><span class="wi{(" key v" + str(variant)) if hot else ""}" id="{wid}">{e(w)}</span></span>')
            self.op("ft", f"#{wid}", t - 0.04, 0.5, f={"yPercent": 112, "rotation": 5}, to={"yPercent": 0, "rotation": 0}, e="power3.out")
            if hot:
                if variant == 0:
                    self.op("ft", f"#{wid}", t + 0.3, 0.4, f={"backgroundSize": "0% 100%", "color": pal["fg"]},
                            to={"backgroundSize": "100% 100%", "color": pal["on_hi"]}, e="power2.out")
                elif variant == 1:
                    self.op("ft", f"#{wid}", t + 0.3, 0.45, f={"backgroundSize": "0% 0.1em"}, to={"backgroundSize": "100% 0.1em"}, e="power2.out")
                else:
                    self.op("ft", f"#{wid}", t + 0.3, 0.45, f={"backgroundSize": "0% 20%", "color": pal["fg"]},
                            to={"backgroundSize": "100% 20%", "color": pal["hi_text"]}, e="power2.out")
                self.sound(t + 0.3, "pop", 0.45, prio=3)
        disc = ""
        if ic:
            disc = f'<div class="kdisc out" id="{sid}i">{ic}</div>'
            self.arrive(f"#{sid}i", t0 - 0.15, 0.7, {"opacity": 0, "scale": 0.5, "rotation": -10}, {"opacity": 1, "scale": 1, "rotation": 0}, "back.out(1.6)")
            self.op("draw", f"#{sid}i .ln", t0, 0.8, st=0.06)
            self.op("ft", f"#{sid}i .solid", t0 + 0.6, 0.45, f={"opacity": 0}, to={"opacity": 1})
            self.bob(f"#{sid}i .ico", t0 + 1.0, sh.end)
        body = f'<div class="ktext out" style="font-size:{size:.0f}px;max-width:{self.W * (0.86 if self.P else (0.56 if ic else 0.82)):.0f}px">{" ".join(spans)}</div>'
        if self.P:
            return f'<div class="kin col center">{disc}{body}</div>'
        return f'<div class="kin {"row" if ic else "solo center"}">{disc}{body}</div>'

    def _transfer(self, sh: Shot, sid: str, world: str) -> str:
        """Something moves from one side to the other (money paid, lent, sent, invested...): tokens travel."""
        d = sh.data
        u, W, Ah = self.u, self.W, self.area_h
        t = list(sh.times) + [sh.start + 0.5, sh.start + 1.1, sh.start + 1.7]
        ta = t[0]
        tb = max(t[1], ta + 0.45)
        tm = min(max(t[2], tb + 0.5), max(tb + 0.3, sh.end - 1.4))
        if self.P:
            ax, ay, bx, by = 0.0, -Ah * 0.27, 0.0, Ah * 0.27
            path = f"M{ax + u * 3:.0f} {ay + u * 13:.0f} Q{W * 0.3:.0f} 0 {bx + u * 3:.0f} {by - u * 13:.0f}"
            lx, ly = -W * 0.2, 0.0
        else:
            ax, ay, bx, by = -W * 0.3, 0.0, W * 0.3, 0.0
            cy = -Ah * 0.3
            path = f"M{ax + u * 13:.0f} {ay - u * 3:.0f} Q0 {cy:.0f} {bx - u * 13:.0f} {by - u * 3:.0f}"
            lx, ly = 0.0, cy / 2 - u * 9
        anchors = []
        for key, (x, y), tt in (("a", (ax, ay), ta), ("b", (bx, by), tb)):
            it = d[key]
            aid = f"{sid}{key}"
            ic = icon_svg(it.get("icon", ""))
            anchors.append(f'<div class="anc out" id="{aid}" style="left:calc(50% + {x:.0f}px);top:calc(50% + {y:.0f}px)">'
                           f'<div class="disc">{ic or e(it.get("label", "")[:12])}</div><div class="alab">{e(it.get("label", "")) if ic else ""}</div></div>')
            self.arrive(f"#{aid}", tt, 0.6, {"opacity": 0, "scale": 0.5}, {"opacity": 1, "scale": 1}, "back.out(1.7)")
            if ic:
                self.op("draw", f"#{aid} .ln", tt + 0.1, 0.7, st=0.06)
                self.op("ft", f"#{aid} .solid", tt + 0.55, 0.4, f={"opacity": 0}, to={"opacity": 1})
            self.sound(tt, "pop", 0.6, prio=3)
        pid = f"{sid}p"
        self.op("draw", f"#{pid}", tm - 0.3, 0.6, e="power2.inOut")
        token = d.get("token") or "coin"
        tok_ic = icon_svg(token, fill=False) or icon_svg("coin", fill=False)
        n, travel, gap = 4, 1.15, 0.45
        loops = max(0, int((sh.end - 0.3 - tm - travel) // (n * gap)))
        toks = []
        for i in range(n):
            tid = f"{sid}t{i}"
            toks.append(f'<div class="token" id="{tid}">{tok_ic}</div>')
            self.op("rideg", f"#{tid}", tm + i * gap, travel, p=f"#{pid}", rep=loops, rd=round(n * gap - travel, 3), e="power1.inOut")
        money = bool(re.search(r"coin|cash|money|dollar|euro|pound|rupee|yen|bitcoin|currency|pig|wallet|receipt|credit", token + " " + d.get("label", ""), re.I))
        self.sound(tm - 0.2, "soft", 0.4, prio=3, align="peak")
        self.op("to", f"#{sid}b", tm + travel - 0.05, 0.18, to={"scale": 1.12}, e="power2.out")
        self.op("to", f"#{sid}b", tm + travel + 0.13, 0.3, to={"scale": 1.0}, e="power2.inOut")
        self.sound(tm + travel, "money" if money else "pop", 0.7, prio=5)
        pill = ""
        if d.get("label"):
            pill = f'<div class="pill out" id="{sid}lab" style="left:calc(50% + {lx:.0f}px);top:calc(50% + {ly:.0f}px)">{e(d["label"])}</div>'
            self.arrive(f"#{sid}lab", tm, 0.5, {"opacity": 0, "scale": 0.6}, {"opacity": 1, "scale": 1}, "back.out(2)")
        svg = (f'<svg class="links" viewBox="{-W / 2:.0f} {-Ah / 2:.0f} {W:.0f} {Ah:.0f}" width="{W:.0f}" height="{Ah:.0f}">'
               f'<path id="{pid}" class="ring" d="{path}"/></svg>')
        return f'<div class="xfer out{" v" if self.P else ""}">{svg}{"".join(anchors)}{pill}{"".join(toks)}</div>'

    def _multiply(self, sh: Shot, sid: str, world: str) -> str:
        """One becomes many: a single picture splits into a crowd (millions of people, more and more...)."""
        d = sh.data
        name = d.get("icon") or "users"
        ic = icon_svg(name)
        t0 = sh.times[0] if sh.times else sh.start + 0.4
        tm = min(t0 + 0.9, max(t0 + 0.4, sh.end - 1.6))
        cols, rows = (8, 3) if not self.P else (5, 5)
        box_w, box_h = (self.W * 0.6, self.area_h * 0.4) if not self.P else (self.W * 0.78, self.area_h * 0.42)
        cell = min(box_w / cols, box_h / rows)
        mini = icon_svg(name, fill=True)
        hot = set(self.rng.sample(range(cols * rows), max(1, cols * rows // 5)))  # a few stand out from the crowd
        minis = "".join(f'<div class="mini{" hot" if i in hot else ""}" style="width:{cell:.0f}px;height:{cell:.0f}px">{mini}</div>'
                        for i in range(cols * rows))
        self.arrive(f"#{sid}h", t0, 0.6, {"opacity": 0, "scale": 0.4}, {"opacity": 1, "scale": 1}, "back.out(1.7)")
        self.op("draw", f"#{sid}h .ln", t0 + 0.1, 0.6, st=0.05)
        self.op("ft", f"#{sid}h .solid", t0 + 0.4, 0.35, f={"opacity": 0}, to={"opacity": 1})
        self.op("to", f"#{sid}h", tm, 0.35, to={"scale": 0.25, "opacity": 0}, e="power2.in")
        self.op("ft", f"#{sid}g .mini", tm + 0.15, 0.45, f={"scale": 0, "opacity": 0}, to={"scale": 1, "opacity": 1}, e="back.out(2.2)",
                st={"grid": [rows, cols], "from": "center", "amount": 0.9})
        self.sound(t0, "pop", 0.55, prio=3)
        self.sound(tm + 0.1, "swell", 0.45, prio=4, align="peak")
        self.sound(tm + 0.2, "pop", 0.55, prio=4)
        value = d.get("value", "")
        num = parse_number(value) if value else None
        val = ""
        if value:
            vid = f"{sid}v"
            if num and not num.is_year:
                self.op("count", f"#{vid}", tm + 0.2, 1.3, a=0, b=num.value, dec=num.decimals, pre=num.prefix, suf=num.suffix, commas=num.commas, e="power2.out")
                shown = num.format(0)
            else:
                shown = value
            val = f'<div class="mval" id="{vid}">{e(shown)}</div>'
            self.sound(tm + 1.5, "number", 0.75, prio=5)
        lab = f'<div class="mlab">{e(d.get("label", ""))}</div>' if d.get("label") else ""
        row = ""
        if val or lab:
            row = f'<div class="mrow2 out" id="{sid}r">{val}{lab}</div>'
            self.arrive(f"#{sid}r", tm + 0.2, 0.6)
        self.bob(f"#{sid}g", tm + 1.4, sh.end, amp=0.6)
        return (f'<div class="mult col"><div class="gridwrap out"><div class="mgrid" id="{sid}g" style="grid-template-columns:repeat({cols},{cell:.0f}px)">{minis}</div>'
                f'<div class="disc hero" id="{sid}h">{ic}</div></div>{row}</div>')

    def _waffle(self, sh, sid, world):
        value = int(sh.data["value"].strip("% "))
        label = sh.data.get("label", "")
        t = sh.times[0] if sh.times else sh.start + 0.25
        cells = "".join(f'<i class="{"lit" if k < value else "dim"}"></i>' for k in range(100))
        self.arrive(f"#{sid} .waffle", sh.start, 0.42)
        self.arrive(f"#{sid} .lit", t, 0.32, {"scale": 0, "opacity": 0}, {"scale": 1, "opacity": 1},
                    stagger={"amount": 0.65})
        self.op("count", f"#{sid} .percent", t, 0.9, a=0, b=value, suf="%", e="power1.inOut")
        size = fit(label, self.u * 67, self.u * 6, 3)
        return (f'<div class="waffle out {"col" if self.P else "row"}"><div class="cells">{cells}</div>'
                f'<div><div class="percent">{value}%</div>'
                f'<div class="metric-note" style="font-size:{size:.1f}px">{e(label)}</div></div></div>')

    def _split(self, sh, sid, world):
        panels = []
        for k, key in enumerate(("left", "right")):
            data = sh.data[key]
            icon = icon_svg(data.get("icon"), fill=False)
            label, value = data.get("label", ""), data.get("value", "")
            size = fit(label, self.u * 54, self.u * 6.4, 2, k=0.62)
            metric = fit(value, self.u * 55, self.u * 8.6, 1, k=0.64)
            t = sh.times[k] if k < len(sh.times) else sh.start + k * 0.6
            pid = f"{sid}panel{k}"
            panels.append(f'<div id="{pid}" class="split-card out">{icon}'
                          f'<div style="font-size:{size:.1f}px">{e(label)}</div>'
                          f'<strong style="font-size:{metric:.1f}px">{e(value)}</strong></div>')
            self.arrive(f"#{pid}", t, 0.65, {"opacity": 0, "x": self.u * (14 if k else -14), "rotation": 3 if k else -3},
                        {"opacity": 1, "x": 0, "rotation": 0})
            if icon:
                self.op("draw", f"#{pid} .ln", t + 0.1, 0.56, st=0.04)
        return f'<div class="contrast-pair {"col" if self.P else "row"}">{"".join(panels)}</div>'

    def _circuit(self, sh, sid, world):
        items = sh.data["items"]
        u = self.u
        nodes = []
        for k, item in enumerate(items):
            at = sh.times[k] if k < len(sh.times) else sh.start + 0.5 * k
            nid = f"{sid}node{k}"
            if k:
                path = "M12 0 V100" if self.P else "M0 12 H100"
                vb = "0 0 24 100" if self.P else "0 0 100 24"
                nodes.append(f'<svg class="wire" viewBox="{vb}"><path id="{nid}p" d="{path}"/>'
                             f'<circle id="{nid}c" r="9"/></svg>')
                start = max(sh.start, at - 0.48)
                self.op("draw", f"#{nid}p", start, 0.48)
                self.op("ride", f"#{nid}c", start, 0.48, p=f"#{nid}p", e="power2.inOut")
                self.arrive(f"#{nid}c", start, 0.12, {"opacity": 0}, {"opacity": 1})
                self.leave(f"#{nid}c", start + 0.42, 0.15, {"opacity": 0})
            icon = icon_svg(item.get("icon"), fill=False)
            label = item.get("label", "")
            size = fit(label, u * (53 if self.P else 27), u * 4.5, 2, k=0.64, floor=u * 1.6)
            nodes.append(f'<div class="stage out" id="{nid}">{icon}'
                         f'<div style="font-size:{size:.1f}px">{e(label)}</div></div>')
            self.arrive(f"#{nid}", at, 0.5, {"opacity": 0, "scale": 0.8}, {"opacity": 1, "scale": 1})
            if icon:
                self.op("draw", f"#{nid} .ln", at + 0.05, 0.45)
        return f'<div class="circuit out {"col" if self.P else "row"}">{"".join(nodes)}</div>'

    def _focus(self, sh, sid, world):
        text = sh.data["text"]
        key = sh.data.get("key", "")
        size = fit(text, self.W * 0.71, self.u * (9.2 if self.P else 10.5), 4 if self.P else 3, k=0.62)
        t = sh.times[0] if sh.times else sh.start + 0.2
        self.arrive(f"#{sid} .finder", sh.start, 0.46, {"scale": 1.22, "opacity": 0}, {"scale": 1, "opacity": 1})
        self.arrive(f"#{sid} .wi", t, 0.48, {"yPercent": 120}, {"yPercent": 0}, stagger=0.065)
        self.arrive(f"#{sid} .key", t + 0.32, 0.6, {"backgroundSize": "0% 100%"}, {"backgroundSize": "100% 100%"})
        return (f'<div class="finder out" style="font-size:{size:.1f}px">'
                f'<div>{masked_words(text, key)}</div></div>')

    def _donut(self, sh: Shot, sid: str, world: str) -> str:
        """A share of the whole: the ring fills to the number while it counts."""
        d = sh.data
        num = parse_number(d.get("value", ""))
        frac = max(0.02, min(1.0, (num.value / 100) if num else 0.5))
        t0 = sh.times[0] if sh.times else sh.start + 0.4
        R = self.u * (17 if not self.P else 24)
        sw = self.u * 4.2
        size = 2 * R + sw
        self.op("ft", f"#{sid}bg", sh.start + 0.15, 0.6, f={"opacity": 0, "scale": 0.8, "transformOrigin": "50% 50%"}, to={"opacity": 1, "scale": 1})
        self.op("draw", f"#{sid}a", t0, 1.4, e="power2.out", fr=round(frac, 4))
        if num:
            self.op("count", f"#{sid}v", t0, 1.4, a=0, b=num.value, dec=num.decimals, pre=num.prefix, suf=num.suffix, commas=num.commas, e="power2.out")
            shown = num.format(0)
        else:
            shown = d.get("value", "")
        self.sound(t0, "tick", 0.5, prio=3)
        self.sound(t0 + 1.4, "percent", 0.8, prio=5)
        lab = ""
        if d.get("label"):
            lab = f'<div class="dlab out" id="{sid}l">{e(d["label"])}</div>'
            self.arrive(f"#{sid}l", t0 + 0.3, 0.6, {"opacity": 0, "x": 0 if self.P else 40, "y": 30 if self.P else 0}, {"opacity": 1, "x": 0, "y": 0})
        ring = (f'<div class="dwrap out" style="width:{size:.0f}px;height:{size:.0f}px">'
                f'<svg width="{size:.0f}" height="{size:.0f}" viewBox="0 0 {size:.0f} {size:.0f}">'
                f'<circle id="{sid}bg" class="dbg" cx="{size / 2:.0f}" cy="{size / 2:.0f}" r="{R:.0f}" style="stroke-width:{sw:.0f}px"/>'
                f'<circle id="{sid}a" class="darc" cx="{size / 2:.0f}" cy="{size / 2:.0f}" r="{R:.0f}" style="stroke-width:{sw:.0f}px"/></svg>'
                f'<div class="dval" id="{sid}v" style="font-size:{R * 0.62:.0f}px">{e(shown)}</div></div>')
        return f'<div class="donut {"col" if self.P else "row"}">{ring}{lab}</div>'

    def _checklist(self, sh: Shot, sid: str, world: str) -> str:
        """Requirements or steps ticked off one by one as the voice names them."""
        d = sh.data
        rows = []
        for k, it in enumerate(d["items"]):
            t = sh.times[k] if k < len(sh.times) else sh.start + 0.5 + k * 0.7
            rid = f"{sid}c{k}"
            rows.append(f'<div class="crow out" id="{rid}"><div class="cbox"><svg viewBox="0 0 24 24"><path class="ck" d="M5 12.5 L10 17 L19 7"/></svg></div>'
                        f'<div class="clab">{e(it.get("label", ""))}</div></div>')
            self.arrive(f"#{rid}", t, 0.55, {"opacity": 0, "x": -50}, {"opacity": 1, "x": 0})
            self.op("draw", f"#{rid} .ck", t + 0.3, 0.35, e="power2.out")
            self.sound(t + 0.32, "tick", 0.7, prio=3)
        title = ""
        if d.get("title"):
            title = f'<div class="ctitle out" id="{sid}t">{e(d["title"])}</div>'
            self.arrive(f"#{sid}t", sh.start + 0.3, 0.6)
        return f'<div class="check col">{title}{"".join(rows)}</div>'

    # -------------------------------------------------------------- output
    def css(self) -> str:
        u = self.u
        worlds = "\n".join(
            f".w-{name} {{ --fg:{p['fg']}; --muted:{p['muted']}; --line:{p['line']}; --hi:{p['hi']}; --hi-text:{p['hi_text']}; --on-hi:{p['on_hi']}; --bg:{p['bg']}; color: var(--fg); }}"
            for name, p in self.pal.items())
        return CSS % {"w": self.W, "h": self.H, "u": u, "worlds": worlds}


CSS = """
@font-face { font-family: "PB"; src: url("assets/Poppins-Bold.ttf"); font-weight: 700; }
@font-face { font-family: "PS"; src: url("assets/Poppins-SemiBold.ttf"); font-weight: 600; }
@font-face { font-family: "AN"; src: url("assets/Anton-Regular.ttf"); }
html, body { margin: 0; background: #0d1016; }
#root { position: relative; width: %(w)dpx; height: %(h)dpx; overflow: hidden; background: #0d1016; --u: %(u).2fpx;
  font-family: "PS", sans-serif; }
%(worlds)s
.ground { position: absolute; inset: 0; overflow: hidden; }
.pattern { position: absolute; inset: -10%%; opacity: .5;
  background-image: radial-gradient(circle, rgba(255,255,255,.075) calc(var(--u) * .16), transparent calc(var(--u) * .2));
  background-size: calc(var(--u) * 4.2) calc(var(--u) * 4.2); }
.pattern.p-paper { background-image: radial-gradient(circle, rgba(0,0,0,.07) calc(var(--u) * .16), transparent calc(var(--u) * .2)); }
.pattern.p-flood { background-image: repeating-linear-gradient(115deg, rgba(255,255,255,.06) 0 calc(var(--u) * .3), transparent calc(var(--u) * .3) calc(var(--u) * 3)); }
.glow { position: absolute; width: 70%%; height: 90%%; left: 30%%; top: 5%%; border-radius: 50%%;
  background: radial-gradient(closest-side, rgba(255,255,255,.07), rgba(255,255,255,0)); }
.shot { position: absolute; width: %(w)dpx; display: flex; align-items: center; justify-content: center; }
.drift { width: 100%%; height: 100%%; display: flex; align-items: center; justify-content: center; transform-origin: 50%% 50%%; }
.center { display: flex; align-items: center; justify-content: center; text-align: center; }
.col { display: flex; flex-direction: column; align-items: center; }
.row { display: flex; flex-direction: row; align-items: center; }
.gap { gap: calc(var(--u) * 8); }
.wm { display: inline-block; overflow: hidden; vertical-align: top; padding: 0.04em 0.02em 0.12em; margin: -0.04em 0 -0.12em; }
.wi { display: inline-block; will-change: transform; }
.title { font-family: "PB"; font-weight: 700; line-height: 1.04; letter-spacing: -0.02em; margin: 0; max-width: 86%%; }
.title .key { color: var(--hi-text); background: linear-gradient(var(--hi), var(--hi)) 0 92%% / 0%% 38%% no-repeat; }
.w-flood .title .key { color: var(--fg); background-image: linear-gradient(rgba(255,255,255,.35), rgba(255,255,255,.35)); }
.kick { font-family: "PB"; letter-spacing: .28em; font-size: calc(var(--u) * 2.8); color: var(--muted); display: flex; align-items: center;
  gap: calc(var(--u) * 2); margin-bottom: calc(var(--u) * 3); }
.kick .rule { display: inline-block; width: calc(var(--u) * 9); height: calc(var(--u) * 0.5); background: var(--fg); transform-origin: 0 50%%; }
.numwrap { display: flex; flex-direction: column; align-items: flex-start; }
.big { font-family: "AN"; line-height: .92; color: var(--fg); letter-spacing: .01em; }
.bar { width: 100%%; height: calc(var(--u) * 1.1); background: var(--hi); border-radius: 99px; transform-origin: 0 50%%; margin: calc(var(--u) * 2) 0; }
.label { font-family: "PS"; font-size: calc(var(--u) * 4.6); color: var(--muted); max-width: calc(var(--u) * 70); line-height: 1.2; text-align: left; }
.badge { width: calc(var(--u) * 40); height: calc(var(--u) * 40); border-radius: 50%%; display: grid; place-items: center;
  background: radial-gradient(circle at 35%% 30%%, rgba(255,255,255,.14), rgba(255,255,255,.03) 70%%); box-shadow: inset 0 0 0 calc(var(--u) * .4) var(--line); }
.badge .ico { width: 58%%; height: 58%%; }
.ico { overflow: visible; }
.ico .ln { fill: none; stroke: var(--fg); stroke-width: 1.5; stroke-linecap: round; stroke-linejoin: round; }
.ico .solid { fill: var(--hi); opacity: 0; transform-origin: 12px 12px; }
.items { display: flex; align-items: center; justify-content: center; gap: calc(var(--u) * 6); }
.items.col { flex-direction: column; gap: calc(var(--u) * 4); }
.item { display: flex; flex-direction: column; align-items: center; gap: calc(var(--u) * 2.4); margin-top: var(--lift); }
.items.col .item { flex-direction: row; gap: calc(var(--u) * 4); }
.disc { width: calc(var(--u) * 22); height: calc(var(--u) * 22); border-radius: 50%%; display: grid; place-items: center;
  background: radial-gradient(circle at 35%% 30%%, rgba(255,255,255,.13), rgba(255,255,255,.02) 70%%); box-shadow: inset 0 0 0 calc(var(--u) * .35) var(--line); }
.w-paper .disc, .w-paper .badge { background: radial-gradient(circle at 35%% 30%%, #fff, rgba(255,255,255,.4) 70%%); }
.items.n1 { gap: calc(var(--u) * 7); }
.items.row.n1 .item { flex-direction: row; gap: calc(var(--u) * 7); }
.items.n1 .disc { width: calc(var(--u) * 44); height: calc(var(--u) * 44); }
.disc .ico { width: 56%%; height: 56%%; }
.disc.sm { width: calc(var(--u) * 19); height: calc(var(--u) * 19); }
.disc.word { font-family: "PB"; font-size: calc(var(--u) * 3.6); padding: calc(var(--u) * 2); text-align: center; line-height: 1.1; }
.lab { font-family: "PS"; font-size: calc(var(--u) * 3.8); color: var(--fg); text-align: center; max-width: calc(var(--u) * 36); line-height: 1.15; text-wrap: balance; }
.big2 { font-family: "PB"; font-size: calc(var(--u) * 5); }
.items.n1 .lab { font-family: "PB"; font-size: calc(var(--u) * 9); max-width: calc(var(--u) * 80); text-align: left; line-height: 1.05; }
.items.col.n1 .lab { text-align: center; }
.items.col.n1 .item { flex-direction: column; gap: calc(var(--u) * 6); }
.items.col.n1 .disc { width: calc(var(--u) * 52); height: calc(var(--u) * 52); }
.arrow { width: calc(var(--u) * 12); height: calc(var(--u) * 5); overflow: visible; opacity: 0; }
.items.col .arrow { transform: rotate(90deg); }
.ar { fill: none; stroke: var(--hi); stroke-width: 3.2; stroke-linecap: round; stroke-linejoin: round; }
.compare { width: 86%%; height: 76%%; display: flex; align-items: center; justify-content: space-around; position: relative; }
.compare.col { flex-direction: column; width: 84%%; height: 88%%; }
.side { display: flex; flex-direction: column; align-items: center; gap: calc(var(--u) * 2.4); width: 40%%; }
.compare.col .side { width: 100%%; }
.val { font-family: "AN"; font-size: calc(var(--u) * 9); color: var(--hi-text); line-height: 1; }
.divider { position: absolute; left: 50%%; top: 4%%; bottom: 4%%; width: calc(var(--u) * .35); background: var(--line); transform-origin: 50%% 0; }
.compare.col .divider { left: 4%%; right: 4%%; top: 50%%; bottom: auto; width: auto; height: calc(var(--u) * .35); transform-origin: 0 50%%; }
.vs { position: absolute; left: 50%%; top: 50%%; width: calc(var(--u) * 11); height: calc(var(--u) * 11); margin: calc(var(--u) * -5.5) 0 0 calc(var(--u) * -5.5);
  border-radius: 50%%; background: var(--hi); color: var(--on-hi); font-family: "PB"; font-size: calc(var(--u) * 3.6); display: grid; place-items: center; }
.timeline { position: absolute; inset: 0; overflow: hidden; }
.track { position: absolute; left: 50%%; top: 52%%; width: 0; height: 0; }
.timeline.v .track { top: 50%%; left: 22%%; }
.tline { position: absolute; top: calc(var(--u) * -.25); height: calc(var(--u) * .5); background: var(--line); transform-origin: 0 50%%; margin-left: calc(var(--len) / -2); }
.timeline.v .tline { left: calc(var(--u) * -.25); width: calc(var(--u) * .5); top: auto; transform-origin: 50%% 0; margin: calc(var(--len) / -2) 0 0 0; }
.stop { position: absolute; width: 0; height: 0; margin-left: calc(var(--len) / -2); }
.timeline.v .stop { margin: calc(var(--len) / -2) 0 0 0; }
.stop .dot { position: absolute; width: calc(var(--u) * 3); height: calc(var(--u) * 3); left: calc(var(--u) * -1.5); top: calc(var(--u) * -1.5);
  border-radius: 50%%; background: var(--hi); box-shadow: 0 0 0 calc(var(--u) * 1.2) rgba(255,255,255,.08); }
.stop .yr { position: absolute; bottom: calc(var(--u) * 4); left: 0; transform: translateX(-50%%); font-family: "AN"; font-size: calc(var(--u) * 11); line-height: 1; white-space: nowrap; }
.stop .lab { position: absolute; top: calc(var(--u) * 4); left: 0; transform: translateX(-50%%); width: calc(var(--u) * 34); color: var(--muted); }
.timeline.v .stop .yr { bottom: auto; top: calc(var(--u) * -5.5); left: calc(var(--u) * 5); transform: none; font-size: calc(var(--u) * 8); }
.timeline.v .stop .lab { top: calc(var(--u) * 3); left: calc(var(--u) * 5); transform: none; text-align: left; width: calc(var(--u) * 60); }
.chart { width: 84%%; height: 82%%; justify-content: center; gap: calc(var(--u) * 3); }
.ctitle { font-family: "PB"; font-size: calc(var(--u) * 5.2); align-self: flex-start; }
.bars { flex: 1; width: 100%%; display: flex; align-items: flex-end; justify-content: space-around; max-height: 70%%; }
.col1 { display: flex; flex-direction: column; align-items: center; height: 100%%; width: 18%%; }
.barbox { flex: 1; width: 62%%; display: flex; align-items: flex-end; }
.bar1 { width: 100%%; background: var(--muted); border-radius: calc(var(--u) * .8) calc(var(--u) * .8) 0 0; transform-origin: 50%% 100%%; opacity: .55; }
.bar1.max { background: var(--hi); opacity: 1; }
.bval { font-family: "AN"; font-size: calc(var(--u) * 5.4); margin-bottom: calc(var(--u) * 1.2); }
.col1 .lab { margin-top: calc(var(--u) * 1.8); font-size: calc(var(--u) * 3.2); color: var(--muted); }
.base { width: 100%%; height: calc(var(--u) * .4); background: var(--line); transform-origin: 0 50%%; margin-top: calc(var(--u) * -3); }
.plot { position: relative; }
.axes line { stroke: var(--line); stroke-width: 3; }
.trendline { fill: none; stroke-width: calc(var(--u) * .9); stroke-linecap: round; stroke-linejoin: round; }
.head { filter: drop-shadow(0 0 calc(var(--u) * 1.4) rgba(255,255,255,.5)); }
.tlab { position: absolute; transform: translate(-100%%, -160%%); font-family: "PB"; font-size: calc(var(--u) * 4.4); white-space: nowrap;
  background: var(--hi); color: var(--on-hi); padding: calc(var(--u) * .9) calc(var(--u) * 2); border-radius: 99px; }
.myth { gap: calc(var(--u) * 6); width: 86%%; }
.mrow { display: flex; flex-direction: column; align-items: center; gap: calc(var(--u) * 2); }
.tag { font-family: "PB"; letter-spacing: .2em; font-size: calc(var(--u) * 2.6); padding: calc(var(--u) * .8) calc(var(--u) * 2.4); border-radius: 99px; }
.tag.bad { background: #e5484d; color: #fff; } .tag.good { background: var(--hi); color: var(--on-hi); }
.mtext { position: relative; font-family: "PB"; line-height: 1.1; text-align: center; }
.mtext.right { color: var(--hi-text); }
.w-flood .mtext.right { color: var(--fg); }
.strike { position: absolute; left: -3%%; right: -3%%; top: 52%%; height: calc(var(--u) * 1.1); background: #e5484d; border-radius: 99px; transform-origin: 0 50%%; transform: rotate(-2deg); }
.quote { width: 78%%; align-items: flex-start; }
.qmark { font-family: "PB"; font-size: calc(var(--u) * 30); line-height: .7; color: var(--hi); height: calc(var(--u) * 14); }
.qtext { font-family: "PS"; line-height: 1.24; text-align: left; }
.by { margin-top: calc(var(--u) * 4); font-family: "PB"; font-size: calc(var(--u) * 3.6); color: var(--hi-text); align-self: flex-end; }
.ringwrap { position: absolute; inset: 0; }
.links { position: absolute; left: 0; top: 0; overflow: visible; }
.ring { fill: none; stroke: var(--muted); stroke-width: calc(var(--u) * .4); stroke-linecap: round; opacity: .7; }
.ahead { fill: var(--muted); }
.node { position: absolute; width: max-content; transform: translate(-50%%, -50%%); display: flex; flex-direction: column; align-items: center; gap: calc(var(--u) * 1.6); }
.node .lab { font-size: calc(var(--u) * 4); max-width: calc(var(--u) * 44); text-wrap: balance; }
.node.up { flex-direction: column-reverse; }
.hub { position: absolute; left: 50%%; top: 50%%; transform: translate(-50%%, -50%%); font-family: "PB"; font-size: calc(var(--u) * 5.4);
  background: var(--hi); color: var(--on-hi); padding: calc(var(--u) * 2.2) calc(var(--u) * 4); border-radius: 99px; white-space: nowrap; }
.camz { position: absolute; inset: 0; transform-origin: 50%% 50%%; pointer-events: none; }
.sweep { position: absolute; inset: 0; overflow: hidden; pointer-events: none; }
.band { position: absolute; top: -15%%; left: 0; height: 130%%; width: 165%%; transform: skewX(-14deg);
  background: linear-gradient(90deg, transparent 0%%, var(--hi) 5%%, var(--hi) 95%%, transparent 100%%); }
.cam { position: absolute; left: 0; top: 0; width: %(w)dpx; height: %(h)dpx; }
.link { position: absolute; left: 0; top: 0; width: 1px; height: 1px; overflow: visible; }
.thread { fill: none; stroke: var(--muted); stroke-width: calc(var(--u) * .45); stroke-linecap: round; opacity: .55; }
.tdot { fill: var(--hi); }
.bokeh { position: absolute; inset: -6%%; }
.bk { position: absolute; border-radius: 50%%; background: radial-gradient(circle, rgba(255,255,255,.9), rgba(255,255,255,0) 68%%); }
.g-paper .bk { background: radial-gradient(circle, rgba(255,255,255,1), rgba(255,255,255,0) 68%%); }
.kin { gap: calc(var(--u) * 6); }
.kin.col { gap: calc(var(--u) * 5); }
.ktext { font-family: "PB"; line-height: 1.1; letter-spacing: -.01em; text-align: left; text-wrap: balance; }
.kin.solo .ktext, .kin.col .ktext { text-align: center; }
.kdisc { width: calc(var(--u) * 30); height: calc(var(--u) * 30); border-radius: 50%%; display: grid; place-items: center; flex: none;
  background: radial-gradient(circle at 35%% 30%%, rgba(255,255,255,.13), rgba(255,255,255,.02) 70%%); box-shadow: inset 0 0 0 calc(var(--u) * .35) var(--line); }
.w-paper .kdisc { background: radial-gradient(circle at 35%% 30%%, #fff, rgba(255,255,255,.4) 70%%); }
.kdisc .ico { width: 56%%; height: 56%%; }
.ktext .key.v0 { background: linear-gradient(var(--hi), var(--hi)) 0 55%% / 0%% 100%% no-repeat; border-radius: .12em; padding: 0 .1em; }
.ktext .key.v1 { color: var(--hi-text); background: linear-gradient(var(--hi), var(--hi)) 0 96%% / 0%% .1em no-repeat; }
.ktext .key.v2 { background: linear-gradient(var(--hi), var(--hi)) 0 100%% / 0%% 20%% no-repeat; border-radius: .06em; }
.w-flood .ktext .key.v1 { color: var(--fg); }
.xfer { position: absolute; inset: 0; }
.anc { position: absolute; width: 0; height: 0; }
.anc .disc { position: absolute; left: 0; top: 0; transform: translate(-50%%, -50%%); }
.anc .alab { position: absolute; top: calc(var(--u) * 12.5); left: 0; transform: translateX(-50%%); width: max-content; max-width: calc(var(--u) * 40);
  font-family: "PB"; font-size: calc(var(--u) * 4.2); text-align: center; line-height: 1.1; }
.xfer.v .anc .alab { top: 0; left: auto; right: calc(var(--u) * 13); transform: translateY(-50%%); text-align: right; }
.token { position: absolute; left: 50%%; top: 50%%; width: calc(var(--u) * 9.5); height: calc(var(--u) * 9.5); border-radius: 50%%; background: var(--hi);
  display: grid; place-items: center; opacity: 0; box-shadow: 0 0 calc(var(--u) * 3) rgba(255,255,255,.22); }
.token .ico { width: 62%%; height: 62%%; } .token .ico .ln { stroke: var(--on-hi); }
.pill { position: absolute; transform: translate(-50%%, -50%%); font-family: "PB"; font-size: calc(var(--u) * 3.8); background: var(--hi); color: var(--on-hi);
  padding: calc(var(--u) * 1) calc(var(--u) * 2.6); border-radius: 99px; white-space: nowrap; }
.mult { gap: calc(var(--u) * 4); }
.waffle.row .cells { margin-right:calc(var(--u)*10); }
.waffle.col { text-align:center; } .waffle.col .cells { margin-bottom:calc(var(--u)*3); }
.cells { display:grid; grid-template-columns:repeat(10,1fr); grid-template-rows:repeat(10,1fr); height:calc(var(--u)*50); width:calc(var(--u)*50); gap:calc(var(--u)*.58); }
.cells i { background:var(--line); border-radius:24%%; }
.cells i.lit { background:var(--hi); }
.percent { font-family:"AN"; line-height:1.18; font-size:calc(var(--u)*21); color:var(--hi-text); }
.metric-note { max-width:calc(var(--u)*68); line-height:1.2; text-wrap:balance; overflow-wrap:anywhere; }
.split-card { margin:calc(var(--u)*1.5); }
.split-card { background:var(--fg); color:var(--bg); display:flex; flex-direction:column; align-items:center;
  justify-content:center; text-align:center; width:calc(var(--u)*64); height:calc(var(--u)*50);
  border-radius:calc(var(--u)*3.4); font:700 1em/1.12 "PB"; box-shadow:0 calc(var(--u)*2) calc(var(--u)*5) rgba(0,0,0,.12); }
.split-card:last-child { background:var(--hi); color:var(--on-hi); }
.split-card > div { max-width:90%%; text-wrap:balance; overflow-wrap:anywhere; }
.split-card .ico { margin-bottom:calc(var(--u)*2); width:calc(var(--u)*12); height:calc(var(--u)*12); }
.split-card .ico .ln { stroke:currentColor; }
.split-card strong:empty { display:none; }
.contrast-pair.col .split-card { width:calc(var(--u)*77); height:calc(var(--u)*43); }
.circuit { justify-content:center; }
.wire { width:calc(var(--u)*8); height:calc(var(--u)*1.92); overflow:visible; }
.wire path { stroke:var(--hi-text); stroke-width:4; fill:none; }
.wire circle { fill:var(--hi-text); }
.stage { display:flex; flex-direction:column; align-items:center; justify-content:center; text-align:center;
  width:calc(var(--u)*31); height:calc(var(--u)*32); border-radius:calc(var(--u)*3);
  background:linear-gradient(145deg,var(--line),transparent); box-shadow:inset 0 0 0 calc(var(--u)*.22) var(--line); }
.stage > div { max-width:90%%; text-wrap:balance; overflow-wrap:anywhere; line-height:1.18; }
.circuit.row .stage .ico { margin-bottom:calc(var(--u)*2); } .circuit.col .stage .ico { margin-right:calc(var(--u)*3); }
.stage .ico { height:calc(var(--u)*10); width:calc(var(--u)*10); }
.stage .ico .ln { stroke:var(--hi-text); }
.circuit.col .wire { height:calc(var(--u)*6); width:calc(var(--u)*1.44); }
.circuit.col .stage { flex-direction:row; width:calc(var(--u)*78); height:calc(var(--u)*18); }
.circuit.col .stage > div { max-width:70%%; }
.finder { position:relative; width:72%%; padding:calc(var(--u)*5); font-family:"PB"; text-align:center; line-height:1.16;
  text-wrap:balance; letter-spacing:-.035em; overflow-wrap:anywhere; }
.finder .wm { max-width:100%%; }
.finder .key { background:linear-gradient(var(--hi),var(--hi)) left bottom / 100%% 100%% no-repeat; color:var(--on-hi); padding:0 .09em; }
.finder:before,.finder:after { position:absolute; content:""; border:solid var(--hi-text); width:calc(var(--u)*6); height:calc(var(--u)*6); }
.finder:before { top:0; left:0; border-width:calc(var(--u)*.6) 0 0 calc(var(--u)*.6); }
.finder:after { bottom:0; right:0; border-width:0 calc(var(--u)*.6) calc(var(--u)*.6) 0; }
.gridwrap { position: relative; }
.mgrid { display: grid; }
.mini { display: grid; place-items: center; }
.mini .ico { width: 72%%; height: 72%%; }
.mini .ico .solid { opacity: .85; }
.mini.hot .ico .ln { stroke: var(--hi); }
.disc.hero { position: absolute; left: 50%%; top: 50%%; width: calc(var(--u) * 30); height: calc(var(--u) * 30); margin: calc(var(--u) * -15) 0 0 calc(var(--u) * -15); }
.mrow2 { display: flex; align-items: baseline; gap: calc(var(--u) * 3); }
.mval { font-family: "AN"; font-size: calc(var(--u) * 12); line-height: 1; color: var(--hi-text); }
.mlab { font-family: "PB"; font-size: calc(var(--u) * 5); }
.donut { gap: calc(var(--u) * 8); }
.dwrap { position: relative; }
.dwrap svg { transform: rotate(-90deg); overflow: visible; }
.dbg { fill: none; stroke: var(--line); }
.darc { fill: none; stroke: var(--hi); stroke-linecap: round; }
.dval { position: absolute; inset: 0; display: grid; place-items: center; font-family: "AN"; color: var(--fg); }
.dlab { font-family: "PB"; font-size: calc(var(--u) * 6); max-width: calc(var(--u) * 62); line-height: 1.1; text-align: left; text-wrap: balance; }
.donut.col .dlab { text-align: center; }
.check { gap: calc(var(--u) * 3.4); align-items: flex-start; }
.crow { display: flex; align-items: center; gap: calc(var(--u) * 3.2); }
.cbox { width: calc(var(--u) * 7.5); height: calc(var(--u) * 7.5); border-radius: calc(var(--u) * 1.6); box-shadow: inset 0 0 0 calc(var(--u) * .5) var(--muted);
  display: grid; place-items: center; flex: none; }
.cbox svg { width: 74%%; height: 74%%; overflow: visible; }
.ck { fill: none; stroke: var(--hi); stroke-width: 3.4; stroke-linecap: round; stroke-linejoin: round; }
.clab { font-family: "PB"; font-size: calc(var(--u) * 5.6); line-height: 1.1; }
.grain { position: absolute; inset: 0; background: url("assets/grain.png"); opacity: .05; mix-blend-mode: overlay; pointer-events: none; z-index: 900; }
.vig { position: absolute; inset: 0; pointer-events: none; z-index: 901; background: radial-gradient(ellipse at center, rgba(0,0,0,0) 58%%, rgba(0,0,0,.32) 100%%); }
"""

RUNTIME = r"""
const tl = gsap.timeline({ paused: true });
const all = (s) => Array.from(document.querySelectorAll(s));
function fmt(o, v) {
  let s = Math.abs(v).toFixed(o.dec || 0);
  if (o.commas) { const p = s.split("."); p[0] = p[0].replace(/\B(?=(\d{3})+(?!\d))/g, ","); s = p.join("."); }
  return (v < 0 ? "-" : "") + (o.pre || "") + s + (o.suf || "");
}
for (const o of SPEC.ops) {
  const els = all(o.s);
  if (!els.length) continue;
  if (o.op === "ft") {
    tl.fromTo(els, o.f, Object.assign({ duration: o.d, ease: o.e || "power3.out", stagger: o.st || 0 }, o.to), o.t);
  } else if (o.op === "to") {
    tl.to(els, Object.assign({ duration: o.d, ease: o.e || "power2.inOut", stagger: o.st || 0 }, o.to), o.t);
  } else if (o.op === "set") {
    tl.set(els, o.to, o.t);
  } else if (o.op === "draw") {
    els.forEach((el, i) => {
      const L = el.getTotalLength ? el.getTotalLength() : 0;
      if (!L) return;
      const F = o.fr == null ? 1 : o.fr;
      gsap.set(el, { strokeDasharray: L + " " + (L + 20), strokeDashoffset: L });
      tl.to(el, { strokeDashoffset: L * (1 - F), duration: o.d, ease: o.e || "power2.inOut" }, o.t + i * (o.st || 0));
    });
  } else if (o.op === "count") {
    const el = els[0], p = { v: o.a };
    el.textContent = fmt(o, o.a);
    tl.to(p, { v: o.b, duration: o.d, ease: o.e || "power2.out", onUpdate: () => { el.textContent = fmt(o, p.v); } }, o.t);
  } else if (o.op === "ride") {
    const path = document.querySelector(o.p), L = path.getTotalLength(), p = { v: 0 };
    const put = () => { const pt = path.getPointAtLength(L * p.v); gsap.set(els, { attr: { cx: pt.x, cy: pt.y } }); };
    put();
    tl.to(p, { v: 1, duration: o.d, ease: o.e || "none", onUpdate: put }, o.t);
  } else if (o.op === "rideg") {
    const path = document.querySelector(o.p), L = path.getTotalLength(), p = { v: 0 };
    const put = () => {
      const pt = path.getPointAtLength(L * p.v), f = Math.max(0, Math.min(1, p.v * 6, (1 - p.v) * 6));
      gsap.set(els, { x: pt.x, y: pt.y, xPercent: -50, yPercent: -50, opacity: f, scale: 0.55 + 0.45 * f });
    };
    put();
    tl.to(p, { v: 1, duration: o.d, ease: o.e || "power1.inOut", repeat: o.rep || 0, repeatDelay: o.rd || 0, onUpdate: put }, o.t);
  } else if (o.op === "float") {
    const n = Math.max(0, Math.floor(o.d / o.per) * 2 - 1);
    tl.to(els, { y: o.a, duration: o.per / 2, ease: "sine.inOut", yoyo: true, repeat: n }, o.t);
  }
}
tl.set({}, {}, SPEC.duration);
window.__timelines = window.__timelines || {};
window.__timelines.main = tl;
"""


def grain_png(path, seed: int = 3):
    """A small tile of film grain (made here; no downloads)."""
    import numpy as np
    from PIL import Image

    rng = np.random.default_rng(seed)
    a = rng.normal(128, 46, (256, 256)).clip(0, 255).astype("uint8")
    Image.fromarray(a, "L").convert("RGB").save(path)


def build(clock: Clock, size, accent: str, seed: int = 0, caption_space: bool = False):
    """The premium motion-graphics film. Returns (css, body, runtime, spec, sound events, asset files)."""
    film = Film(clock, size, accent, seed, caption_space).build()
    body = "".join(film.html) + (f'<div class="clip" data-start="0" data-duration="{clock.duration:.3f}" style="position:absolute;inset:0;z-index:900;pointer-events:none;overflow:hidden">'
                                 f'<div id="grain" class="grain"></div></div><div class="clip vig" data-start="0" data-duration="{clock.duration:.3f}"></div>')
    spec = {"ops": film.ops, "fps": FPS, "duration": clock.duration}
    events = film.sounds
    return film.css(), body, RUNTIME, spec, events, ["fonts:" + f for f in FONTS] + ["make:grain.png"]
