"""Quiz boards for the whiteboard: one question per board.

The pen writes the question number, the question and the options (A to D, each in a box) as the voice
reads them, and draws the country when the question is about a shape. A countdown ring appears and empties
while the numbers count down with a soft tick each second. Then the right answer is highlighted green with a
tick, the other options fade, and one line of explanation is written at the bottom.
Cards (the intro, each round's title and the score at the end) are written the same way.
"""
from __future__ import annotations

import math
import re

from . import doodles
from .timeline import Shot, frame

LETTERS = "ABCD"
HIGHLIGHT = "#7ddc98"  # a green highlighter (multiplied over the ink, so the writing stays readable)
TRACK = "#dedbd3"
LEVEL_COLOURS = {"Easy": "#15924a", "Medium": "#1f5fd1", "Hard": "#d22f2f"}
SOLO = ("quiz", "quizcard")  # each of these has a board to itself


def timing(sh: Shot) -> tuple[float, float]:
    """(when the countdown starts, when the answer is said): the long silence in the voice is the countdown."""
    words = sh.words
    count = float(sh.data.get("count", 5))
    if len(words) >= 2:
        gi = max(range(len(words) - 1), key=lambda i: words[i + 1].start - words[i].end)
        gap = words[gi + 1].start - words[gi].end
        if gap >= min(2.0, count * 0.6):
            reveal = words[gi + 1].start
            return frame(max(words[gi].end + 0.1, reveal - count)), frame(reveal)
    rel_c, rel_r = sh.data.get("t_count"), sh.data.get("t_reveal")
    if rel_c is not None and rel_r is not None:
        return frame(sh.start + rel_c), frame(sh.start + rel_r)
    mid = sh.start + (sh.end - sh.start) * 0.45
    return frame(mid), frame(mid + count)


def _fit(b, text: str, size: float, max_w: float, lines: int, floor: float = 0.45) -> float:
    s = size
    while s > size * floor and len(b.wrap(text, s, max_w)) > lines:
        s *= 0.93
    while s > size * floor and max(b.measure(w, s) for w in text.split()) > max_w:
        s *= 0.93
    return s


def _cls(dr, name: str):
    """Wrap a drawing so a class can fade it later."""
    if dr:
        dr.svg = f'<g class="{name}">{dr.svg}</g>'
    return dr


def _box(b, x0, y0, x1, y1, color, width):
    j = b.u * 0.25
    r = b.rng.uniform
    pts = [(x0 + r(-j, j), y0 + r(-j, j)), (x1 + r(-j, j), y0 + r(-j, j)), (x1 + r(-j, j), y1 + r(-j, j)),
           (x0 + r(-j, j), y1 + r(-j, j)), (x0 + b.u * 0.6, y0 + r(-j, j) * 0.5)]
    d = b.line(pts, color, width, amp=b.u * 0.12)
    d.speed = 3600.0  # a straight box is quick for a hand
    return d


def _static(dr, gid: str) -> str:
    """A pen drawing shown whole (no drawing-on): for the countdown numbers that flash."""
    svg = re.sub(r' style="stroke-dasharray:[^"]*"', "", dr.svg).replace('class="st"', 'class="sd"')
    return f'<g id="{gid}" opacity="0">{svg}</g>'


def _tick_mark(b, x, y, s, color):
    d = b.line([(x - s * 0.5, y), (x - s * 0.12, y + s * 0.42), (x + s * 0.6, y - s * 0.5)], color, b.u * 0.9, amp=b.u * 0.05)
    d.speed = 2400.0
    return d


def layout_question(b, page, area: tuple, portrait: bool, accent: str) -> dict:
    """Draw one question. Returns the extras the page needs: fades, flashes, timers and sounds."""
    from .whiteboard import BLUE, GREEN, INK, Beat, Drawing  # (circular at import time)

    sh: Shot = page.shot
    d = sh.data
    x0, y0, x1, y1 = area
    W, H = x1 - x0, y1 - y0
    u = b.u
    n = page.board
    opts = [str(o) for o in d.get("options", [])][:4]
    answer = int(d.get("answer", 0))
    count = int(d.get("count", 5))
    t_count, t_reveal = timing(sh)
    opts_done = t_count - float(sh.data.get("breath", 0.6))  # options all shown by now; the clock waits a breath
    start = max(sh.start + 0.35, (sh.words[0].start - 0.3) if sh.words else sh.start + 0.35)
    beats = page.beats
    add = lambda when, *ds: beats.append(Beat(frame(when), [x for x in ds if x]))  # noqa: E731
    fades, flashes, timers, sounds, pops = [], [], [], [], []
    country = doodles.by_code((d.get("picture") or {}).get("map", ""))

    # ---- the countdown ring (top right) and the header (top left)
    r = (H * 0.105) if not portrait else (W * 0.1)
    tcx, tcy = x1 - r - u * 1.2, y0 + r + u * 0.6
    head_size = u * (5.2 if not portrait else 5.6)
    label = f"Question {d.get('n', 1)}/{d.get('total', 1)}" if d.get("total", 1) > 1 else "Question"
    head = b.text(label, x0 + u, y0 + head_size * 1.05, head_size, BLUE, align="left")
    level = d.get("round", "")
    lvl = None
    if level:
        lx = head.box[2] + u * 3
        lvl = b.text(level, lx, y0 + head_size * 1.05, head_size * 0.85, LEVEL_COLOURS.get(level, INK), align="left")
        lvl_line = b.underline(lvl.box[0], lvl.box[2], lvl.box[3] + u * 0.6, LEVEL_COLOURS.get(level, INK))
    # ---- the question
    top = y0 + head_size * 1.9
    short_q = not country and len(d.get("text", "")) <= 24
    if portrait:
        q_w = W * 0.96
        size = _fit(b, d["text"], u * (12 if short_q else 9.0), q_w, 3)
        qx, align = x0 + W / 2, "center"
        top = max(top, tcy + r + u * 1.5)
    else:
        q_w = (tcx - r - u * 3) - (x0 + u)
        size = _fit(b, d["text"], u * (12 if short_q else 8.2), q_w, 2)
        qx, align = (x0 + u + q_w / 2, "center") if short_q else (x0 + u, "left")
    question = b.text(d["text"], qx, top + size * 0.95, size, INK, align=align, max_w=q_w)
    q_bottom = max(question.box[3], (tcy + r) if not portrait else 0) + u * 2.2
    add(start, head, lvl, lvl_line if lvl else None, question)

    # ---- the explanation's strip at the bottom, the options and the map in between
    ex_h = H * (0.12 if not portrait else 0.1)
    body = (x0, q_bottom, x1, y1 - ex_h)
    bx0, by0, bx1, by1 = body
    cells = []
    gap = u * 2.0
    k = len(opts)
    if country and not portrait:
        map_box = (bx0, by0, bx0 + (bx1 - bx0) * 0.4, by1)
        col = (map_box[2] + gap * 1.5, by0, bx1, by1)
        rows = k
        rh = (col[3] - col[1] - gap * (rows - 1)) / rows
        cells = [(col[0], col[1] + i * (rh + gap), col[2], col[1] + i * (rh + gap) + rh) for i in range(rows)]
    elif country and portrait:
        mh = (by1 - by0) * 0.44
        map_box = (bx0, by0, bx1, by0 + mh)
        oy0 = by0 + mh + gap
        rh = (by1 - oy0 - gap * (k - 1)) / k
        cells = [(bx0, oy0 + i * (rh + gap), bx1, oy0 + i * (rh + gap) + rh) for i in range(k)]
    else:
        map_box = None
        bw = bx1 - bx0
        size_try = u * 6.5
        two_cols = not portrait and k == 4 and max(b.measure(o, size_try) for o in opts) < (bw - gap) / 2 - u * 16
        if k == 2 and not portrait:
            cw = (bw - gap * 2) / 2
            ch = min(by1 - by0, H * 0.34)
            cy0 = by0 + (by1 - by0 - ch) / 2
            cells = [(bx0 + i * (cw + gap * 2), cy0, bx0 + i * (cw + gap * 2) + cw, cy0 + ch) for i in range(2)]
        elif two_cols:
            cw, ch = (bw - gap) / 2, (by1 - by0 - gap) / 2
            cells = [(bx0 + (i % 2) * (cw + gap), by0 + (i // 2) * (ch + gap), bx0 + (i % 2) * (cw + gap) + cw,
                      by0 + (i // 2) * (ch + gap) + ch) for i in range(4)]
        else:
            if portrait and k == 2:
                ch = min((by1 - by0 - gap) / 2, H * 0.16)
                oy0 = by0 + (by1 - by0 - 2 * ch - gap) / 2
                cells = [(bx0, oy0 + i * (ch + gap), bx1, oy0 + i * (ch + gap) + ch) for i in range(2)]
            else:
                rh = (by1 - by0 - gap * (k - 1)) / k
                cells = [(bx0, by0 + i * (rh + gap), bx1, by0 + i * (rh + gap) + rh) for i in range(k)]
    # boxes no taller than they need to be, packed together and centred in the space they have
    if cells:
        hmax = u * (13 if not portrait else 15)
        h = min(hmax, min(c[3] - c[1] for c in cells))
        rows = sorted({round(c[1], 1) for c in cells})
        gap2 = u * (3.0 if not portrait else 2.4)
        block = len(rows) * h + (len(rows) - 1) * gap2
        area_y0 = cells[0][1] if (country and portrait) else by0
        top = area_y0 + max(0.0, (by1 - area_y0 - block) / 2)
        cells = [(c[0], top + rows.index(round(c[1], 1)) * (h + gap2), c[2], top + rows.index(round(c[1], 1)) * (h + gap2) + h)
                 for c in cells]
    block_bottom = max((c[3] for c in cells), default=by1)

    if map_box:
        mx0, my0, mx1, my1 = map_box
        dr = b.country(country, (mx0 + mx1) / 2, (my0 + my1) / 2, (mx1 - mx0) * 0.92, (my1 - my0) * 0.92)
        add(start + 0.2, dr)

    # ---- the options, as the voice reads them (a quick round writes them straight away)
    said = [w for w in sh.words if w.start < t_count]
    opt_size = min(_fit(b, o, min(u * (8.0 if not portrait else 8.2), (c[3] - c[1]) * 0.6),
                        (c[2] - c[0]) - (c[3] - c[1]) - u * 5, 1, 0.5)
                   for o, c in zip(opts, cells)) if opts else u * 6
    when_opt = []
    from .timeline import find_words
    for i, o in enumerate(opts):
        j = find_words(o, said) if len(said) > 3 else -1
        when_opt.append(said[j].start - 0.25 if j >= 0 else None)
    quick = count <= 3  # a quick round: the boxes pop in at once, the pen only writes the question
    for i, (o, c) in enumerate(zip(opts, cells)):
        cx0, cy0, cx1, cy1 = c
        ch = cy1 - cy0
        box = _box(b, cx0, cy0, cx1, cy1, INK, u * 0.45)
        lr = ch * 0.32
        lcx, lcy = cx0 + ch * 0.5, (cy0 + cy1) / 2
        ring = b.loop(lcx, lcy, lr, lr, BLUE, u * 0.45)
        ring.speed = 2600.0
        letter = b.text(LETTERS[i], lcx, lcy + lr * 0.42, lr * 1.15, BLUE)
        txt = b.text(o, cx0 + ch * 0.95, lcy + opt_size * 0.36, opt_size, INK, align="left")
        if quick:
            pid = f"q{n}p{i}"
            svg = "".join(_static(x, "")[len('<g id="" opacity="0">'):-len("</g>")] for x in (box, ring, letter, txt))
            beats.append(Beat(frame(start), [Drawing(f'<g id="{pid}" class="q{n}o{i}" opacity="0">{svg}</g>', [], c)]))
            pops.append([pid, frame(min(start + 0.7 + i * 0.12, opts_done - 0.8 + i * 0.12))])
            continue
        t = when_opt[i] if when_opt[i] is not None else start + 0.5 + i * 0.05
        add(max(start + 0.3, t), *(_cls(x, f"q{n}o{i}") for x in (box, ring, letter, txt)))
    add(opts_done - 0.05)  # a fence: every option is on the board, then a breath, then the countdown

    # ---- the countdown: a ring that empties and numbers that count down (no pen)
    C = 2 * math.pi * r
    tid = f"tm{n}"
    digits = []
    for k_ in range(count, 0, -1):
        dg = b.text(str(k_), tcx, tcy + r * 0.38, r * 1.05, INK)
        gid = f"{tid}d{k_}"
        digits.append(_static(dg, gid))
        on = t_count + (count - k_)
        flashes.append([gid, frame(on), frame(on + 1.0)])
        sounds.append((frame(on), "tick", 0.5 if k_ > 1 else 0.65))
    svg = (f'<g id="{tid}" opacity="0"><circle cx="{tcx:.1f}" cy="{tcy:.1f}" r="{r:.1f}" fill="#fff" stroke="{TRACK}" '
           f'stroke-width="{u * 1.3:.1f}"/><circle id="{tid}a" cx="{tcx:.1f}" cy="{tcy:.1f}" r="{r:.1f}" fill="none" '
           f'stroke="{BLUE}" stroke-width="{u * 1.3:.1f}" stroke-linecap="round" stroke-dasharray="{C:.1f} {C + 10:.1f}" '
           f'stroke-dashoffset="0" transform="rotate(-90 {tcx:.1f} {tcy:.1f})"/>{"".join(digits)}</g>')
    page.beats.append(Beat(frame(t_count), [Drawing(svg, [], (tcx - r, tcy - r, tcx + r, tcy + r))]))
    timers.append({"id": tid, "arc": f"{tid}a", "t": frame(t_count), "d": float(count), "len": round(C, 1),
                   "show": frame(t_count - 0.15), "hide": frame(t_reveal + 0.15), "red": frame(t_count + count - 1)})

    # ---- the answer: highlighted green, a tick, the others fade; then one line of explanation
    if 0 <= answer < len(cells):
        cx0, cy0, cx1, cy1 = cells[answer]
        fid = b.nid("f")
        pad = u * 0.5
        hl = (f'<clipPath id="c{fid}"><rect id="{fid}" x="{cx0 - pad:.1f}" y="{cy0 - pad:.1f}" width="0" '
              f'height="{cy1 - cy0 + 2 * pad:.1f}"/></clipPath><g clip-path="url(#c{fid})" style="mix-blend-mode:multiply">'
              f'<rect x="{cx0 + pad:.1f}" y="{cy0 + pad:.1f}" width="{cx1 - cx0 - 2 * pad:.1f}" height="{cy1 - cy0 - 2 * pad:.1f}" '
              f'rx="{u:.1f}" fill="{HIGHLIGHT}" opacity=".75"/></g>')
        fill = Drawing(hl, [], (cx0, cy0, cx1, cy1),
                       {"id": fid, "x": cx0 - pad, "y": cy0 - pad, "w": cx1 - cx0 + 2 * pad, "h": cy1 - cy0 + 2 * pad})
        ch = cy1 - cy0
        tick = _tick_mark(b, cx1 - ch * 0.55, (cy0 + cy1) / 2, ch * 0.5, GREEN)
        add(t_reveal, fill, tick)
        sounds.append((frame(t_reveal), "ding", 0.8))
        for i in range(len(cells)):
            if i != answer:
                fades.append([f".q{n}o{i}", frame(t_reveal + 0.45), 0.4, 0.25])
    explain = d.get("explain", "")
    if explain:
        es = _fit(b, explain, u * (5.8 if not portrait else 6.2), W * 0.94, 2, 0.55)
        lines = len(b.wrap(explain, es, W * 0.94))
        ey = min(block_bottom + u * 3.5 + es * 0.8, y1 - es * 1.12 * (lines - 1) - es * 0.3)
        ex = b.text(explain, x0 + W / 2, ey, es, GREEN, max_w=W * 0.94)
        add(t_reveal + 0.75, ex)
    return {"fades": fades, "flashes": flashes, "timers": timers, "sounds": sounds, "pops": pops}


def layout_card(b, page, area: tuple, portrait: bool) -> dict:
    """A card: a title and a few short lines (the intro, a round's title, the score table)."""
    from .whiteboard import BLUE, INK, RED, Beat

    sh: Shot = page.shot
    d = sh.data
    x0, y0, x1, y1 = area
    W, H = x1 - x0, y1 - y0
    u = b.u
    cx = x0 + W / 2
    start = sh.start + 0.35
    end = sh.end - 0.6
    lines = [str(x) for x in d.get("lines", [])][:5]
    icon_name = d.get("icon", "")
    stars = int(d.get("stars", 0))
    title_size = _fit(b, d.get("title", ""), u * (13 if not portrait else 12), W * 0.9, 2)
    block = title_size * 1.3 + (len(lines) * u * 8.5) + (u * 16 if (icon_name or stars) else 0)
    top = y0 + max(u * 2, (H - block) / 2) + title_size * 0.9
    if portrait:
        top = y0 + H * 0.2
    pics = []
    if stars:
        s = u * 10
        for i in range(stars):
            sx = cx + (i - (stars - 1) / 2) * s * 1.25
            pics.append(b.icon("star", sx, top - title_size * 0.9 - s * 0.7, s, INK))
    elif icon_name:
        pics.append(b.icon(icon_name, cx, top - title_size * 0.9 - u * 8, u * 13, INK))
    if pics:
        top += u * 4
    title = b.text(d.get("title", ""), cx, top, title_size, INK, max_w=W * 0.9)
    under = b.underline(title.box[0] + u, title.box[2] - u, title.box[3] + u * 1.6, RED)
    page.beats.append(Beat(frame(start), [x for x in [*pics, title, under] if x]))
    y = title.box[3] + u * 9
    span = max(0.5, (end - start - 1.2))
    for i, line in enumerate(lines):
        size = _fit(b, line, u * (6.4 if not portrait else 6.6), W * 0.9, 1, 0.5)
        tx = b.text(line, cx, y, size, BLUE if i % 2 == 0 else INK, max_w=W * 0.9)
        page.beats.append(Beat(frame(start + 1.0 + span * i / max(1, len(lines))), [tx]))
        y = tx.box[3] + u * 4.2 + size * 0.75
    return {"fades": [], "flashes": [], "timers": [], "sounds": [], "pops": []}
