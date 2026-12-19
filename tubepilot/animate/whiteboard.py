"""Whiteboard animation: a marker draws the story on a white board, stroke by stroke, with the voice.

TubePilot plans every stroke itself (its path, length, start and duration), so the pen tip and the ink
always come from the same numbers and can never drift apart.

The board fills up like a real one: a chapter's title is written at the top and each new idea is drawn
beside the ones before it (with an arrow when the voice links them), so the viewer keeps the whole picture
in sight. When the chapter ends (or the board is full) every drawing is finished, the board holds for a
moment, and an eraser wipes it clean (or the drawings fade away) before the next one starts. The board
itself never moves, and the pen makes no sound: the voice is what the viewer listens to.
"""
from __future__ import annotations

import gzip
import html
import json
import math
import random
import re
from dataclasses import dataclass, field
from functools import lru_cache

from . import doodles, icons, quizboard, svgpath
from .icons import ASSETS
from .timeline import FPS, Clock, Shot, frame

INK = "#1d1f24"
BLUE = "#1f5fd1"
RED = "#d22f2f"
GREEN = "#15924a"
PAPER = "#fcfcfa"
DRAW_SPEED = 1500.0  # px a second for drawings at normal pace
TEXT_SPEED = 1150.0  # px of pen travel a second when writing
MIN_STROKE = 0.06
EASE = "sine.inOut"  # the ink front and the pen tip both follow this ease


def ease(p: float) -> float:  # GSAP sine.inOut
    return -(math.cos(math.pi * p) - 1) / 2


@lru_cache(maxsize=1)
def font() -> dict:
    f = json.loads(gzip.decompress((ASSETS / "pen-font.json.gz").read_bytes()))
    _math_glyphs(f["glyphs"])
    return f


def _math_glyphs(g: dict):
    """Pen strokes for the maths signs quizzes need (drawn for TubePilot, in the font's units)."""
    g.setdefault("\u00d7", {"adv": 446, "stem": 57, "strokes": ["M 150 -345 C 230 -265 320 -175 405 -95",
                                                                "M 405 -345 C 320 -262 235 -178 150 -95"]})
    g.setdefault("\u00f7", {"adv": 446, "stem": 57, "strokes": ["M 130 -212 C 230 -215 340 -216 440 -214",
                                                                "M 283 -338 C 286 -332 289 -326 291 -320",
                                                                "M 283 -104 C 286 -98 289 -92 291 -86"]})
    g.setdefault("\u221a", {"adv": 470, "stem": 57, "strokes": ["M 40 -250 L 105 -282 L 190 -35 L 305 -610 L 470 -612"]})
    if "\u00b2" not in g and "2" in g:
        two = g["2"]
        g["\u00b2"] = {"adv": round(two["adv"] * 0.6), "stem": round(two.get("stem", 60) * 0.7),
                       "strokes": [_scale_pairs(sd, 0.55, 0, -330) for sd in two["strokes"]]}


def _scale_pairs(d: str, k: float, dx: float, dy: float) -> str:
    """Scale every x y pair of an absolute path (M/L/C/Q only, as the pen font uses)."""
    toks = re.findall(r"[A-Za-z]|-?\d+(?:\.\d+)?", d)
    out, nums = [], []
    for tok in toks:
        if tok.isalpha():
            out.append(tok)
            continue
        nums.append(float(tok))
        if len(nums) == 2:
            out.append(f"{nums[0] * k + dx:.1f} {nums[1] * k + dy:.1f}")
            nums = []
    return " ".join(out)


@dataclass
class Stroke:
    id: str
    pts: list  # canvas coordinates the pen tip follows
    dash: float  # length in the element's own units (for the dash animation)
    px: float  # length on screen
    t: float = 0.0
    dur: float = 0.0
    rest: tuple = (0.0, 0.0)  # where the pen waits off this page
    swept: bool = False  # written as part of a quick word sweep (the pen follows the word, not this stroke)
    board: int = 0  # which board it is drawn on (the pen leaves the board between two boards)


@dataclass
class WordRun:
    """One written word: when time is short the pen writes it in one quick sweep."""
    strokes: list[Stroke]
    x0: float
    x1: float
    y: float  # middle of the letters
    size: float


@dataclass
class Drawing:
    svg: str
    strokes: list[Stroke]
    box: tuple  # x0, y0, x1, y1 on the canvas
    fill: dict | None = None  # {"id", "x", "y", "w", "h"} coloured fill wiped in after the strokes
    speed: float = DRAW_SPEED
    words: list[WordRun] = field(default_factory=list)  # set for handwriting
    min_stroke: float = MIN_STROKE
    meta: dict = field(default_factory=dict)  # where parts of a doodle are (a person's head, for a speech bubble)


@dataclass
class Beat:
    t: float
    drawings: list[Drawing]


@dataclass
class Page:
    shot: Shot
    ox: float
    oy: float
    beats: list[Beat] = field(default_factory=list)
    board: int = 0
    deadline: float | None = None  # everything on it is drawn by then (before its board is wiped)
    not_before: float = 0.0  # nothing is drawn before this (while the board before is being wiped)


class Board:
    def __init__(self, w: int, h: int, accent: str, seed: int = 0, top: float = 0.0):
        """w x h is the part of each page drawings may use, starting `top` pixels down (Shorts keep the
        bottom free for captions)."""
        self.w, self.h, self.top = w, h, top
        self.portrait = h > w
        self.u = min(w, h) / 100
        self.accent = accent if _light_enough(accent) else "#ffd84d"
        self.rng = random.Random(seed)
        self.n = 0
        self.defs: list[str] = []

    def nid(self, p="s") -> str:
        self.n += 1
        return f"{p}{self.n}"

    # ------------------------------------------------------------ hand-drawn geometry
    def wobble(self, pts, amp: float):
        """Bend a stroke a little, the way a hand does (smooth, never jittery)."""
        if amp <= 0 or len(pts) < 2:
            return pts
        L = svgpath.length(pts) or 1
        f1, f2 = self.rng.uniform(1.2, 2.2), self.rng.uniform(3.0, 5.0)
        p1, p2 = self.rng.uniform(0, 6.3), self.rng.uniform(0, 6.3)
        out, s = [], 0.0
        for k, (x, y) in enumerate(pts):
            if k:
                s += math.dist(pts[k - 1], pts[k])
            a = pts[max(0, k - 1)]
            b = pts[min(len(pts) - 1, k + 1)]
            dx, dy = b[0] - a[0], b[1] - a[1]
            n = math.hypot(dx, dy) or 1
            off = amp * (math.sin(f1 * s / L * math.pi * 2 + p1) + 0.4 * math.sin(f2 * s / L * math.pi * 2 + p2))
            out.append((x - dy / n * off, y + dx / n * off))
        return out

    def _stroke_path(self, pts, color, width, extra=""):
        pts = svgpath.simplify(pts, 0.35)
        sid = self.nid()
        L = svgpath.length(pts)
        d = svgpath.to_d(pts)
        svg = (f'<path id="{sid}" class="st" d="{d}" stroke="{color}" stroke-width="{width:.1f}" '
               f'style="stroke-dasharray:{L:.1f} {L + 400:.1f};stroke-dashoffset:{L:.1f}"{extra}/>')
        return svg, Stroke(sid, pts, L, L)

    def line(self, pts, color=INK, width=None, arrow=False, amp=None) -> Drawing:
        width = width or self.u * 0.62
        dense = []
        for k in range(len(pts) - 1):
            a, b = pts[k], pts[k + 1]
            n = max(2, int(math.dist(a, b) / 6))
            dense += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n)]
        dense.append(pts[-1])
        if amp is None:  # a hand bends a long line a little, a short one hardly at all
            amp = min(self.u * 0.35, svgpath.length(pts) * 0.012)
        dense = self.wobble(dense, amp)
        parts, strokes = [], []
        svg, st = self._stroke_path(dense, color, width)
        parts.append(svg)
        strokes.append(st)
        if arrow:
            (x0, y0), (x1, y1) = dense[-6] if len(dense) > 6 else dense[0], dense[-1]
            ang = math.atan2(y1 - y0, x1 - x0)
            L = self.u * 3.2
            for s in (0.55, -0.55):
                tip = (x1 - L * math.cos(ang + s), y1 - L * math.sin(ang + s))
                svg, st = self._stroke_path([tip, ((tip[0] + x1) / 2, (tip[1] + y1) / 2), (x1, y1)], color, width)
                st.pts = st.pts[::-1] if False else st.pts
                parts.append(svg)
                strokes.append(st)
        xs, ys = [p[0] for p in dense], [p[1] for p in dense]
        return Drawing("".join(parts), strokes, (min(xs), min(ys), max(xs), max(ys)))

    def curve(self, a, b, bend=0.25, color=INK, arrow=True) -> Drawing:
        """A hand-drawn curved arrow from a to b."""
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        dx, dy = b[0] - a[0], b[1] - a[1]
        c = (mx - dy * bend, my + dx * bend)
        pts = [((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t * t * b[0],
                (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * b[1]) for t in [i / 24 for i in range(25)]]
        return self.line(pts, color, arrow=arrow, amp=self.u * 0.2)

    def loop(self, cx, cy, rx, ry, color=RED, width=None) -> Drawing:
        """A circle around something, drawn in one go with a little overshoot."""
        start = self.rng.uniform(-2.6, -1.9)
        pts = []
        for i in range(73):
            a = start + (2 * math.pi + 0.45) * i / 72
            r = 1 + 0.04 * math.sin(a * 2 + start)
            pts.append((cx + rx * r * math.cos(a), cy + ry * r * math.sin(a) + i * 0.08 * self.u / 10))
        return self.line(pts, color, width or self.u * 0.55, amp=self.u * 0.15)

    def underline(self, x0, x1, y, color=RED) -> Drawing:
        return self.line([(x0, y), ((x0 + x1) / 2, y + self.u * 0.35), (x1, y - self.u * 0.2)], color, self.u * 0.7)

    def hachure(self, x, y, w, h, color, gap=None) -> Drawing:
        """Colour a box in with quick marker zig-zags."""
        gap = gap or self.u * 1.3
        pts, k = [], 0
        while k * gap < w + h:
            d = k * gap
            a = (x + min(d, w), y + max(0, d - w))
            b = (x + max(0, d - h), y + min(d, h))
            pts += [a, b] if k % 2 == 0 else [b, a]
            k += 1
        d = self.line(pts, color, gap * 1.05, amp=0)
        d.speed = DRAW_SPEED * 2.4
        return d

    # ------------------------------------------------------------ icons
    def icon(self, name, cx, cy, size, color=INK, fill=True) -> Drawing | None:
        paths = icons.paths(name)
        if not paths:
            return None
        s = size / 24
        rot = math.radians(self.rng.uniform(-3, 3))

        def tr(p):
            x, y = (p[0] - 12) * s, (p[1] - 12) * s
            return (cx + x * math.cos(rot) - y * math.sin(rot), cy + x * math.sin(rot) + y * math.cos(rot))

        parts, strokes, xs, ys = [], [], [], []
        width = max(self.u * 0.5, size * 0.03)
        for d in paths:
            for sub in svgpath.parse(d, 0.25):
                pts = self.wobble([tr(p) for p in sub], size * 0.006)
                svg, st = self._stroke_path(pts, color, width)
                parts.append(svg)
                strokes.append(st)
                xs += [p[0] for p in pts]
                ys += [p[1] for p in pts]
        fill_spec = None
        item = icons._index().get(name, {})
        if fill and item.get("f"):
            fid = self.nid("f")
            fx0, fy0 = min(xs) - 4, min(ys) - 4
            fw, fh = max(xs) - fx0 + 8, max(ys) - fy0 + 8
            deg = math.degrees(rot)
            fill_paths = "".join(f'<path d="{d}"/>' for d in item["f"])
            # the colour sits a touch inside the lines and a little off, like a quick marker fill
            off = size * 0.012
            parts.insert(0, f'<clipPath id="c{fid}"><rect id="{fid}" x="{fx0:.1f}" y="{fy0:.1f}" width="0" height="{fh:.1f}"/></clipPath>'
                            f'<g clip-path="url(#c{fid})"><g transform="translate({cx + off:.1f} {cy + off:.1f}) rotate({deg:.2f}) scale({s * 0.94:.4f}) translate(-12 -12)" '
                            f'fill="{self.accent}" opacity=".9">{fill_paths}</g></g>')
            fill_spec = {"id": fid, "x": fx0, "y": fy0, "w": fw, "h": fh}
        if not strokes:
            return None
        return Drawing("".join(parts), strokes, (min(xs), min(ys), max(xs), max(ys)), fill_spec)

    # ------------------------------------------------------------ doodle people and maps
    def person(self, pid: str, x0: float, y0: float, height: float) -> Drawing:
        """An Open Peeps character with its top-left corner at (x0, y0), `height` px tall. The drawing sits
        behind a mask that the pen paints stroke by stroke along the drawing's own lines, so every line
        appears exactly where the marker passes."""
        p = doodles.people()[pid]
        s = height / p["h"]
        mid = self.nid("m")
        strokes, mask = [], []
        for w, flat in p["strokes"]:
            pts = [(x0 + flat[i] * s, y0 + flat[i + 1] * s) for i in range(0, len(flat), 2)]
            if len(pts) == 1:
                pts.append((pts[0][0] + 0.6, pts[0][1]))
            svg, st = self._stroke_path(pts, "#fff", max(1.0, w * s))
            mask.append(svg)
            strokes.append(st)
        art = []
        for kind, d in p["art"]:
            fill = INK if kind[0] == "i" else PAPER
            rule = ' fill-rule="evenodd"' if kind[1] == "e" else ""
            art.append(f'<path d="{d}" fill="{fill}"{rule}/>')
        w_, h_ = p["w"] * s, p["h"] * s
        svg = (f'<mask id="{mid}" maskUnits="userSpaceOnUse" x="{x0 - 20:.1f}" y="{y0 - 20:.1f}" width="{w_ + 40:.1f}" '
               f'height="{h_ + 40:.1f}">{"".join(mask)}</mask><g mask="url(#{mid})"><g transform="translate({x0:.1f} {y0:.1f}) '
               f'scale({s:.5f})">{"".join(art)}</g></g>')
        hx0, hy0, hx1, hy1 = p["head"]
        return Drawing(svg, strokes, (x0, y0, x0 + w_, y0 + h_), speed=DRAW_SPEED * 1.7, min_stroke=0.02,
                       meta={"head": (x0 + hx0 * s, y0 + hy0 * s, x0 + hx1 * s, y0 + hy1 * s)})

    def country(self, c: dict, cx: float, cy: float, bw: float, bh: float, color=INK) -> Drawing:
        """A country's outline, drawn coast by coast, then coloured in."""
        s = min(bw / c["w"], bh / c["h"])
        x0, y0 = cx - c["w"] * s / 2, cy - c["h"] * s / 2
        parts, strokes, shape = [], [], []
        width = self.u * 0.5
        for flat in c["rings"]:
            pts = [(x0 + flat[i] * s, y0 + flat[i + 1] * s) for i in range(0, len(flat), 2)]
            shape.append("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + "Z")
            if svgpath.length(pts) < self.u * 1.5:
                continue  # a speck of an island: the colour shows it
            svg, st = self._stroke_path(self.wobble(pts, self.u * 0.06), color, width)
            parts.append(svg)
            strokes.append(st)
        w_, h_ = c["w"] * s, c["h"] * s
        fid = self.nid("f")
        parts.insert(0, f'<clipPath id="c{fid}"><rect id="{fid}" x="{x0 - 4:.1f}" y="{y0 - 4:.1f}" width="0" height="{h_ + 8:.1f}"/></clipPath>'
                        f'<g clip-path="url(#c{fid})"><path d="{"".join(shape)}" fill="{self.accent}" fill-rule="evenodd" opacity=".85"/></g>')
        d = Drawing("".join(parts), strokes, (x0, y0, x0 + w_, y0 + h_), {"id": fid, "x": x0 - 4, "y": y0 - 4, "w": w_ + 8, "h": h_ + 8})
        d.speed = DRAW_SPEED * 1.6
        d.min_stroke = 0.03
        return d

    def bubble(self, box, tip, think=False, color=INK) -> list[Drawing]:
        """A speech bubble (or a thought cloud) in box, pointing at tip."""
        x0, y0, x1, y1 = box
        cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
        at = math.atan2((tip[1] - cy) / ry, (tip[0] - cx) / rx)
        if think:
            pts = []
            for i in range(121):
                a = at + 0.4 + 2 * math.pi * i / 120
                r = 1 + 0.06 * abs(math.sin(a * 6))
                pts.append((cx + rx * r * math.cos(a), cy + ry * r * math.sin(a)))
            edge = (cx + rx * 1.03 * math.cos(at), cy + ry * 1.03 * math.sin(at))
            out = [self.line(pts, color, amp=self.u * 0.1)]
            for f, r in ((0.4, self.u * 1.7), (0.78, self.u * 1.0)):
                px, py = edge[0] + (tip[0] - edge[0]) * f, edge[1] + (tip[1] - edge[1]) * f
                out.append(self.loop(px, py, r, r * 0.85, color, self.u * 0.45))
            return out
        gap = 0.17
        pts = []
        for i in range(97):
            a = at + gap + (2 * math.pi - 2 * gap) * i / 96
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        pts.append(tip)
        pts.append(pts[0])
        return [self.line(pts, color, amp=self.u * 0.12)]

    # ------------------------------------------------------------ handwriting
    def measure(self, text: str, size: float) -> float:
        g = font()["glyphs"]
        return sum((g[c]["adv"] if c in g else 230 if c == " " else 420) for c in text) * size / 1000

    def wrap(self, text: str, size: float, max_w: float) -> list[str]:
        lines, cur = [], ""
        for w in text.split():
            nxt = f"{cur} {w}".strip()
            if cur and self.measure(nxt, size) > max_w:
                lines.append(cur)
                cur = w
            else:
                cur = nxt
        if cur:
            lines.append(cur)
        return lines

    def text(self, text, x, y, size, color=INK, align="center", max_w=None) -> Drawing:
        """Write text with the pen. (x, y) is the first line's baseline at the alignment point."""
        text = plain(text)
        g = font()["glyphs"]
        k = size / 1000
        lines = self.wrap(text, size, max_w) if max_w else [text]
        parts, strokes, words = [], [], []
        x0s, x1s = [], []
        lead = size * 1.12
        for li, line in enumerate(lines):
            w = self.measure(line, size)
            cx = x - w / 2 if align == "center" else x - w if align == "right" else x
            by = y + li * lead
            x0s.append(cx)
            x1s.append(cx + w)
            pen = cx
            run: list[Stroke] = []
            run_x0 = pen

            def close(end_x):
                if run:
                    words.append(WordRun(list(run), run_x0, end_x, by - size * 0.28, size))
                    run.clear()

            for ch in line:
                gl = g.get(ch)
                if gl is None:
                    close(pen)
                    pen += (230 if ch == " " else 420) * k
                    run_x0 = pen
                    continue
                jitter = self.rng.uniform(-0.012, 0.012) * size
                gx, gy = pen, by + jitter
                width = max(1.2, gl.get("stem", 60) * 1.05 * k)
                for sd in gl["strokes"]:
                    for sub in svgpath.parse(sd, 2.0):
                        pts = svgpath.simplify([(gx + px * k, gy + py * k) for px, py in sub], 0.3)
                        sid = self.nid()
                        L = svgpath.length(pts)
                        parts.append(f'<path id="{sid}" class="st" d="{svgpath.to_d(pts, 1)}" stroke="{color}" stroke-width="{width:.1f}" '
                                     f'style="stroke-dasharray:{L:.1f} {L + 400:.1f};stroke-dashoffset:{L:.1f}"/>')
                        st = Stroke(sid, pts, L, L)
                        strokes.append(st)
                        run.append(st)
                pen += gl["adv"] * k
            close(pen)
        top = y - size * 0.78
        bottom = y + (len(lines) - 1) * lead + size * 0.25
        d = Drawing("".join(parts), strokes, (min(x0s), top, max(x1s), bottom), words=words, min_stroke=0.035)
        d.speed = TEXT_SPEED
        return d


_PLAIN = str.maketrans({"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'", "\u2014": "-", "\u2013": "-",
                        "\u2026": "...", "\u00a0": " ", "\u2212": "-"})


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").translate(_PLAIN)).strip()


def _light_enough(hex_colour: str) -> bool:
    try:
        h = hex_colour.lstrip("#")
        r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
    except (ValueError, IndexError):
        return False
    return 0.2126 * r + 0.7152 * g + 0.0722 * b > 90


# ------------------------------------------------------------------ layouts: what goes where, and when
def _short(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0]


def layout(b: Board, page: Page):
    sh, W, H, u = page.shot, b.w, b.h, b.u
    d, t = sh.data, sh.times
    ox, oy = page.ox, page.oy + b.top
    P = b.portrait
    cx, cy = ox + W / 2, oy + H / 2
    start = sh.start + 0.45
    add = lambda when, *ds: page.beats.append(Beat(when, [x for x in ds if x]))  # noqa: E731

    if sh.shape == "title":
        size = u * (13 if P else 15)
        txt = b.text(d["text"], cx, cy + size * 0.3, size, INK, max_w=W * 0.82)
        extra = []
        key = (d.get("key") or "").lower()
        if key and key in d["text"].lower():
            x0, y0, x1, y1 = txt.box
            extra.append(b.underline(x0 + (x1 - x0) * 0.15, x1 - (x1 - x0) * 0.1, y1 + u * 1.5, RED))
        else:
            x0, y0, x1, y1 = txt.box
            extra.append(b.underline(cx - (x1 - x0) * 0.3, cx + (x1 - x0) * 0.3, y1 + u * 1.8, b.accent if False else BLUE))
        add(t[0], txt, *extra)

    elif sh.shape == "number":
        value = d["value"]
        size = u * (20 if P else 24)
        if P:
            nx, ny = cx, oy + H * 0.36
            ix, iy, isz = cx, oy + H * 0.62, u * 30
            lx, ly = cx, oy + H * 0.47
        else:
            nx, ny = ox + W * 0.36, cy + size * 0.12
            ix, iy, isz = ox + W * 0.76, cy - u * 2, u * 32
            lx, ly = nx, ny + u * 19
        num = b.text(value, nx, ny, size, INK)
        x0, y0, x1, y1 = num.box
        ring = b.loop((x0 + x1) / 2, (y0 + y1) / 2 - u, (x1 - x0) / 2 + u * 7 + size * 0.1, (y1 - y0) / 2 + u * 4.2, RED)
        lab = b.text(_short(d.get("label", ""), 40), lx, ly, u * 7, INK, max_w=W * (0.8 if P else 0.5)) if d.get("label") else None
        if P and lab:  # a label on two lines pushes the picture down
            iy = max(iy, lab.box[3] + u * 3 + isz * 0.5)
        ic = b.icon(d.get("icon") or "", ix, iy, isz) if d.get("icon") else None
        add(t[0], num, ring)
        add(t[0] + 0.1, lab, ic)

    elif sh.shape in ("icons", "flow"):
        items = d["items"]
        n = len(items)
        side = P and n > 1  # portrait lists run down the page with the words beside the pictures
        if P and n == 1:
            pos, isz, gap = [(cx, cy - u * 6)], u * 42, W * 0.8
        elif P:
            gap = H * 0.7 / max(1, n)
            pos = [(cx, oy + H * 0.15 + gap * (k + 0.5)) for k in range(n)]
            isz = min(u * 34, gap * 0.62)
        else:
            gap = W * 0.84 / n
            pos = [(ox + W * 0.08 + gap * (k + 0.5), cy - u * 4) for k in range(n)]
            isz = u * (40 if n == 1 else 30 if n == 2 else 24)
        for k, (it, (x, y)) in enumerate(zip(items, pos)):
            ds = []
            if sh.shape == "flow" and k:
                px, py = pos[k - 1]
                if side:
                    ds.append(b.curve((px + isz * 0.55, py + isz * 0.25), (x + isz * 0.55, y - isz * 0.35), 0.35, BLUE))
                else:
                    ds.append(b.curve((px + isz * 0.6, py - u), (x - isz * 0.62, y - u), -0.18, BLUE))
            ic = b.icon(it.get("icon") or "", x - (isz * 0.25 if side else 0), y - (0 if side else u * 2), isz)
            ds.append(ic)
            if it.get("label"):
                if side:
                    ds.append(b.text(_short(it["label"], 28), x + isz * 0.45, y + u * 2, u * 6, INK, align="left"))
                else:
                    ds.append(b.text(_short(it["label"], 28), x, y + isz * 0.62 + u * 4.5, u * 6.2, INK, max_w=gap * 0.92))
            if not ic and it.get("label"):  # nothing to draw: the word is the picture
                ds = [b.text(_short(it["label"], 24), x, y, u * 9, INK, max_w=gap * 0.9)]
            add(t[k], *ds)

    elif sh.shape == "compare":
        L, R = d["left"], d["right"]
        if P:
            spots = [(cx, oy + H * 0.27), (cx, oy + H * 0.73)]
            div = b.line([(ox + W * 0.1, cy), (cx - u * 9, cy)], INK)
            vs = b.text("vs", cx, cy + u * 2.6, u * 9, RED)
            div2 = b.line([(cx + u * 9, cy), (ox + W * 0.9, cy)], INK)
        else:
            spots = [(ox + W * 0.27, cy - u * 3), (ox + W * 0.73, cy - u * 3)]
            div = b.line([(cx, oy + H * 0.16), (cx, oy + H * 0.86)], INK)
            vs = b.text("vs", cx, oy + H * 0.12, u * 9, RED)
            div2 = None
        add(start, div, div2, vs)
        boxes = []
        for k, (it, (x, y)) in enumerate(zip((L, R), spots)):
            isz = u * 28
            ic = b.icon(it.get("icon") or "", x, y - u * 4, isz)
            lab = b.text(_short(it.get("label", ""), 26), x, y + isz * 0.5 + u * 5, u * 7, INK, max_w=W * (0.8 if P else 0.4))
            val = b.text(it["value"], x, y + isz * 0.5 + u * 14, u * 8.5, BLUE) if it.get("value") else None
            boxes.append((x, y, isz))
            add(t[k], ic, lab, val)
        if d.get("winner") in ("left", "right"):
            k = 0 if d["winner"] == "left" else 1
            x, y, isz = boxes[k]
            add(max(t) + 0.6, b.loop(x, y + u * 2, isz * 0.75, isz * 0.8, GREEN))

    elif sh.shape == "timeline":
        items = d["items"]
        n = len(items)
        if P:
            x_line = ox + W * 0.22
            y0, y1 = oy + H * 0.14, oy + H * 0.88
            add(start, b.line([(x_line, y0), (x_line, y1)], INK, arrow=True))
            for k, it in enumerate(items):
                y = y0 + (y1 - y0) * (k + 0.5) / n
                tick = b.line([(x_line - u * 2, y), (x_line + u * 2, y)], INK)
                yr = b.text(it.get("year", ""), x_line + u * 5, y + u * 2.5, u * 8, BLUE, align="left")
                lab = b.text(_short(it.get("label", ""), 26), x_line + u * 5, y + u * 10, u * 5.5, INK, align="left", max_w=W * 0.62)
                add(t[k], tick, yr, lab)
        else:
            y_line = cy + u * 2
            x0, x1 = ox + W * 0.06, ox + W * 0.94
            add(start, b.line([(x0, y_line), (x1, y_line)], INK, arrow=True))
            for k, it in enumerate(items):
                x = x0 + (x1 - x0) * (k + 0.5) / n
                tick = b.line([(x, y_line - u * 2), (x, y_line + u * 2)], INK)
                yr = b.text(it.get("year", ""), x, y_line - u * 5, u * 9, BLUE)
                lab = b.text(_short(it.get("label", ""), 26), x, y_line + u * 10, u * 5.6, INK, max_w=(x1 - x0) / n * 0.92)
                add(t[k], tick, yr, lab)

    elif sh.shape == "bars":
        items = d["items"]
        vals = [_value(i.get("value", "")) for i in items]
        top = max(vals) or 1
        n = len(items)
        base_y = oy + H * (0.8 if not P else 0.78)
        area_h = H * (0.5 if not P else 0.45)
        x0, x1 = ox + W * 0.14, ox + W * 0.86
        title = b.text(_short(d.get("title", ""), 40), cx, oy + H * 0.14, u * 8, INK, max_w=W * 0.86) if d.get("title") else None
        add(start, title, b.line([(x0 - u * 2, base_y), (x1 + u * 2, base_y)], INK))
        bw = (x1 - x0) / n * 0.56
        for k, (it, v) in enumerate(zip(items, vals)):
            x = x0 + (x1 - x0) * (k + 0.5) / n
            h = max(u * 3, area_h * v / top)
            outline = b.line([(x - bw / 2, base_y), (x - bw / 2, base_y - h), (x + bw / 2, base_y - h), (x + bw / 2, base_y)], INK)
            colour = RED if v == top and n > 1 else b.accent
            fill = b.hachure(x - bw / 2 + u * 0.6, base_y - h + u * 0.6, bw - u * 1.2, h - u * 1.2, colour)
            val = b.text(it.get("value", ""), x, base_y - h - u * 2.5, u * 7.5, INK)
            lab = b.text(_short(it.get("label", ""), 18), x, base_y + u * 7, u * 5.2, INK, max_w=(x1 - x0) / n * 0.95)
            add(t[k], outline, fill, val, lab)

    elif sh.shape == "trend":
        up = d.get("direction", "up") == "up"
        x0, x1 = ox + W * 0.16, ox + W * 0.84
        y0, y1 = oy + H * 0.24, oy + H * 0.8
        title = b.text(_short(d.get("title", ""), 40), cx, oy + H * 0.14, u * 8, INK, max_w=W * 0.86) if d.get("title") else None
        axes = b.line([(x0, y0), (x0, y1), (x1, y1)], INK)
        add(start, title, axes)
        pts = []
        for i in range(25):
            p = i / 24
            base = p ** 1.6 if up else 1 - p ** 0.7
            noise = 0.06 * math.sin(p * 17 + 1.3) + 0.04 * math.sin(p * 31)
            yy = y1 - (y1 - y0) * (0.1 + 0.78 * min(1, max(0, base + noise * (1 - p * 0.5))))
            pts.append((x0 + (x1 - x0) * (0.03 + 0.9 * p), yy))
        graph = b.line(pts, RED if not up else GREEN, u * 0.8, arrow=True, amp=u * 0.2)
        graph.speed = DRAW_SPEED * 0.7
        lab = b.text(_short(d.get("label", ""), 22), pts[-1][0] - u * 4, pts[-1][1] + (-u * 5 if up else u * 9), u * 6.5, INK, align="right") if d.get("label") else None
        add(t[0], graph, lab)

    elif sh.shape == "myth":
        size = u * (9 if P else 10.5)
        w1 = b.text(d["wrong"], cx, cy - u * (12 if P else 9), size, INK, max_w=W * 0.84)
        x0, y0, x1, y1 = w1.box
        strike = b.line([(x0 - u * 2, (y0 + y1) / 2 + u), (x1 + u * 2, (y0 + y1) / 2 - u * 1.5)], RED, u * 0.9)
        cross = b.text("myth", x1 + u * 2, y0 - u * 1, u * 5.5, RED, align="right")
        w2 = b.text(d["right"], cx, cy + u * (14 if P else 12), size, GREEN, max_w=W * 0.84)
        a0, b0, a1, b1 = w2.box
        add(t[0], w1)
        add(t[0] + 0.05, strike, cross)
        add(t[1], w2, b.underline(a0, a1, b1 + u * 1.4, GREEN))

    elif sh.shape == "quote":
        max_w = W * (0.8 if P else 0.72)
        size = u * (10 if P else 11)
        while size > u * 5.5 and len(b.wrap(d["text"], size, max_w)) > (5 if P else 3):
            size *= 0.9
        lines = b.wrap(d["text"], size, max_w)
        block = len(lines) * size * 1.12
        top = cy - block / 2 + size * 0.6 - u * 3
        q = b.text(d["text"], cx, top, size, INK, max_w=max_w)
        widest = max(b.measure(x, size) for x in lines)
        marks = b.text('"', cx - widest / 2 - u * 3, top - size * 0.35, size * 2.2, BLUE)
        by = b.text("- " + d["by"], cx + widest / 2, q.box[3] + u * 8, u * 6, BLUE, align="right") if d.get("by") else None
        add(t[0], marks, q, by)

    elif sh.shape == "person":
        who = doodles.person_for(d.get("mood", ""), b.rng.randrange(6))
        say, label = d.get("say", ""), d.get("label", "")
        aspect = who["w"] / who["h"]
        if P:
            ph = H * (0.62 if say else 0.78)
            pw = aspect * ph
            px0, py0 = cx - pw / 2, oy + H - ph
        else:
            ph = H * 0.86
            pw = aspect * ph
            px0 = (ox + W * 0.3 - pw / 2) if (say or label) else cx - pw / 2
            py0 = oy + H - ph
        body = b.person(who["id"], px0, py0, ph)
        add(t[0], body)
        hx0, hy0, hx1, hy1 = body.meta["head"]
        if say:
            # the most room the bubble may take, then a bubble the size of its words
            if P:
                room = (ox + W * 0.06, oy + H * 0.02, ox + W * 0.94, max(oy + H * 0.2, py0 - u * 4))
            else:
                room = (max(hx1 + u * 7, px0 + pw * 0.85), oy + H * 0.06, ox + W * 0.93, oy + H * 0.58)
            rx0, ry0, rx1, ry1 = room
            max_w = (rx1 - rx0) * 0.7
            size = u * (16 if len(say) <= 4 else 9 if P else 8.5)
            while size > u * 5 and (len(b.wrap(say, size, max_w)) > 3 or len(b.wrap(say, size, max_w)) * size * 1.12 > (ry1 - ry0) * 0.6):
                size *= 0.9
            lines = b.wrap(say, size, max_w)
            tw = max(b.measure(x, size) for x in lines)
            bw = min(rx1 - rx0, max(W * (0.4 if P else 0.2), tw / 0.68))
            bh = min(ry1 - ry0, max(H * (0.12 if P else 0.2), len(lines) * size * 1.12 / 0.56))
            if P:
                bx0 = min(max(rx0, cx - bw / 2), rx1 - bw)
                by0 = max(ry0, ry1 - bh)
                tip = (hx0 + (hx1 - hx0) * 0.72, hy0 - u * 1.5)
            else:
                bx0 = rx0
                by0 = min(max(ry0, hy0 - bh * 0.35), ry1 - bh)
                tip = (hx1 + u * 1.5, hy0 + (hy1 - hy0) * 0.62)
            box = (bx0, by0, bx0 + bw, by0 + bh)
            top = by0 + bh / 2 - len(lines) * size * 1.12 / 2 + size * 0.75
            words = b.text(say, bx0 + bw / 2, top, size, INK, max_w=max_w)
            add(t[1] if len(t) > 1 else t[0] + 0.6, *b.bubble(box, tip, d.get("bubble") == "think"), words)
        elif label:
            if P:
                add(t[0] + 0.1, b.text(_short(label, 40), cx, oy + H * 0.12, u * 9, INK, max_w=W * 0.86))
            else:
                lx = (max(hx1, px0 + pw) + ox + W) / 2
                lab = b.text(_short(label, 40), lx, cy, u * 11, INK, max_w=W * 0.42)
                x0, y0, x1, y1 = lab.box
                add(t[0] + 0.1, lab, b.underline(x0, x1, y1 + u * 1.6, b.accent if _light_enough(b.accent) else RED))

    elif sh.shape == "map":
        items = [(it, doodles.find_country(it.get("country", ""))) for it in d["items"]]
        items = [(it, c) for it, c in items if c]
        if not items:  # no outline for it: the names are written instead
            add(t[0], b.text(", ".join(it.get("label") or it.get("country", "") for it in d["items"]), cx, cy, u * 10, INK, max_w=W * 0.8))
        n = len(items)
        for k, (it, c) in enumerate(items):
            label = _short(it.get("label") or doodles.display(c), 26)
            value = it.get("value", "")
            if n == 1 and not P:
                mx, my, bw, bh = ox + W * 0.36, cy, W * 0.58, H * 0.8
                lx, ly, lw = ox + W * 0.79, cy - (u * 4 if value else -u * 2), W * 0.34
            elif n == 1:
                mx, my, bw, bh = cx, oy + H * 0.42, W * 0.86, H * 0.64
                lx, ly, lw = cx, oy + H * 0.86, W * 0.86
            elif P:
                row = H / n
                mx, my, bw, bh = ox + W * 0.32, oy + row * (k + 0.5), W * 0.52, row * 0.8
                lx, ly, lw = ox + W * 0.78, my - (u * 3 if value else -u * 2), W * 0.4
            else:
                gap = W * 0.86 / n
                mx, my, bw, bh = ox + W * 0.07 + gap * (k + 0.5), cy - u * 7, gap * 0.82, H * 0.56
                lx, ly, lw = mx, my + H * 0.28 + u * 6, gap * 0.9
            land = b.country(c, mx, my, bw, bh)
            size = u * (8 if n == 1 or P else 6.8)
            lab = b.text(label, lx, ly, size, INK, max_w=lw)
            val = b.text(value, lx, lab.box[3] + size * 1.25, size * 1.15, BLUE, max_w=lw) if value else None
            add(t[k], land, lab, val)

    elif sh.shape in ("cycle", "mindmap"):
        items = d["items"]
        n = len(items)
        ccx, ccy = cx, cy + u * 1.5
        rx, ry = (W * 0.33, H * 0.34) if not P else (W * 0.3, H * 0.27)
        isz = u * (14 if n > 4 else 16 if n > 3 else 18)
        lab_size = u * 6
        hub = None
        if sh.shape == "mindmap":
            centre = b.text(_short(d.get("center", ""), 24), ccx, ccy + u * 2, u * 7.5, INK, max_w=u * 36)
            x0, y0, x1, y1 = centre.box
            hub = ((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2 + u * 5, (y1 - y0) / 2 + u * 4)
            add(start, centre, b.loop(*hub, BLUE))
        spin = 0 if n % 2 else 180 / n
        spots = []
        for k, it in enumerate(items):
            a = math.radians(-90 + 360 * k / n + spin)
            x, y = ccx + rx * math.cos(a), ccy + ry * math.sin(a)
            label = _short(it.get("label", ""), 24)
            lw = min(b.measure(label, lab_size), u * 40)
            lines = len(b.wrap(label, lab_size, u * 40)) if label else 0
            has_icon = bool(it.get("icon")) and icons.exists(it.get("icon"))
            h = (isz if has_icon else 0) + u * 2 + lines * lab_size * 1.12
            bw = max(isz if has_icon else 0, lw)
            # keep the whole item on the page
            x = min(max(x, ox + bw / 2 + u * 4), ox + W - bw / 2 - u * 4)
            y = min(max(y, oy + h / 2 + u * 4), oy + H - h / 2 - u * 4)
            spots.append((x, y, bw, h, has_icon, label))
        for k, (x, y, bw, h, has_icon, label) in enumerate(spots):
            top = y - h / 2
            ds = []
            if hub:  # a line from the ring to the item, stopping short of both
                hx, hy, hrx, hry = hub
                ang = math.atan2(y - hy, x - hx)
                a0 = (hx + (hrx + u * 1.5) * math.cos(ang), hy + (hry + u * 1.5) * math.sin(ang))
                a1 = _box_edge((x - bw / 2 - u * 2, top - u * 2, x + bw / 2 + u * 2, top + h + u * 2), a0, (x, y))
                if math.dist(a0, a1) > u * 4:
                    ds.append(b.line([a0, a1], INK))
            ic = b.icon(items[k].get("icon") or "", x, top + isz / 2, isz) if has_icon else None
            ds.append(ic)
            if label:
                ly = top + (isz if has_icon else 0) + u * 2 + lab_size * 0.8
                ds.append(b.text(label, x, ly, lab_size if has_icon else lab_size * 1.3, INK, max_w=u * 40))
            if sh.shape == "cycle":
                x2, y2 = spots[(k + 1) % n][:2]
                pa = (x + (x2 - x) * 0.3, y + (y2 - y) * 0.3)
                pb = (x + (x2 - x) * 0.7, y + (y2 - y) * 0.7)
                add(t[k], *ds)
                add(t[k] + 0.2, b.curve(pa, pb, 0.25, BLUE))
                continue
            add(t[k], *ds)


def _box_edge(box, a, b):
    """Where the line from a (outside) to b (the box centre) meets the box."""
    x0, y0, x1, y1 = box
    best = b
    for k in range(1, 41):
        p = (a[0] + (b[0] - a[0]) * k / 40, a[1] + (b[1] - a[1]) * k / 40)
        if x0 <= p[0] <= x1 and y0 <= p[1] <= y1:
            return p
        best = p
    return best


def _value(s: str) -> float:
    m = re.search(r"\d[\d,]*\.?\d*", s or "")
    if not m:
        return 0.0
    v = float(m.group(0).replace(",", ""))
    low = s.lower()
    for word, mul in (("trillion", 1e12), ("billion", 1e9), ("million", 1e6), ("thousand", 1e3), ("k", 1e3)):
        if word in low:
            return v * mul
    return v


# ------------------------------------------------------------------ the pen's schedule
def _items(beat: Beat, fast: bool) -> list[tuple]:
    """What the pen does for a beat, in order: (kind, thing, seconds, start point, end point)."""
    out = []
    for dr in beat.drawings:
        if fast and dr.words:
            for wr in dr.words:
                out.append(("word", wr, max(0.12, (wr.x1 - wr.x0) / (TEXT_SPEED * 2.0)), (wr.x0, wr.y), (wr.x1, wr.y)))
        else:
            for st in dr.strokes:
                out.append(("stroke", st, max(dr.min_stroke, st.px / dr.speed), st.pts[0], st.pts[-1]))
        if dr.fill:
            f = dr.fill
            out.append(("fill", f, 0.45, (f["x"], f["y"] + f["h"] / 2), (f["x"] + f["w"], f["y"] + f["h"] / 2)))
    return out


def _with_hops(items: list[tuple]) -> tuple[list, float]:
    """Add the pen's little lifts between strokes (longer for a longer jump)."""
    plan, total, last = [], 0.0, None
    for it in items:
        hop = 0.0 if last is None else min(0.18, max(0.012, math.dist(last, it[3]) / 3500))
        plan.append((it, hop))
        total += hop + it[2]
        last = it[4]
    return plan, total


def schedule(pages: list[Page], board_size):
    """Give every stroke its start and length of time. Everything on a page is finished by its deadline:
    when the voice moves fast the pen speeds up, and long text is written a whole word per quick sweep.
    Returns (strokes, fills, word sweeps)."""
    strokes, fills, runs = [], [], []
    cursor = 0.0
    rest = (board_size[0] * 1.08, board_size[1] * 1.12)  # where the pen waits, off the board
    for page in pages:
        beats = sorted(page.beats, key=lambda bt: bt.t)
        end_of_shot = page.deadline if page.deadline is not None else page.shot.end - 0.3
        cursor = max(cursor, page.shot.start + 0.4, page.not_before)  # one pen: never two things drawn at once
        for k, beat in enumerate(beats):
            t0 = max(beat.t, cursor)
            nxt = max(beats[k + 1].t, t0) if k + 1 < len(beats) else end_of_shot
            budget = max(0.35, min(nxt, end_of_shot) - t0 - 0.1)
            plan, ideal = _with_hops(_items(beat, False))
            if ideal > budget * 1.6 and any(dr.words for dr in beat.drawings):
                plan, ideal = _with_hops(_items(beat, True))
            squeeze = max(1.0, ideal / budget)
            t = t0
            for (kind, obj, d, _a, _z), hop in plan:
                t += hop / squeeze
                d = d / squeeze
                if kind == "stroke":
                    obj.t, obj.dur, obj.rest, obj.board = frame(t), max(1 / FPS, frame(d)), rest, page.board
                    strokes.append(obj)
                elif kind == "fill":
                    obj["t"], obj["dur"], obj["rest"], obj["board"] = frame(t), max(1 / FPS, frame(d)), rest, page.board
                    fills.append(obj)
                else:  # a word in one sweep: each letter appears as the pen passes over it
                    span = max(1e-6, obj.x1 - obj.x0)
                    for st in obj.strokes:
                        cx = sum(p[0] for p in st.pts) / len(st.pts)
                        f = min(1.0, max(0.0, (cx - obj.x0) / span))
                        st.t, st.dur, st.rest, st.swept = frame(t + d * 0.72 * f), max(1 / FPS, frame(d * 0.3)), rest, True
                        st.board = page.board
                        strokes.append(st)
                    runs.append({"t": frame(t), "dur": max(1 / FPS, frame(d)), "x0": obj.x0, "x1": obj.x1, "y": obj.y,
                                 "size": obj.size, "rest": rest, "board": page.board})
                t += d
            cursor = t + 0.05
    return strokes, fills, runs


def pen_track(strokes: list[Stroke], fills: list[dict], runs: list[dict], duration: float):
    """Where the pen tip is on every frame (canvas coordinates)."""
    events = []  # (t0, t1, fn(p) -> point, resting place)
    for st in strokes:
        if st.swept:
            continue
        pts = st.pts
        cum = [0.0]
        for k in range(1, len(pts)):
            cum.append(cum[-1] + math.dist(pts[k - 1], pts[k]))
        total = cum[-1] or 1e-9

        def at(p, pts=pts, cum=cum, total=total):
            s = ease(p) * total
            lo, hi = 0, len(cum) - 1
            while lo < hi - 1:
                mid = (lo + hi) // 2
                if cum[mid] <= s:
                    lo = mid
                else:
                    hi = mid
            seg = (cum[hi] - cum[lo]) or 1e-9
            f = (s - cum[lo]) / seg
            return (pts[lo][0] + (pts[hi][0] - pts[lo][0]) * f, pts[lo][1] + (pts[hi][1] - pts[lo][1]) * f)

        events.append((st.t, st.t + st.dur, at, st.rest, st.board))
    for fl in fills:  # scribble across the box while the colour goes in
        x, y, w, h = fl["x"], fl["y"], fl["w"], fl["h"]

        def at(p, x=x, y=y, w=w, h=h):
            zig = (p * 6) % 2
            zig = zig if zig < 1 else 2 - zig
            return (x + w * p, y + h * (0.15 + 0.7 * zig))

        events.append((fl["t"], fl["t"] + fl["dur"], at, fl["rest"], fl["board"]))
    for r in runs:  # a quick word: the tip runs along it, bobbing up and down like handwriting
        letters = max(1.0, (r["x1"] - r["x0"]) / (r["size"] * 0.42))

        def at(p, r=r, letters=letters):
            return (r["x0"] + (r["x1"] - r["x0"]) * p, r["y"] + r["size"] * 0.16 * math.sin(p * letters * 2 * math.pi))

        events.append((r["t"], r["t"] + r["dur"], at, r["rest"], r["board"]))
    events.sort(key=lambda e: e[0])
    n = int(duration * FPS) + 2
    track = []
    k = 0
    for f in range(n):
        t = f / FPS
        while k + 1 < len(events) and events[k + 1][0] <= t:
            k += 1
        if not events:
            track.append(None)
            continue
        e0, e1, fn, rest, board = events[k]
        if e0 <= t <= e1:
            track.append(fn((t - e0) / max(1e-6, e1 - e0)))
            continue
        if t < e0:  # before the first stroke: the pen waits off the board
            track.append(_off(fn(0), rest, _ramp(e0 - t)))
            continue
        nxt = events[k + 1] if k + 1 < len(events) else None
        last = fn(1)
        if nxt is None:
            track.append(_off(last, rest, _ramp(t - e1)))
            continue
        gap = nxt[0] - e1
        first = nxt[2](0)
        if gap <= 1.4 and nxt[4] == board:  # short pause on the same board: glide to the next stroke's start
            p = ease(min(1, max(0, (t - e1) / gap)))
            track.append((last[0] + (first[0] - last[0]) * p, last[1] + (first[1] - last[1]) * p))
        else:  # long pause: the pen leaves the board and comes back
            out_p = _ramp(t - e1)
            in_p = _ramp(nxt[0] - t)
            track.append(_off(last, rest, out_p) if (t - e1) < gap / 2 else _off(first, nxt[3], in_p))
    return track


def _ramp(dt: float, length: float = 0.4) -> float:
    return ease(min(1.0, max(0.0, dt / length)))


def _off(p, rest, amount):
    """Between the point p (amount 0) and the resting place off the board (amount 1)."""
    return (p[0] + (rest[0] - p[0]) * amount, p[1] + (rest[1] - p[1]) * amount)


# ------------------------------------------------------------------ boards: which ideas share a board
CAP = {False: 3, True: 4}  # the most ideas on one board: landscape (side by side), portrait (two rows of two)
HOLD = 0.6  # a finished board stays this long, complete, before it is wiped
WIPES = {"rows": 1.15, "columns": 1.15, "fade": 0.75}  # seconds each way of clearing the board takes
LINKS = {"so", "then", "this", "that", "that's", "thats", "which", "because", "therefore", "thus", "hence", "and",
         "now", "as", "it", "these", "those", "result", "meaning", "means"}  # words that carry the story on


@dataclass
class Sheet:
    """One board: an optional heading (the chapter's title) and the ideas drawn on it, in order."""
    head: Shot | None
    cells: list[Shot]
    wipe: str = ""  # how it is cleared ("" for the last board)
    wipe_t: float = 0.0

    @property
    def shots(self) -> list[Shot]:
        return ([self.head] if self.head else []) + self.cells


def _is_heading(sh: Shot, chapter_starts: list[float]) -> bool:
    return sh.shape == "title" and (bool(sh.data.get("hook")) or any(abs(sh.start - c) < 0.05 for c in chapter_starts))


def sheets(shots: list[Shot], portrait: bool, chapter_starts: list[float]) -> list[Sheet]:
    """Group the shots into boards: a new board for each chapter, and more boards when a chapter has more
    ideas than fit (shared out evenly, so no board is left with one lonely drawing)."""
    cap = CAP[portrait]
    segs: list[list[Shot]] = []
    for sh in shots:
        solo = sh.shape in quizboard.SOLO
        if not segs or _is_heading(sh, chapter_starts) or solo or segs[-1][-1].shape in quizboard.SOLO:
            segs.append([])
        segs[-1].append(sh)
    out = []
    for seg in segs:
        head = seg[0] if len(seg) > 1 and _is_heading(seg[0], chapter_starts) else None
        body = seg[1:] if head else seg
        n = max(1, math.ceil(len(body) / cap))
        k = 0
        for i in range(n):
            size = len(body) // n + (1 if i < len(body) % n else 0)
            out.append(Sheet(head if i == 0 else None, body[k:k + size]))
            k += size
    return [sh for sh in out if sh.shots]


def _area(W: int, H: int, captions: bool) -> tuple:
    """The part of the frame drawings may use."""
    if H > W and not captions:  # a Short without captions (a quiz): clear of the app's buttons at the bottom
        return (W * 0.06, H * 0.05, W * 0.94, H * 0.8)
    if H > W:  # Shorts: the drawings stay above the captions
        return (W * 0.05, H * 0.04, W * 0.95, H * 0.62)
    if captions:  # a long video with captions: a strip at the bottom stays free for them
        return (W * 0.04, H * 0.05, W * 0.96, H * 0.8)
    return (W * 0.04, H * 0.06, W * 0.96, H * 0.94)


def _cells(k: int, box: tuple, portrait: bool, gap: float) -> list[tuple]:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    if k <= 1:
        return [box]
    if not portrait:  # side by side, read left to right
        cw = (w - gap * (k - 1)) / k
        return [(x0 + i * (cw + gap), y0, x0 + i * (cw + gap) + cw, y1) for i in range(k)]
    ch = (h - gap) / 2
    if k == 2:
        return [(x0, y0, x1, y0 + ch), (x0, y0 + ch + gap, x1, y1)]
    cw = (w - gap) / 2
    top = [(x0, y0, x1, y0 + ch)] if k == 3 else [(x0, y0, x0 + cw, y0 + ch), (x0 + cw + gap, y0, x1, y0 + ch)]
    return top + [(x0, y0 + ch + gap, x0 + cw, y1), (x0 + cw + gap, y0 + ch + gap, x1, y1)]


DESIGN = {False: (194, 100), True: (100, 115)}  # the board shapes the layouts were made for, in units: wide, tall


def _in_cell(b: Board, page: Page, cell: tuple, unit: float):
    """Lay a shot out on a board of the shape its layout was made for, then fit the drawing into its cell
    (so nothing spills out of its part of the board or crowds the next idea, and a small drawing grows)."""
    keep = (b.w, b.h, b.u, b.portrait, b.top)
    x0, y0, x1, y1 = cell
    cw, ch = x1 - x0, y1 - y0
    tall = cw / ch < 1.3  # nearer the tall shape than the wide one
    b.w, b.h = DESIGN[tall][0] * unit, DESIGN[tall][1] * unit
    b.u, b.portrait, b.top = unit, tall, 0.0
    page.ox, page.oy = 0.0, 0.0
    try:
        layout(b, page)
    finally:
        b.w, b.h, b.u, b.portrait, b.top = keep
    drawings = [dr for bt in page.beats for dr in bt.drawings]
    if not drawings:
        return
    bx0 = min(dr.box[0] for dr in drawings)
    by0 = min(dr.box[1] for dr in drawings)
    bx1 = max(dr.box[2] for dr in drawings)
    by1 = max(dr.box[3] for dr in drawings)
    bw, bh = max(1.0, bx1 - bx0), max(1.0, by1 - by0)
    s = min(cw * 0.94 / bw, ch * 0.94 / bh, 1.1)
    tx = x0 + (cw - bw * s) / 2 - bx0 * s
    ty = y0 + (ch - bh * s) / 2 - by0 * s
    for dr in drawings:
        _move(dr, s, tx, ty)
    page.ox, page.oy = x0, y0


def _move(dr: Drawing, s: float, tx: float, ty: float):
    """Scale a finished drawing by s and move it by (tx, ty): the picture and everything the pen follows."""
    def pt(p):
        return (p[0] * s + tx, p[1] * s + ty)

    dr.svg = f'<g transform="translate({tx:.1f} {ty:.1f}) scale({s:.4f})">{dr.svg}</g>'
    for st in dr.strokes:
        st.pts = [pt(q) for q in st.pts]
        st.px *= s
    for wr in dr.words:
        wr.x0, wr.x1, wr.y, wr.size = wr.x0 * s + tx, wr.x1 * s + tx, wr.y * s + ty, wr.size * s
    x0, y0 = pt(dr.box[:2])
    x1, y1 = pt(dr.box[2:])
    dr.box = (x0, y0, x1, y1)
    if dr.fill:
        f = dr.fill
        f.setdefault("rw", f["w"])  # the colour's own width, which the page animates
        f["x"], f["y"] = pt((f["x"], f["y"]))
        f["w"], f["h"] = f["w"] * s, f["h"] * s


def _heading(b: Board, page: Page, band: tuple):
    """A chapter's title, written across the top of its board and underlined."""
    x0, y0, x1, y1 = band
    text = page.shot.data.get("text", "")
    size = (y1 - y0) * 0.62
    while size > (y1 - y0) * 0.3 and len(b.wrap(text, size, (x1 - x0) * 0.9)) > 1:
        size *= 0.92
    txt = b.text(text, (x0 + x1) / 2, y0 + (y1 - y0) * 0.66, size, INK, max_w=(x1 - x0) * 0.9)
    tx0, _ty0, tx1, ty1 = txt.box
    line = b.underline(tx0 - b.u, tx1 + b.u, ty1 + b.u * 1.2, RED)
    page.beats.append(Beat(page.shot.times[0] if page.shot.times else page.shot.start + 0.3, [txt, line]))


def _links(sh: Shot) -> bool:
    first = next((re.sub(r"[^a-z']", "", w.text.lower()) for w in sh.words if re.sub(r"[^a-z']", "", w.text.lower())), "")
    return first in LINKS


def _arrow_between(b: Board, a: tuple, z: tuple, gap: float) -> Drawing:
    """A short curved arrow from one idea's cell to the next one's, across the gap between them."""
    ca = ((a[0] + a[2]) / 2, (a[1] + a[3]) / 2)
    cz = ((z[0] + z[2]) / 2, (z[1] + z[3]) / 2)
    mx, my = (ca[0] + cz[0]) / 2, (ca[1] + cz[1]) / 2
    dx, dy = cz[0] - ca[0], cz[1] - ca[1]
    n = math.hypot(dx, dy) or 1
    half = gap * 0.95
    p0 = (mx - dx / n * half, my - dy / n * half)
    p1 = (mx + dx / n * half, my + dy / n * half)
    return b.curve(p0, p1, -0.22, BLUE)


def _wipe_path(kind: str, box: tuple, W: float) -> tuple[list, float]:
    """The eraser's zig-zag across the board: (points, band width)."""
    x0, y0, x1, y1 = box
    over = W * 0.12
    pts = []
    if kind == "rows":
        n = 3
        band = (y1 - y0) / n * 1.2
        for r in range(n):
            y = y0 + (r + 0.5) * (y1 - y0) / n
            xs = (x0 - over, x1 + over) if r % 2 == 0 else (x1 + over, x0 - over)
            pts += [(xs[0], y), (xs[1], y)]
    else:
        n = 4 if (x1 - x0) > (y1 - y0) else 3
        band = (x1 - x0) / n * 1.2
        for c in range(n):
            x = x0 + (c + 0.5) * (x1 - x0) / n
            ys = (y0 - over, y1 + over) if c % 2 == 0 else (y1 + over, y0 - over)
            pts += [(x, ys[0]), (x, ys[1])]
    return pts, band


# ------------------------------------------------------------------ the page
CSS = """
html, body { margin: 0; background: %(paper)s; }
#root { position: relative; width: %(w)dpx; height: %(h)dpx; overflow: hidden; background: %(paper)s; }
.board { position: absolute; inset: 0; background:
  radial-gradient(ellipse at 30%% 20%%, rgba(255,255,255,.9) 0%%, rgba(255,255,255,0) 55%%),
  radial-gradient(ellipse at 50%% 50%%, %(paper)s 55%%, #eceae4 140%%); }
.page { position: absolute; left: 0; top: 0; width: %(w)dpx; height: %(h)dpx; }
.page svg { position: absolute; left: 0; top: 0; overflow: visible; }
.st { fill: none; stroke-linecap: round; stroke-linejoin: round; opacity: 0; }
.sd { fill: none; stroke-linecap: round; stroke-linejoin: round; }
.er { fill: none; stroke: #000; stroke-linecap: round; stroke-linejoin: round; }
#pen { position: absolute; left: 0; top: 0; width: %(pen)dpx; height: %(pen)dpx; will-change: transform; z-index: 10; }
#pen img, #eraser img { width: 100%%; height: 100%%; display: block; }
#eraser { position: absolute; left: 0; top: 0; opacity: 0; will-change: transform; z-index: 11; }
.vignette { position: absolute; inset: 0; pointer-events: none;
  background: radial-gradient(ellipse at center, rgba(0,0,0,0) 62%%, rgba(40,36,30,.10) 100%%); }
"""

RUNTIME = r"""
const tl = gsap.timeline({ paused: true });
const byId = (id) => document.getElementById(id);
for (const [id, t, d] of SPEC.strokes) {
  const el = byId(id); if (!el) continue;
  const L = parseFloat(el.style.strokeDashoffset);
  tl.set(el, { opacity: 1 }, t);
  tl.fromTo(el, { strokeDashoffset: L }, { strokeDashoffset: 0, duration: d, ease: "sine.inOut", immediateRender: false }, t);
}
for (const [id, t, d, w] of SPEC.fills) {
  const el = byId(id); if (el) tl.to(el, { attr: { width: w }, duration: d, ease: "none" }, t);
}
const eraser = byId("eraser");
for (const w of SPEC.wipes) {
  const el = byId(w.id); if (!el) continue;
  if (w.kind === "fade") { tl.to(el, { opacity: 0, duration: w.d, ease: "power1.inOut" }, w.t); continue; }
  const L = parseFloat(el.style.strokeDashoffset);
  tl.fromTo(el, { strokeDashoffset: L }, { strokeDashoffset: 0, duration: w.d, ease: "none", immediateRender: false }, w.t);
  tl.set(eraser, { opacity: 1, width: w.ew, height: w.eh, rotation: w.rot, x: w.keys[0][2] - w.ew / 2, y: w.keys[0][3] - w.eh / 2 }, w.t);
  for (const [t, d, x, y] of w.keys.slice(1)) tl.to(eraser, { x: x - w.ew / 2, y: y - w.eh / 2, duration: d, ease: "none" }, t);
  tl.set(eraser, { opacity: 0 }, w.t + w.d);
}
for (const [sel, t, d, o] of SPEC.fades || []) {
  const els = document.querySelectorAll(sel); if (els.length) tl.to(els, { opacity: o, duration: d, ease: "power1.out" }, t);
}
for (const [id, t] of SPEC.pops || []) {
  const el = byId(id); if (!el) continue;
  tl.fromTo(el, { opacity: 0, scale: 0.9, transformOrigin: "50% 50%" }, { opacity: 1, scale: 1, duration: 0.28, ease: "back.out(2.2)", immediateRender: false }, t);
}
for (const [id, a, z] of SPEC.flashes || []) {
  const el = byId(id); if (!el) continue;
  tl.set(el, { opacity: 1 }, a); tl.set(el, { opacity: 0 }, z);
}
for (const m of SPEC.timers || []) {
  const g = byId(m.id), arc = byId(m.arc); if (!g || !arc) continue;
  tl.fromTo(g, { opacity: 0, scale: 0.6, transformOrigin: "50% 50%" }, { opacity: 1, scale: 1, duration: 0.3, ease: "back.out(2)", immediateRender: false }, m.show);
  tl.fromTo(arc, { strokeDashoffset: 0 }, { strokeDashoffset: m.len, duration: m.d, ease: "none", immediateRender: false }, m.t);
  tl.set(arc, { attr: { stroke: "#d22f2f" } }, m.red);
  tl.to(g, { opacity: 0, duration: 0.35, ease: "power1.in" }, m.hide);
}
const pen = byId("pen"), track = SPEC.pen, nib = SPEC.nib;
function placePen(t) {
  const f = Math.max(0, Math.min(track.length / 2 - 1, Math.round(t * SPEC.fps)));
  gsap.set(pen, { x: track[2 * f] - nib, y: track[2 * f + 1] - nib });
}
placePen(0);
tl.to({}, { duration: SPEC.duration, ease: "none", onUpdate: function () { placePen(this.time()); } }, 0);
tl.set({}, {}, SPEC.duration);
window.__timelines = window.__timelines || {};
window.__timelines.main = tl;
"""


def build(clock: Clock, size: tuple[int, int], accent: str, seed: int = 0, caption_space: bool = False):
    """The whiteboard film for a storyboard on the clock.
    Returns (css, body, runtime, spec, sound events, asset files)."""
    W, H = size
    portrait = H > W
    area = _area(W, H, caption_space)
    ax0, ay0, ax1, ay1 = area
    b = Board(round(ax1 - ax0), round(ay1 - ay0), accent, seed)
    rng = random.Random(seed * 7 + 3)
    gap = (W if not portrait else H) * 0.05
    boards = sheets(clock.shots, portrait, [c[0] for c in clock.chapters])
    pages: list[Page] = []
    extras = {"fades": [], "flashes": [], "timers": [], "sounds": [], "pops": []}
    for bi, sheet in enumerate(boards):
        cells_box = area
        if sheet.cells and sheet.cells[0].shape in quizboard.SOLO:
            sh = sheet.cells[0]
            page = Page(sh, ax0, ay0, board=bi)
            if sh.shape == "quiz":
                got = quizboard.layout_question(b, page, area, portrait, accent)
            else:
                got = quizboard.layout_card(b, page, area, portrait)
            for k_, v in got.items():
                extras[k_] += v
            pages.append(page)
            continue
        if sheet.head:
            band_h = (ay1 - ay0) * (0.15 if not portrait else 0.14)
            page = Page(sheet.head, ax0, ay0, board=bi)
            _heading(b, page, (ax0, ay0, ax1, ay0 + band_h))
            pages.append(page)
            cells_box = (ax0, ay0 + band_h + gap * 0.3, ax1, ay1)
        rects = _cells(len(sheet.cells), cells_box, portrait, gap)
        for k, (sh, cell) in enumerate(zip(sheet.cells, rects)):
            page = Page(sh, cell[0], cell[1], board=bi)
            _in_cell(b, page, cell, b.u)
            if k and _links(sh):  # the voice carries the story on from the idea before: an arrow says so
                when = min(sh.start + 0.25, min((bt.t for bt in page.beats), default=sh.start + 0.25) - 0.02)
                page.beats.append(Beat(when, [_arrow_between(b, rects[k - 1], cell, gap)]))
            pages.append(page)
    # when each board is wiped: complete and held for a moment, cleared just as the next one begins
    last_kind = ""
    for bi in range(len(boards) - 1):
        nxt = boards[bi + 1]
        kinds = ["rows", "columns"] if nxt.head else ["rows", "columns", "fade"]
        if portrait and nxt.cells and nxt.cells[0].shape in quizboard.SOLO:
            kinds = ["fade"]  # a quick round moves on quickly
        kinds = [k for k in kinds if k != last_kind] or kinds
        kind = rng.choice(kinds)
        last_kind = kind
        t_next = nxt.shots[0].start
        wipe_t = frame(max(t_next - 0.45, boards[bi].shots[-1].start + 1.2))
        boards[bi].wipe, boards[bi].wipe_t = kind, wipe_t
        for page in pages:
            if page.board == bi and page.shot is boards[bi].shots[-1]:
                page.deadline = wipe_t - HOLD
            if page.board == bi + 1:
                page.not_before = wipe_t + WIPES[kind] + 0.05
    for page in pages:  # an earlier idea on a board also finishes before the next one is drawn
        if page.deadline is None:
            page.deadline = page.shot.end - 0.3
    strokes, fills, runs = schedule(pages, (W, H))
    pen_size = round(300 * b.u * 0.8 / 10.8)
    nib = 27.3 * pen_size / 300
    track = pen_track(strokes, fills, runs, clock.duration)
    flat = []
    for p in track:
        p = p or (W * 2, H * 2)
        flat += [round(p[0], 1), round(p[1], 1)]
    wipes, html_pages = [], []
    for bi, sheet in enumerate(boards):
        inner = "".join(dr.svg for page in pages if page.board == bi for bt in page.beats for dr in bt.drawings)
        a = max(0.0, sheet.shots[0].start - 0.2)
        e = clock.duration if not sheet.wipe else min(clock.duration, sheet.wipe_t + WIPES[sheet.wipe] + 0.1)
        gid = f"w{bi}"
        if sheet.wipe in ("rows", "columns"):
            pts, band = _wipe_path(sheet.wipe, (0, 0, W, H) if not portrait else (0, 0, W, ay1 + H * 0.02), W)
            L = svgpath.length(pts)
            d = WIPES[sheet.wipe]
            eid = f"e{bi}"
            inner = (f'<mask id="m{gid}" maskUnits="userSpaceOnUse" x="{-W}" y="{-H}" width="{W * 3}" height="{H * 3}">'
                     f'<rect x="{-W}" y="{-H}" width="{W * 3}" height="{H * 3}" fill="#fff"/>'
                     f'<path id="{eid}" class="er" d="{svgpath.to_d(pts, 1)}" stroke-width="{band:.0f}" '
                     f'style="stroke-dasharray:{L:.1f} {L + 400:.1f};stroke-dashoffset:{L:.1f}"/></mask>'
                     f'<g mask="url(#m{gid})">{inner}</g>')
            keys, cum = [[sheet.wipe_t, 0, pts[0][0], pts[0][1]]], 0.0
            for k in range(1, len(pts)):
                seg = math.dist(pts[k - 1], pts[k])
                keys.append([round(sheet.wipe_t + d * cum / L, 3), round(d * seg / L, 3), round(pts[k][0], 1), round(pts[k][1], 1)])
                cum += seg
            ew, eh = band * 0.98, band * 0.98 * 190 / 440  # the eraser's long side spans the band
            wipes.append({"kind": sheet.wipe, "t": sheet.wipe_t, "d": d, "id": eid, "keys": keys,
                          "ew": round(ew, 1), "eh": round(eh, 1), "rot": 90 if sheet.wipe == "rows" else 0})
        elif sheet.wipe == "fade":
            inner = f'<g id="{gid}">{inner}</g>'
            wipes.append({"kind": "fade", "t": sheet.wipe_t, "d": WIPES["fade"], "id": gid})
        html_pages.append(f'<div class="clip page" data-start="{frame(a):.3f}" data-duration="{frame(e - a):.3f}">'
                          f'<svg width="1" height="1">{inner}</svg></div>')
    spec = {
        "strokes": [[s.id, s.t, s.dur] for s in strokes],
        "fills": [[f["id"], f["t"], f["dur"], round(f.get("rw", f["w"]), 1)] for f in fills],
        "wipes": wipes, "pen": flat, "nib": round(nib, 2), "fps": FPS, "duration": clock.duration,
        "fades": extras["fades"], "flashes": extras["flashes"], "timers": extras["timers"], "pops": extras["pops"],
    }
    events = [(t, name, gain, 9, "always") for t, name, gain in extras["sounds"]]
    css = CSS % {"w": W, "h": H, "paper": PAPER, "pen": pen_size}
    body = (f'<div class="clip board" data-start="0" data-duration="{clock.duration:.3f}"></div>'
            f'{"".join(html_pages)}<div id="pen"><img src="assets/marker.svg" alt=""></div>'
            f'<div id="eraser"><img src="assets/eraser.svg" alt=""></div>'
            f'<div class="clip vignette" data-start="0" data-duration="{clock.duration:.3f}"></div>')
    return css, body, RUNTIME, spec, events, ["marker.svg", "eraser.svg"]


def escape(s: str) -> str:
    return html.escape(s, quote=True)
