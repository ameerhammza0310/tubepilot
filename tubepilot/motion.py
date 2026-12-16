"""Motion graphics with HyperFrames: HTML + GSAP rendered to a transparent video layer.

The editor (render.py) decides *what* appears *when* (a list of Moments). This module turns them into one
HyperFrames composition, renders it as a transparent WebM, and tells FFmpeg how to lay it over the footage.

To keep rendering fast, only the moments are rendered, packed back to back ("packed timeline"). A single
FFmpeg setpts expression moves every frame back to its real time in the video, so one overlay covers the
whole video without rendering the empty stretches in between.

If HyperFrames (Node 22.19+) is not installed, or a render fails, available() / render_overlay() say so
and the editor falls back to its built-in FFmpeg graphics, so a video never fails because of this layer.
"""
from __future__ import annotations

import html
import json
import logging
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .config import FONT_DIR
from .graphics import parse_number
from .media_tools import FPS

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
MOTION_DIR = Path(os.environ.get("TUBEPILOT_MOTION_DIR") or ROOT / "motion")
GAP = 0.4  # empty seconds between moments in the packed timeline
MERGE = GAP + 0.15  # moments closer than this in the video are rendered as one stretch
RENDER_TIMEOUT = 60 * 60
BROWSER_FILE = MOTION_DIR / ".browser-path"   # written by deploy/motion.sh on ARM servers


def _browser_env() -> dict:
    """Point HyperFrames at the browser motion.sh installed (ARM Linux has no Google build)."""
    if os.environ.get("HYPERFRAMES_BROWSER_PATH"):
        return {}
    try:
        path = BROWSER_FILE.read_text().strip()
    except OSError:
        return {}
    return {"HYPERFRAMES_BROWSER_PATH": path} if path and Path(path).exists() else {}


# No telemetry or update checks. Chrome only opens pages TubePilot generated itself (all text escaped), and the
# systemd hardening blocks its sandbox, so it runs without one.
QUIET_ENV = {"HYPERFRAMES_NO_TELEMETRY": "1", "HYPERFRAMES_NO_UPDATE_CHECK": "1", "DO_NOT_TRACK": "1", "HYPERFRAMES_CHROME_SANDBOX": "0"}

# How long each kind normally stays on screen (seconds); the editor may shorten it.
LENGTH = {"stat": 3.8, "quote": 5.5, "compare": 4.8, "keyword": 2.6, "chapter": 1.9, "hook": 2.6,
          "number": 1.7, "word": 1.1, "subscribe": 4.6}
# Sound effects for each kind: (offset in seconds, sound)
SOUNDS = {
    "stat": [(0.0, "whoosh"), (0.15, "pop")], "compare": [(0.0, "whoosh"), (0.35, "whoosh"), (0.55, "impact")],
    "quote": [(0.0, "whoosh")], "keyword": [(0.0, "swish"), (0.12, "pop")], "chapter": [(0.0, "boom"), (0.05, "whoosh")],
    "hook": [(0.0, "impact")], "number": [(0.0, "pop")], "word": [(0.0, "impact")],
    "subscribe": [(0.0, "swish"), (1.45, "click"), (1.5, "ding")],
}


@dataclass
class Moment:
    kind: str
    start: float
    end: float
    data: dict = field(default_factory=dict)


@dataclass
class Overlay:
    path: Path
    setpts: str  # FFmpeg setpts expression that moves packed frames to their real time


# ------------------------------------------------------------------ availability
def _bin() -> Path:
    return MOTION_DIR / "node_modules" / ".bin" / "hyperframes"


@lru_cache(maxsize=1)
def _check() -> str:
    """'' when HyperFrames can render here, else the reason it cannot."""
    if os.environ.get("TUBEPILOT_MOTION", "").lower() in ("0", "off", "false"):
        return "turned off (TUBEPILOT_MOTION=off)"
    if not _bin().exists():
        return f"not installed ({MOTION_DIR}: run npm ci there)"
    node = shutil.which("node")
    if not node:
        return "Node.js is not installed"
    try:
        v = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=20).stdout.strip().lstrip("v")
        major, minor = (int(x) for x in v.split(".")[:2])
    except Exception:  # noqa: BLE001
        return "Node.js version unknown"
    if (major, minor) < (22, 19):
        return f"Node.js {v} is too old (needs 22.19 or newer)"
    return ""


def available() -> bool:
    return not _check()


def status() -> str:
    return _check() or "ready"


# ------------------------------------------------------------------ packing
def _frame(t: float) -> float:
    return round(t * FPS) / FPS


def _pack(moments: list[Moment]):
    """Group moments into stretches; returns (clusters, packed_starts) with frame-exact times."""
    ms = sorted(moments, key=lambda m: m.start)
    clusters: list[list[Moment]] = []
    spans: list[list[float]] = []
    for m in ms:
        if spans and m.start <= spans[-1][1] + MERGE:
            clusters[-1].append(m)
            spans[-1][1] = max(spans[-1][1], m.end)
        else:
            clusters.append([m])
            spans.append([m.start, m.end])
    starts, p = [], 0.0
    spans = [[_frame(a), _frame(b) + 1 / FPS] for a, b in spans]
    for a, b in spans:
        starts.append(_frame(p))
        p += (b - a) + GAP
    return clusters, spans, starts, _frame(p)


def _setpts(spans, starts) -> str:
    offs = [a - p for (a, _), p in zip(spans, starts)]
    expr = f"T+{offs[0]:.4f}"
    for i in range(1, len(spans)):
        expr += f"+{offs[i] - offs[i - 1]:.4f}*gte(T,{starts[i] - 0.5 / FPS:.4f})"
    return f"({expr})/TB"


# ------------------------------------------------------------------ composition
def _e(s) -> str:
    return html.escape(str(s or ""), quote=True)


def _letters(text: str) -> str:
    return "".join(f'<span class="ch">{_e(c) if c != " " else "&nbsp;"}</span>' for c in text)


def _words(text: str) -> str:
    return " ".join(f'<span class="w">{_e(w)}</span>' for w in text.split())


def _num(value: str) -> dict:
    n = parse_number(value)
    if not n:
        return {"text": value, "count": False}
    return {"text": value, "count": not n.is_year, "prefix": n.prefix, "value": n.value, "suffix": n.suffix,
            "decimals": n.decimals, "commas": n.commas,
            "pct": n.value if n.suffix.strip().startswith("%") and 0 < n.value <= 100 else None}


def _body(m: Moment, vertical: bool) -> tuple[str, dict]:
    """Inner HTML of a moment, plus the data its animation needs."""
    d, k = m.data, m.kind
    if k == "stat":
        num = _num(d.get("value", ""))
        bar = '<div class="bar"><i></i></div>' if num.get("pct") else ""
        return (f'<div class="dim"></div><div class="center"><div class="ring"></div><div class="num">{_e(num["text"])}</div>{bar}'
                f'<div class="label">{_e(d.get("label", ""))}</div></div>'), {"num": num}
    if k == "compare":
        a, b = _num(str(d.get("left", ""))), _num(str(d.get("right", "")))
        bars = bool(a.get("count") and b.get("count") and a["value"] > 0 and b["value"] > 0)
        top = max(a.get("value") or 1, b.get("value") or 1)
        side = lambda cls, txt, n: (f'<div class="cmp {cls}"><div class="cmp-t">{_e(txt)}</div>'  # noqa: E731
                                    + (f'<div class="cbar"><i style="--w:{100 * n["value"] / top:.1f}%"></i></div>' if bars else "") + "</div>")
        return ('<div class="dim"></div><div class="cmp-row">' + side("l", d.get("left", ""), a)
                + '<div class="vs">VS</div>' + side("r", d.get("right", ""), b) + "</div>"), {}
    if k == "list":
        items = [str(i) for i in d.get("items", []) if str(i).strip()][:4]
        lis = "".join(f'<div class="li"><span class="chk">{i + 1}</span><span class="lt">{_e(t[:60])}</span></div>' for i, t in enumerate(items))
        title = f'<div class="kick">{_e(d.get("title", ""))}</div>' if d.get("title") else ""
        return f'<div class="dim"></div><div class="list">{title}{lis}</div>', {"gap": d.get("gap", 0.8)}
    if k == "quote":
        by = f'<div class="by">— {_e(d["by"])}</div>' if d.get("by") else ""
        return f'<div class="dim"></div><div class="quote"><div class="qm">“</div><div class="qt">{_words(d.get("text", ""))}</div>{by}</div>', {}
    if k == "keyword":
        return f'<div class="kw"><div class="hl"></div><div class="kwt">{_letters(str(d.get("text", "")).upper())}</div></div>', {}
    if k == "chapter":
        return (f'<div class="wipe"></div><div class="center"><div class="kick">CHAPTER {_e(d.get("number", ""))}</div>'
                f'<div class="ctitle">{_letters(str(d.get("title", "")).upper())}</div><div class="cline"></div></div>'), {}
    if k == "hook":
        words = str(d.get("text", "")).upper().split()
        cut = max(1, len(words) // 2)
        return (f'<div class="hook"><div class="h1">{_e(" ".join(words[:cut]))}</div>'
                f'<div class="h2"><span>{_e(" ".join(words[cut:]))}</span></div></div>'), {}
    if k == "number":
        num = _num(d.get("value", ""))
        return f'<div class="pill"><span class="num">{_e(num["text"])}</span></div>', {"num": num}
    if k == "word":
        return f'<div class="slam"><span>{_e(str(d.get("text", "")).upper())}</span></div>', {"tilt": d.get("tilt", -4)}
    if k == "subscribe":
        bell = ('<svg class="bell" viewBox="0 0 24 24"><path d="M12 3a6 6 0 0 0-6 6v3.5L4.5 15v1h15v-1L18 12.5V9a6 6 0 0 0-6-6z"/>'
                '<path d="M10 18a2 2 0 0 0 4 0"/></svg>')
        cursor = '<svg class="cursor" viewBox="0 0 24 24"><path d="M5 3l14 8-6 1.6 3.6 6.4-2.6 1.4-3.6-6.4L6 18z"/></svg>'
        return (f'<div class="sub"><div class="sbtn"><span class="s1">SUBSCRIBE</span><span class="s2">SUBSCRIBED</span></div>'
                f'<div class="sbell">{bell}</div>{cursor}</div>'), {}
    return "", {}


def _css(w: int, h: int, accent: str, gold: str, vertical: bool) -> str:
    u = min(w, h) / 100
    return f"""
@font-face {{ font-family: Anton; src: url(fonts/Anton-Regular.ttf); }}
@font-face {{ font-family: Poppins; font-weight: 600; src: url(fonts/Poppins-SemiBold.ttf); }}
@font-face {{ font-family: Poppins; font-weight: 700; src: url(fonts/Poppins-Bold.ttf); }}
:root {{ --u: {u:.3f}px; --acc: {accent}; --gold: {gold}; }}
html, body {{ margin: 0; background: transparent; }}
#root {{ position: relative; width: {w}px; height: {h}px; overflow: hidden; font-family: Poppins, sans-serif; color: #fff; }}
.clip {{ position: absolute; inset: 0; }}
.dim {{ position: absolute; inset: 0; background: radial-gradient(ellipse at center, rgba(8,6,6,.55) 0%, rgba(8,6,6,.86) 75%); opacity: 0; }}
.center {{ position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: calc(var(--u)*2.2); }}
.ch, .w {{ display: inline-block; }}
.ring {{ position: absolute; width: calc(var(--u)*40); height: calc(var(--u)*40); border: calc(var(--u)*0.8) solid var(--acc); border-radius: 50%; opacity: 0; }}
.num {{ font-family: Anton; font-size: calc(var(--u)*{20 if vertical else 22}); line-height: 1; color: var(--acc); text-shadow: 0 calc(var(--u)*.8) calc(var(--u)*3) rgba(0,0,0,.55); white-space: nowrap; }}
.label {{ max-width: 76%; text-align: center; font-weight: 600; font-size: calc(var(--u)*{4.2 if vertical else 4.6}); line-height: 1.25; text-shadow: 0 2px 10px rgba(0,0,0,.6); }}
.bar {{ width: calc(var(--u)*{60 if vertical else 70}); height: calc(var(--u)*2); background: rgba(255,255,255,.22); border-radius: 99px; overflow: hidden; }}
.bar i {{ display: block; height: 100%; width: 0; background: var(--acc); border-radius: 99px; }}
.cmp-row {{ position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; gap: calc(var(--u)*5); }}
.cmp {{ width: 34%; padding: calc(var(--u)*4); background: rgba(20,16,16,.72); border: 2px solid rgba(255,255,255,.14); border-radius: calc(var(--u)*2.2); text-align: center; }}
.cmp.r {{ border-color: var(--acc); }}
.cmp-t {{ font-weight: 700; font-size: calc(var(--u)*5.4); line-height: 1.2; }}
.cbar {{ margin-top: calc(var(--u)*3); height: calc(var(--u)*2.2); background: rgba(255,255,255,.15); border-radius: 99px; overflow: hidden; }}
.cbar i {{ display: block; height: 100%; width: 0; background: #fff; border-radius: 99px; }}
.cmp.r .cbar i {{ background: var(--acc); }}
.vs {{ font-family: Anton; font-size: calc(var(--u)*11); color: var(--acc); text-shadow: 0 4px 24px rgba(0,0,0,.6); }}
.list {{ position: absolute; left: 18%; right: 12%; top: 50%; transform: translateY(-50%); display: flex; flex-direction: column; gap: calc(var(--u)*3); }}
.kick {{ font-weight: 700; letter-spacing: .3em; color: var(--acc); font-size: calc(var(--u)*3.2); }}
.li {{ display: flex; align-items: center; gap: calc(var(--u)*3); opacity: 0; }}
.chk {{ flex: none; display: grid; place-items: center; width: calc(var(--u)*9); height: calc(var(--u)*9); border-radius: 50%; background: var(--acc); color: #111; font-family: Anton; font-size: calc(var(--u)*5); }}
.lt {{ font-weight: 700; font-size: calc(var(--u)*5.6); text-shadow: 0 2px 12px rgba(0,0,0,.6); }}
.quote {{ position: absolute; left: {10 if vertical else 16}%; right: {10 if vertical else 16}%; top: 50%; transform: translateY(-50%); }}
.qm {{ font-family: Anton; font-size: calc(var(--u)*26); line-height: .6; color: var(--acc); }}
.qt {{ font-weight: 700; font-size: calc(var(--u)*{5 if vertical else 5.6}); line-height: 1.35; }}
.qt .w {{ opacity: 0; }}
.by {{ margin-top: calc(var(--u)*3); color: var(--gold); font-weight: 600; font-size: calc(var(--u)*3.6); opacity: 0; }}
.kw {{ position: absolute; left: 50%; top: {20 if vertical else 13}%; transform: translateX(-50%); padding: calc(var(--u)*1.2) calc(var(--u)*3); white-space: nowrap; }}
.kw .hl {{ position: absolute; inset: 0; background: var(--acc); transform: scaleX(0); transform-origin: left center; border-radius: calc(var(--u)*.8); }}
.kwt {{ position: relative; overflow: hidden; font-family: Anton; font-size: calc(var(--u)*{8.5 if vertical else 10}); line-height: 1.05; color: #111; }}
.wipe {{ position: absolute; inset: 0; background: #0e0b0c; transform: scaleX(0); transform-origin: left center; }}
.ctitle {{ font-family: Anton; font-size: calc(var(--u)*11); line-height: 1.05; text-align: center; max-width: 86%; overflow: hidden; }}
.cline {{ width: calc(var(--u)*14); height: calc(var(--u)*.8); background: var(--acc); transform: scaleX(0); }}
.hook {{ position: absolute; left: 6%; right: 6%; top: {17 if vertical else 12}%; text-align: center; }}
.h1 {{ font-family: Anton; font-size: calc(var(--u)*{10 if vertical else 9}); line-height: 1.05; text-shadow: 0 6px 28px rgba(0,0,0,.7); }}
.h2 {{ margin-top: calc(var(--u)*1.2); }}
.h2 span {{ display: inline-block; padding: 0 calc(var(--u)*2); background: var(--acc); color: #111; font-family: Anton; font-size: calc(var(--u)*{10 if vertical else 9}); line-height: 1.15; }}
.pill {{ position: absolute; {"left: 50%; top: 15%; transform: translateX(-50%);" if vertical else "right: 5%; top: 8%;"}
  padding: calc(var(--u)*1.2) calc(var(--u)*3.4); background: var(--acc); color: #111; border-radius: 99px;
  box-shadow: 0 calc(var(--u)*1) calc(var(--u)*4) rgba(0,0,0,.45); }}
.pill .num {{ color: #111; text-shadow: none; font-size: calc(var(--u)*{9 if vertical else 7}); }}
.slam {{ position: absolute; left: 0; right: 0; top: {30 if vertical else 22}%; text-align: center; }}
.slam span {{ display: inline-block; font-family: Anton; font-size: calc(var(--u)*{15 if vertical else 12}); line-height: 1; color: #fff;
  -webkit-text-stroke: calc(var(--u)*.5) #111; paint-order: stroke fill; text-shadow: calc(var(--u)*.9) calc(var(--u)*.9) 0 var(--acc); }}
.sub {{ position: absolute; {"left: 50%; top: 79%; transform: translateX(-50%);" if vertical else "right: 4%; bottom: 17%;"} display: flex; align-items: center; gap: calc(var(--u)*1.6); }}
.sbtn {{ position: relative; height: calc(var(--u)*7.4); min-width: calc(var(--u)*30); border-radius: 99px; background: #e62117; display: grid; place-items: center;
  font-weight: 700; font-size: calc(var(--u)*3.3); letter-spacing: .06em; box-shadow: 0 calc(var(--u)*.8) calc(var(--u)*3) rgba(0,0,0,.45); }}
.s1, .s2 {{ grid-area: 1 / 1; }}
.s2 {{ opacity: 0; color: #ddd; }}
.sbell {{ display: grid; place-items: center; width: calc(var(--u)*7.4); height: calc(var(--u)*7.4); border-radius: 50%; background: rgba(20,16,16,.8); }}
.bell {{ width: 55%; height: 55%; fill: #fff; stroke: #fff; stroke-width: 1; transform-origin: 50% 10%; }}
.cursor {{ position: absolute; width: calc(var(--u)*5.5); height: calc(var(--u)*5.5); fill: #fff; stroke: #111; stroke-width: 1.4; left: 40%; top: 60%; opacity: 0; filter: drop-shadow(0 2px 4px rgba(0,0,0,.5)); }}
"""


# One animation recipe per kind. Every recipe gets (section element, start time, length, data).
RUNTIME = r"""
const tl = gsap.timeline({ paused: true });
const q = (el, s) => el.querySelectorAll(s);
const fmt = (n, v) => {
  let body = v.toFixed(n.decimals);
  if (n.commas) body = Number(body).toLocaleString("en-US", { minimumFractionDigits: n.decimals, maximumFractionDigits: n.decimals });
  return n.prefix + body + n.suffix;
};
function countUp(el, n, t, dur) {
  if (!n || !n.count) return;
  const o = { v: 0 };
  el.textContent = fmt(n, 0);
  tl.to(o, { v: n.value, duration: dur, ease: "power3.out", onUpdate: () => (el.textContent = fmt(n, o.v)) }, t);
}
function outro(targets, t) { tl.to(targets, { opacity: 0, duration: 0.3, ease: "power1.in" }, t); }
const R = {
  stat(el, t, L, d) {
    const dim = q(el, ".dim"), num = q(el, ".num")[0];
    tl.to(dim, { opacity: 1, duration: 0.25 }, t);
    tl.fromTo(num, { scale: 1.7, opacity: 0 }, { scale: 1, opacity: 1, duration: 0.45, ease: "back.out(2.2)" }, t + 0.05);
    countUp(num, d.num, t + 0.05, 1.1);
    tl.fromTo(q(el, ".ring"), { scale: 0.2, opacity: 0.9 }, { scale: 2.4, opacity: 0, duration: 0.9, ease: "power2.out" }, t + 0.1);
    if (d.num && d.num.pct) tl.fromTo(q(el, ".bar i"), { width: "0%" }, { width: d.num.pct + "%", duration: 1.1, ease: "power3.out" }, t + 0.05);
    tl.fromTo(q(el, ".label"), { y: 30, opacity: 0 }, { y: 0, opacity: 1, duration: 0.45, ease: "power3.out" }, t + 0.35);
    outro(el.children, t + L - 0.3);
  },
  compare(el, t, L) {
    tl.to(q(el, ".dim"), { opacity: 1, duration: 0.25 }, t);
    tl.from(q(el, ".cmp.l"), { xPercent: -140, opacity: 0, duration: 0.5, ease: "power4.out" }, t + 0.05);
    tl.from(q(el, ".cmp.r"), { xPercent: 140, opacity: 0, duration: 0.5, ease: "power4.out" }, t + 0.35);
    tl.from(q(el, ".vs"), { scale: 3, rotation: -25, opacity: 0, duration: 0.4, ease: "back.out(2)" }, t + 0.55);
    q(el, ".cbar i").forEach((b, i) => tl.to(b, { width: b.style.getPropertyValue("--w"), duration: 0.9, ease: "power3.out" }, t + 0.8 + i * 0.3));
    outro(el.children, t + L - 0.3);
  },
  list(el, t, L, d) {
    tl.to(q(el, ".dim"), { opacity: 1, duration: 0.25 }, t);
    tl.from(q(el, ".kick"), { x: -40, opacity: 0, duration: 0.4, ease: "power3.out" }, t);
    q(el, ".li").forEach((li, i) => {
      const at = t + 0.25 + i * d.gap;
      tl.fromTo(li, { x: 60, opacity: 0 }, { x: 0, opacity: 1, duration: 0.4, ease: "power3.out" }, at);
      tl.from(li.querySelector(".chk"), { scale: 0, rotation: -90, duration: 0.4, ease: "back.out(2.5)" }, at);
    });
    outro(el.children, t + L - 0.3);
  },
  quote(el, t, L) {
    tl.to(q(el, ".dim"), { opacity: 1, duration: 0.3 }, t);
    tl.from(q(el, ".qm"), { scale: 0, rotation: -30, duration: 0.5, ease: "back.out(2)" }, t + 0.05);
    tl.to(q(el, ".qt .w"), { opacity: 1, duration: 0.25, stagger: Math.min(0.08, 1.6 / Math.max(1, q(el, ".qt .w").length)) }, t + 0.25);
    tl.to(q(el, ".by"), { opacity: 1, duration: 0.4 }, t + 1.3);
    outro(el.children, t + L - 0.35);
  },
  keyword(el, t, L) {
    tl.to(q(el, ".hl"), { scaleX: 1, duration: 0.35, ease: "power4.out" }, t);
    tl.from(q(el, ".ch"), { yPercent: 110, duration: 0.4, stagger: 0.025, ease: "power3.out" }, t + 0.1);
    tl.to(q(el, ".kw"), { scale: 1.05, duration: 0.12, yoyo: true, repeat: 1 }, t + 0.45);
    tl.to(q(el, ".hl"), { scaleX: 0, transformOrigin: "right center", duration: 0.3, ease: "power3.in" }, t + L - 0.3);
    tl.to(q(el, ".kwt"), { opacity: 0, duration: 0.2 }, t + L - 0.25);
  },
  chapter(el, t, L) {
    tl.to(q(el, ".wipe"), { scaleX: 1, duration: 0.35, ease: "power4.inOut" }, t);
    tl.from(q(el, ".kick"), { y: 20, opacity: 0, duration: 0.35 }, t + 0.3);
    tl.from(q(el, ".ctitle .ch"), { yPercent: 110, opacity: 0, duration: 0.45, stagger: 0.02, ease: "power3.out" }, t + 0.35);
    tl.to(q(el, ".cline"), { scaleX: 1, duration: 0.5, ease: "power3.out" }, t + 0.6);
    tl.to(q(el, ".center"), { opacity: 0, duration: 0.25 }, t + L - 0.45);
    tl.to(q(el, ".wipe"), { scaleX: 0, transformOrigin: "right center", duration: 0.35, ease: "power4.inOut" }, t + L - 0.38);
  },
  hook(el, t, L) {
    tl.from(q(el, ".h1"), { scale: 2.3, opacity: 0, rotation: -4, duration: 0.35, ease: "power4.out" }, t);
    tl.from(q(el, ".h2 span"), { scaleX: 0, transformOrigin: "left center", duration: 0.35, ease: "power4.out" }, t + 0.3);
    tl.to(q(el, ".hook"), { keyframes: { x: [0, -16, 13, -9, 6, -3, 0] }, duration: 0.32, ease: "none" }, t + 0.05);
    outro(el.children, t + L - 0.25);
  },
  number(el, t, L, d) {
    const p = q(el, ".pill");
    tl.fromTo(p, { scale: 0, opacity: 0 }, { scale: 1, opacity: 1, duration: 0.35, ease: "back.out(2.6)" }, t);
    countUp(q(el, ".num")[0], d.num, t + 0.05, 0.7);
    tl.to(p, { scale: 0.6, opacity: 0, duration: 0.22, ease: "power2.in" }, t + L - 0.22);
  },
  word(el, t, L, d) {
    const s = q(el, ".slam span");
    tl.fromTo(s, { scale: 2.2, opacity: 0, rotation: d.tilt * 2 }, { scale: 1, opacity: 1, rotation: d.tilt, duration: 0.18, ease: "power4.out" }, t);
    tl.to(s, { scale: 1.06, duration: 0.5, ease: "none" }, t + 0.18);
    tl.to(s, { scale: 0.8, opacity: 0, duration: 0.15, ease: "power2.in" }, t + L - 0.15);
  },
  subscribe(el, t, L) {
    const sub = q(el, ".sub"), btn = q(el, ".sbtn"), cur = q(el, ".cursor");
    tl.from(sub, { y: 120, opacity: 0, duration: 0.5, ease: "back.out(1.6)" }, t);
    tl.fromTo(cur, { opacity: 0, x: 140, y: 110 }, { opacity: 1, x: 0, y: 0, duration: 0.7, ease: "power2.out" }, t + 0.7);
    tl.to(btn, { scale: 0.9, duration: 0.08, yoyo: true, repeat: 1 }, t + 1.45);
    tl.to(btn, { backgroundColor: "#3b3b3b", duration: 0.15 }, t + 1.5);
    tl.to(q(el, ".s1"), { opacity: 0, duration: 0.1 }, t + 1.5);
    tl.to(q(el, ".s2"), { opacity: 1, duration: 0.15 }, t + 1.55);
    tl.to(q(el, ".bell"), { keyframes: { rotation: [0, 22, -18, 14, -10, 6, 0] }, duration: 0.8, ease: "none" }, t + 1.6);
    tl.to(cur, { opacity: 0, duration: 0.3 }, t + 2.3);
    tl.to(sub, { y: 120, opacity: 0, duration: 0.4, ease: "power2.in" }, t + L - 0.4);
  },
};
for (const m of MOMENTS) {
  const el = document.getElementById(m.id);
  if (el && R[m.kind]) R[m.kind](el, m.t, m.len, m.data || {});
}
tl.set({}, {}, DURATION);
window.__timelines = window.__timelines || {};
window.__timelines.main = tl;
"""


def build_composition(moments: list[Moment], size: tuple[int, int], accent: str, gold: str, out_dir: Path):
    """Write index.html (+ fonts, gsap) for the packed moments. Returns (spans, packed_starts, duration)."""
    w, h = size
    vertical = h > w
    clusters, spans, starts, total = _pack(moments)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "fonts").mkdir(exist_ok=True)
    for f in ("Anton-Regular.ttf", "Poppins-SemiBold.ttf", "Poppins-Bold.ttf"):
        if (FONT_DIR / f).exists():
            shutil.copy2(FONT_DIR / f, out_dir / "fonts" / f)
    gsap = MOTION_DIR / "node_modules" / "gsap" / "dist" / "gsap.min.js"
    if gsap.exists():
        shutil.copy2(gsap, out_dir / "gsap.min.js")
    sections, meta = [], []
    n = 0
    for cl, (a, _), p in zip(clusters, spans, starts):
        for m in cl:
            n += 1
            t = _frame(p + (m.start - a))
            length = max(0.3, _frame(m.end - m.start))
            inner, data = _body(m, vertical)
            sections.append(f'<section id="m{n}" class="clip k-{m.kind}" data-start="{t:.3f}" data-duration="{length:.3f}">{inner}</section>')
            meta.append({"id": f"m{n}", "kind": m.kind, "t": t, "len": length, "data": data})
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width={w}, height={h}">
<script src="gsap.min.js"></script>
<style>{_css(w, h, accent, gold, vertical)}</style></head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{total:.3f}" data-width="{w}" data-height="{h}" data-fps="{FPS}">
{chr(10).join(sections)}
</div>
<script>
const MOMENTS = {json.dumps(meta)};
const DURATION = {total:.3f};
{RUNTIME}
</script>
</body></html>
"""
    (out_dir / "index.html").write_text(page, encoding="utf-8")
    return spans, starts, total


def render_overlay(moments: list[Moment], size: tuple[int, int], accent: str, workdir: Path, gold: str = "#E8B04B") -> Overlay | None:
    """Render the moments to a transparent WebM. None when there is nothing to draw or it failed."""
    moments = [m for m in moments if m.end - m.start > 0.2]
    if not moments or not available():
        return None
    comp = workdir / "motion"
    if comp.exists():
        shutil.rmtree(comp)
    spans, starts, total = build_composition(moments, size, accent, gold, comp)
    out = workdir / "motion.webm"
    out.unlink(missing_ok=True)
    env = {**os.environ, **QUIET_ENV, **_browser_env()}
    cmd = [str(_bin()), "render", "--format", "webm", "--fps", str(FPS), "--output", str(out.resolve())]
    log.info("Rendering %d motion graphics (%.1fs of animation) with HyperFrames", len(moments), total)
    try:
        p = subprocess.run(cmd, cwd=comp, env=env, capture_output=True, text=True, timeout=RENDER_TIMEOUT)
    except subprocess.TimeoutExpired:
        log.warning("HyperFrames took too long; using the built-in graphics instead")
        return None
    if p.returncode != 0 or not out.exists():
        tail = re.sub(r"\x1b\[[0-9;]*m", "", (p.stderr or p.stdout or ""))[-1500:]
        log.warning("HyperFrames render failed; using the built-in graphics instead:\n%s", tail)
        return None
    return Overlay(out, _setpts(spans, starts))
