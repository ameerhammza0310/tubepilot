"""Read SVG path data into points, so TubePilot knows every stroke's length and shape.

Knowing the exact length of each stroke lets the editor plan when the pen draws it, and place its
sound on the very same frames.
"""
from __future__ import annotations

import math
import re

_TOKEN = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
_ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}

Point = tuple[float, float]


def _cubic(p0, p1, p2, p3, n):
    out = []
    for i in range(1, n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
        out.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return out


def _quad(p0, p1, p2, n):
    out = []
    for i in range(1, n + 1):
        t = i / n
        a, b, c = (1 - t) ** 2, 2 * (1 - t) * t, t * t
        out.append((a * p0[0] + b * p1[0] + c * p2[0], a * p0[1] + b * p1[1] + c * p2[1]))
    return out


def _arc(p0, rx, ry, phi, large, sweep, p1, step):
    """SVG elliptical arc (endpoint form) as points."""
    if rx == 0 or ry == 0 or p0 == p1:
        return [p1]
    rx, ry = abs(rx), abs(ry)
    cp, sp = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x1, y1 = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = (x1 * x1) / (rx * rx) + (y1 * y1) / (ry * ry)
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    co = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        co = -co
    cx1, cy1 = co * rx * y1 / ry, -co * ry * x1 / rx
    cx = cp * cx1 - sp * cy1 + (p0[0] + p1[0]) / 2
    cy = sp * cx1 + cp * cy1 + (p0[1] + p1[1]) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    t1 = ang(1, 0, (x1 - cx1) / rx, (y1 - cy1) / ry)
    dt = ang((x1 - cx1) / rx, (y1 - cy1) / ry, (-x1 - cx1) / rx, (-y1 - cy1) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    n = max(4, int(abs(dt) * max(rx, ry) / step))
    out = []
    for i in range(1, n + 1):
        a = t1 + dt * i / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append((cp * x - sp * y + cx, sp * x + cp * y + cy))
    return out


def parse(d: str, step: float = 1.0) -> list[list[Point]]:
    """Path data -> sub-paths as lists of points (curves flattened about every `step` units)."""
    toks = _TOKEN.findall(d or "")
    subs: list[list[Point]] = []
    cur: list[Point] = []
    x = y = sx = sy = 0.0
    last_ctrl = None
    last_cmd = ""
    i = 0
    cmd = ""

    def seg_n(*pts):
        L = sum(math.dist(pts[k], pts[k + 1]) for k in range(len(pts) - 1))
        return max(2, int(L / step))

    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                if cur:
                    cur.append((sx, sy))
                    subs.append(cur)
                    cur = []
                x, y = sx, sy
                last_cmd, last_ctrl = "Z", None
                continue
        if not cmd:
            break
        up, rel = cmd.upper(), cmd.islower()
        n = _ARGS[up]
        if i + n > len(toks):
            break
        a = [float(t) for t in toks[i : i + n]]
        i += n
        ox, oy = (x, y) if rel else (0.0, 0.0)
        if up == "M":
            if cur:
                subs.append(cur)
            x, y = a[0] + ox, a[1] + oy
            sx, sy = x, y
            cur = [(x, y)]
            cmd = "l" if rel else "L"  # extra pairs after M are line-tos
            last_ctrl = None
        elif up == "L":
            x, y = a[0] + ox, a[1] + oy
            cur.append((x, y))
            last_ctrl = None
        elif up == "H":
            x = a[0] + ox
            cur.append((x, y))
            last_ctrl = None
        elif up == "V":
            y = a[0] + oy
            cur.append((x, y))
            last_ctrl = None
        elif up in "CS":
            if up == "C":
                c1 = (a[0] + ox, a[1] + oy)
                c2, e = (a[2] + ox, a[3] + oy), (a[4] + ox, a[5] + oy)
            else:
                c1 = (2 * x - last_ctrl[0], 2 * y - last_ctrl[1]) if last_ctrl and last_cmd in "CS" else (x, y)
                c2, e = (a[0] + ox, a[1] + oy), (a[2] + ox, a[3] + oy)
            if not cur:
                cur = [(x, y)]
            cur += _cubic((x, y), c1, c2, e, seg_n((x, y), c1, c2, e))
            last_ctrl = c2
            x, y = e
        elif up in "QT":
            if up == "Q":
                c1, e = (a[0] + ox, a[1] + oy), (a[2] + ox, a[3] + oy)
            else:
                c1 = (2 * x - last_ctrl[0], 2 * y - last_ctrl[1]) if last_ctrl and last_cmd in "QT" else (x, y)
                e = (a[0] + ox, a[1] + oy)
            if not cur:
                cur = [(x, y)]
            cur += _quad((x, y), c1, e, seg_n((x, y), c1, e))
            last_ctrl = c1
            x, y = e
        elif up == "A":
            e = (a[5] + ox, a[6] + oy)
            if not cur:
                cur = [(x, y)]
            cur += _arc((x, y), a[0], a[1], a[2], int(a[3]), int(a[4]), e, step)
            x, y = e
            last_ctrl = None
        last_cmd = up
    if cur:
        subs.append(cur)
    return [s for s in subs if len(s) > 1]


def length(points: list[Point]) -> float:
    return sum(math.dist(points[k], points[k + 1]) for k in range(len(points) - 1))


def bbox(subs: list[list[Point]]):
    xs = [p[0] for s in subs for p in s]
    ys = [p[1] for s in subs for p in s]
    return (min(xs), min(ys), max(xs), max(ys)) if xs else (0, 0, 0, 0)


def to_d(points: list[Point], prec: int = 1) -> str:
    f = f"{{:.{prec}f}}"
    if not points:
        return ""
    out = [f"M{f.format(points[0][0])} {f.format(points[0][1])}"]
    out += [f"L{f.format(x)} {f.format(y)}" for x, y in points[1:]]
    return "".join(out)


def simplify(points: list[Point], tol: float = 0.6) -> list[Point]:
    """The fewest points that draw the same line (no point of the original is more than `tol` pixels off),
    to keep the page light: a long whiteboard film holds hundreds of thousands of pen points otherwise."""
    n = len(points)
    if n < 3:
        return list(points)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:  # Ramer-Douglas-Peucker, without recursion
        a, b = stack.pop()
        (ax, ay), (bx, by) = points[a], points[b]
        dx, dy = bx - ax, by - ay
        L = math.hypot(dx, dy)
        far, worst = -1, tol
        for k in range(a + 1, b):
            px, py = points[k]
            dist = abs((px - ax) * dy - (py - ay) * dx) / L if L > 1e-9 else math.hypot(px - ax, py - ay)
            if dist > worst:
                far, worst = k, dist
        if far >= 0:
            keep[far] = True
            stack += [(a, far), (far, b)]
    return [p for p, k in zip(points, keep) if k]
