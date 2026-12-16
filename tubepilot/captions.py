"""Burned-in captions as an ASS subtitle file (word-by-word highlight, like popular faceless channels)."""
from __future__ import annotations

from dataclasses import dataclass

from .config import hex_to_ass
from .tts import Word


@dataclass
class Overlay:
    text: str
    start: float
    end: float


def _ts(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _esc(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def chunk_words(words: list[Word], max_words: int, max_gap: float = 0.6) -> list[list[Word]]:
    chunks, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or w.start - cur[-1].end > max_gap):
            chunks.append(cur)
            cur = []
        cur.append(w)
        if w.text[-1:] in ".!?":
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def build_ass(
    words: list[Word],
    width: int,
    height: int,
    accent: str,
    font: str = "Anton",
    vertical: bool = False,
    overlays: list[Overlay] | None = None,
) -> str:
    if vertical:
        size, max_words, margin_v, align, upper = int(height * 0.06), 3, int(height * 0.30), 2, True
    else:
        size, max_words, margin_v, align, upper = int(height * 0.062), 5, int(height * 0.07), 2, True
    white, black, hi = "&H00FFFFFF", "&H00000000", hex_to_ass(accent)
    outline = max(3, size // 12)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{size},{white},{white},{black},&H80000000,0,0,0,0,100,100,1,0,1,{outline},2,{align},60,60,{margin_v},1
Style: Big,{font},{int(size * 1.9)},{hi},{hi},{black},&H80000000,0,0,0,0,100,100,1,0,1,{outline + 2},3,8,60,60,{int(height * 0.12)},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for chunk in chunk_words(words, max_words):
        end_of_chunk = chunk[-1].end
        for i, w in enumerate(chunk):
            start = w.start
            end = chunk[i + 1].start if i + 1 < len(chunk) else end_of_chunk + 0.15
            parts = []
            for j, x in enumerate(chunk):
                t = _esc(x.text.upper() if upper else x.text)
                parts.append(f"{{\\c{hi}}}{t}{{\\c{white}}}" if j == i else t)
            pop = "{\\fscx108\\fscy108\\t(0,90,\\fscx100\\fscy100)}" if i == 0 else ""
            lines.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Cap,,0,0,0,,{pop}{' '.join(parts)}")
    for o in overlays or []:
        fade = "{\\fad(150,200)}"
        lines.append(f"Dialogue: 1,{_ts(o.start)},{_ts(o.end)},Big,,0,0,0,,{fade}{_esc(o.text.upper())}")
    return head + "\n".join(lines) + "\n"
