"""Everything drawn on top of the footage, as one animated ASS subtitle file:
captions, chapter cards, stat reveals, quote cards, lists, comparisons, flashes, hooks.

ASS (libass, built into FFmpeg) supports moves, fades, scaling and vector boxes, which is
enough for clean motion graphics without a heavy video editor.
"""
from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass, field

from .config import hex_to_ass
from .styles import Style
from .tts import Word

WHITE, BLACK = "&H00FFFFFF&", "&H00000000&"


@dataclass
class Card:
    """A graphic shown over the footage. kind: chapter | stat | quote | list | compare | keyword | hook."""

    kind: str
    start: float
    end: float
    data: dict = field(default_factory=dict)


def _ts(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _esc(text: str) -> str:
    return str(text).replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ").strip()


def _wrap(text: str, chars: int, max_lines: int = 4) -> str:
    lines = textwrap.wrap(_esc(text), width=max(8, chars))[:max_lines]
    return "\\N".join(lines)


class AssBuilder:
    def __init__(self, w: int, h: int, style: Style, accent: str, gold: str = "#E8B04B"):
        self.w, self.h, self.st = w, h, style
        self.acc = hex_to_ass(accent)
        self.gold = hex_to_ass(gold)
        self.vertical = h > w
        self.events: list[str] = []

    # ---------------------------------------------------------- primitives
    def _ev(self, layer, start, end, style, text):
        if end - start < 0.04:
            return
        self.events.append(f"Dialogue: {layer},{_ts(start)},{_ts(end)},{style},,0,0,0,,{text}")

    def box(self, start, end, x1, y1, x2, y2, color="&H000000&", alpha=0x00, layer=5, extra=""):
        a = f"&H{alpha:02X}&"
        self._ev(layer, start, end, "Box", f"{{\\an7\\pos(0,0)\\1c{color}\\1a{a}{extra}\\p1}}m {x1:.0f} {y1:.0f} l {x2:.0f} {y1:.0f} {x2:.0f} {y2:.0f} {x1:.0f} {y2:.0f}{{\\p0}}")

    def dim(self, start, end, alpha=0x70, layer=4):
        self.box(start, end, 0, 0, self.w, self.h, "&H000000&", alpha, layer, "\\fad(220,220)")

    # ---------------------------------------------------------- captions
    def captions(self, words: list[Word], emphasis: set[str]):
        """Word-by-word captions: each word appears the moment it is spoken.

        Every event holds the whole line, with the words not spoken yet fully transparent,
        so the line is laid out once and never shifts while it fills in."""
        st = self.st
        chunks = _chunk(words, st.caption_words)
        for k, chunk in enumerate(chunks):
            end = chunk[-1].end + (0.25 if st.captions == "lower" else 0.12)
            if k + 1 < len(chunks):
                end = min(end, chunks[k + 1][0].start)  # never two lines on screen at once
            if st.captions == "lower":
                self._reveal(chunk, emphasis, "Cap", end, pop=False)
            else:
                self._reveal(chunk, emphasis, "CapBig", end, pop=True)

    def _word(self, w: Word) -> str:
        return _esc(w.text.upper() if self.st.caption_upper else w.text)

    def _reveal(self, chunk: list[Word], emphasis: set[str], style: str, chunk_end: float, pop: bool):
        hidden = "{\\alpha&HFF&}"
        start = chunk[0].start
        for i, w in enumerate(chunk):
            end = chunk[i + 1].start if i + 1 < len(chunk) else chunk_end
            if end - start < 0.05 and i + 1 < len(chunk):
                continue  # shorter than a frame or two: the next event starts here instead
            parts = []
            for j, x in enumerate(chunk[: i + 1]):
                key = _is_key(x.text, emphasis)
                if j < i:  # already spoken
                    parts.append(f"{{\\c{self.gold if pop else self.acc}}}{self._word(x)}{{\\c{WHITE}}}" if key else self._word(x))
                    continue
                # the word being spoken right now
                if pop:
                    col = self.gold if key else self.acc
                    anim = "\\alpha&H60&\\fscy135\\t(0,110,\\alpha&H00&\\fscy100)"
                else:
                    col = self.acc if key else WHITE
                    anim = "\\alpha&HB0&\\blur3\\t(0,140,\\alpha&H00&\\blur0)"
                parts.append(f"{{\\c{col}{anim}}}{self._word(x)}{{\\c{WHITE}\\alpha&H00&\\fscy100\\blur0}}")
            text = " ".join(parts)
            rest = chunk[i + 1:]
            if rest:
                text += " " + hidden + " ".join(self._word(x) for x in rest)
            lead = "{\\fad(80,0)}" if start == chunk[0].start else ""
            self._ev(10, start, end, style, lead + text)
            start = end

    # ---------------------------------------------------------- cards
    def card(self, c: Card):
        fn = getattr(self, f"_card_{c.kind}", None)
        if fn:
            fn(c.start, c.end, c.data)

    def _card_hook(self, s, e, d):
        y = self.h * (0.2 if self.vertical else 0.16)
        self._ev(20, s, e, "Title", f"{{\\an5\\pos({self.w / 2:.0f},{y:.0f})\\c{self.acc}\\fscx125\\fscy125\\t(0,160,\\fscx100\\fscy100)\\fad(0,200)}}{_wrap(d['text'].upper(), 16, 2)}")

    def _card_keyword(self, s, e, d):
        y = self.h * (0.2 if self.vertical else 0.14)
        self._ev(20, s, e, "Title", f"{{\\an5\\pos({self.w / 2:.0f},{y:.0f})\\c{self.acc}\\fscx120\\fscy120\\t(0,150,\\fscx100\\fscy100)\\fad(100,200)}}{_esc(d['text']).upper()}")

    def _card_chapter(self, s, e, d):
        W, H = self.w, self.h
        self.box(s, e, 0, 0, W, H, "&H0E0B0C&", 0, 15, "\\fad(150,350)")
        kicker = f"CHAPTER {d.get('number', '')}".strip()
        self._ev(16, s + 0.1, e, "Kicker", f"{{\\an5\\pos({W / 2:.0f},{H * 0.38:.0f})\\c{self.acc}\\fsp{H * 0.008:.0f}\\fad(250,300)}}{kicker}")
        self._ev(16, s + 0.2, e, "Title", f"{{\\an5\\move({W / 2:.0f},{H * 0.52:.0f},{W / 2:.0f},{H * 0.5:.0f},0,400)\\fad(300,300)}}{_wrap(d['title'].upper(), 22, 2)}")
        lw = W * 0.12
        self.box(s + 0.35, e, W / 2 - lw / 2, H * 0.62, W / 2 + lw / 2, H * 0.62 + max(4, H * 0.006), self.acc, 0, 16, "\\fad(200,300)")

    def _card_stat(self, s, e, d):
        W, H = self.w, self.h
        self.dim(s, e, 0x80)
        sy = H * (0.36 if self.vertical else 0.44)
        self._ev(16, s, e, "Stat", f"{{\\an5\\pos({W / 2:.0f},{sy:.0f})\\c{self.acc}\\fscx135\\fscy135\\t(0,200,\\fscx100\\fscy100)\\fad(120,250)}}{_esc(d['value'])}")
        if d.get("label"):
            chars = int(W * 0.75 / (H * (0.034 if self.vertical else 0.052) * 0.55))
            ly = H * (0.43 if self.vertical else 0.58)
            self._ev(16, s + 0.25, e, "Body", f"{{\\an8\\move({W / 2:.0f},{ly + 25:.0f},{W / 2:.0f},{ly:.0f},0,350)\\fad(250,250)}}{_wrap(d['label'], chars, 2)}")

    def _card_quote(self, s, e, d):
        W, H = self.w, self.h
        self.dim(s, e, 0x55)
        x = W * (0.1 if self.vertical else 0.16)
        y = H * (0.32 if self.vertical else 0.3)
        width = W * (0.8 if self.vertical else 0.66)
        size = H * (0.032 if self.vertical else 0.052)
        chars = int(width / (size * 0.55))
        text = _wrap(f"“{d['text']}”", chars, 5)
        n_lines = text.count("\\N") + 1
        bar_h = n_lines * size * 1.25 + (size * 1.4 if d.get("by") else 0)
        self.box(s + 0.1, e, x - W * 0.025, y, x - W * 0.025 + max(6, W * 0.005), y + bar_h, self.acc, 0, 16, "\\fad(200,250)")
        self._ev(16, s + 0.15, e, "Quote", f"{{\\an7\\fs{size:.0f}\\move({x - 30:.0f},{y:.0f},{x:.0f},{y:.0f},0,350)\\fad(300,250)}}{text}")
        if d.get("by"):
            self._ev(16, s + 0.5, e, "Body", f"{{\\an7\\pos({x:.0f},{y + n_lines * size * 1.25 + size * 0.3:.0f})\\c{self.gold}\\fad(250,250)}}— {_esc(d['by'])}")

    def _card_list(self, s, e, d):
        W, H = self.w, self.h
        items = [i for i in d.get("items", []) if str(i).strip()][:4]
        if not items:
            return
        self.dim(s, e, 0x60)
        step = H * 0.13
        y0 = H * 0.5 - (len(items) * step) / 2 + (H * 0.05 if d.get("title") else 0)
        x = W * 0.22
        if d.get("title"):
            self._ev(16, s, e, "Kicker", f"{{\\an7\\pos({x:.0f},{y0 - H * 0.1:.0f})\\c{self.acc}\\fad(200,250)}}{_esc(d['title']).upper()}")
        gap = min(0.9, max(0.35, (e - s - 1.2) / len(items)))
        for i, item in enumerate(items):
            t = s + 0.2 + i * gap
            y = y0 + i * step
            self._ev(16, t, e, "Num", f"{{\\an4\\fs{H * 0.1:.0f}\\pos({x:.0f},{y + H * 0.04:.0f})\\c{self.acc}\\fscx130\\fscy130\\t(0,150,\\fscx100\\fscy100)\\fad(120,250)}}{i + 1}")
            self._ev(16, t, e, "Body", f"{{\\an4\\fs{H * 0.064:.0f}\\move({x + W * 0.065:.0f},{y + H * 0.04:.0f},{x + W * 0.05:.0f},{y + H * 0.04:.0f},0,250)\\fad(200,250)}}{_esc(item)[:60]}")

    def _card_compare(self, s, e, d):
        W, H = self.w, self.h
        self.dim(s, e, 0x60)
        y = H * 0.45
        lx, rx = W * 0.3, W * 0.7
        chars = int(W * 0.32 / (H * 0.075 * 0.55))
        self._ev(16, s, e, "Body", f"{{\\an5\\move({lx - 60:.0f},{y:.0f},{lx:.0f},{y:.0f},0,300)\\fad(200,250)\\fs{H * 0.075:.0f}}}{_wrap(d.get('left', ''), chars, 3)}")
        self._ev(16, s + 0.35, e, "Body", f"{{\\an5\\move({rx + 60:.0f},{y:.0f},{rx:.0f},{y:.0f},0,300)\\fad(200,250)\\fs{H * 0.075:.0f}}}{_wrap(d.get('right', ''), chars, 3)}")
        self._ev(17, s + 0.2, e, "Title", f"{{\\an5\\pos({W / 2:.0f},{y:.0f})\\c{self.acc}\\fscx150\\fscy150\\t(0,180,\\fscx100\\fscy100)\\fad(100,250)}}VS")

    def flash(self, t):
        self.box(t, t + 0.16, 0, 0, self.w, self.h, "&HFFFFFF&", 0x50, 30, "\\fad(0,150)")

    # ---------------------------------------------------------- output
    def render(self) -> str:
        W, H, st = self.w, self.h, self.st
        cap = int(H * st.caption_scale)
        cap_margin = int(H * (0.28 if self.vertical else (0.07 if st.captions == "lower" else 0.12)))
        out = max(2, cap // 14)
        body = int(H * (0.034 if self.vertical else 0.052))
        styles = [
            f"Style: Cap,Poppins SemiBold,{cap},{WHITE},{WHITE},&H00000000&,&H96000000&,0,0,0,0,100,100,0,0,1,{max(2, cap // 18)},2,2,{int(W * 0.12)},{int(W * 0.12)},{cap_margin},1",
            f"Style: CapBig,{st.caption_font},{cap},{WHITE},{WHITE},&H00000000&,&H96000000&,0,0,0,0,100,100,1,0,1,{out + 2},3,2,60,60,{cap_margin},1",
            "Style: Box,Arial,20,&H00000000&,&H00000000&,&H00000000&,&H00000000&,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1",
            f"Style: Title,Anton,{int(H * (0.075 if self.vertical else 0.11))},{WHITE},{WHITE},&H00000000&,&H96000000&,0,0,0,0,100,100,1,0,1,{out + 2},3,5,60,60,0,1",
            f"Style: Stat,Anton,{int(H * (0.11 if self.vertical else 0.2))},{WHITE},{WHITE},&H00000000&,&H96000000&,0,0,0,0,100,100,1,0,1,{out + 3},4,5,60,60,0,1",
            f"Style: Kicker,Poppins,{int(H * (0.026 if self.vertical else 0.038))},{WHITE},{WHITE},&H00000000&,&H00000000&,-1,0,0,0,100,100,2,0,1,0,0,5,60,60,0,1",
            f"Style: Body,Poppins SemiBold,{body},{WHITE},{WHITE},&H00000000&,&H96000000&,0,0,0,0,100,100,0,0,1,{max(2, body // 20)},2,5,60,60,0,1",
            f"Style: Quote,Poppins SemiBold,{body},{WHITE},{WHITE},&H00000000&,&H96000000&,0,1,0,0,100,100,0,0,1,{max(2, body // 20)},2,7,60,60,0,1",
            f"Style: Num,Anton,{int(body * 1.6)},{WHITE},{WHITE},&H00000000&,&H96000000&,0,0,0,0,100,100,0,0,1,{out},2,4,60,60,0,1",
        ]
        return (
            f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            + "\n".join(styles)
            + "\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            + "\n".join(self.events)
            + "\n"
        )


def _is_key(word: str, emphasis: set[str]) -> bool:
    core = re.sub(r"[^\w$%]", "", word).lower()
    return bool(core) and (core in emphasis or bool(re.search(r"\d|\$|%", word)))


def _chunk(words: list[Word], max_words: int, max_gap: float = 0.6) -> list[list[Word]]:
    chunks, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or w.start - cur[-1].end > max_gap):
            chunks.append(cur)
            cur = []
        cur.append(w)
        if w.text[-1:] in ".!?" or (max_words > 4 and w.text[-1:] in ",;:" and len(cur) >= 3):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks
