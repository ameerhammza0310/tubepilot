"""Build the whiteboard's doodle people and country maps (run once, offline; the results are in the repo).

People: Open Peeps by Pablo Stanley (CC0), path data from the react-peeps npm package (MIT). The package's
files are read as text, never run. Each character is rendered, its lines are thinned to centre-lines, and
those become the pen strokes that reveal the drawing.

    npm pack react-peeps@0.1.10 && tar xzf react-peeps-0.1.10.tgz
    pip install scikit-image scipy numpy pillow      # only for this tool; Node + Playwright render the art
    python3 tools/build_doodles.py people package/lib/peeps

Countries: Natural Earth 1:50m admin-0 countries (public domain).

    curl -LO https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson
    python3 tools/build_doodles.py countries ne_50m_admin_0_countries.geojson
"""
from __future__ import annotations

import gzip
import json
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tubepilot.animate import svgpath  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "tubepilot" / "assets" / "anim"
ROOT = Path(".")  # the react-peeps lib/peeps folder (set from the command line)
WORK = Path(tempfile.mkdtemp(prefix="doodles-"))
RASTER_JS = """
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const [svgf, png, w, h] = process.argv.slice(2);
  const b = await chromium.launch(); const pg = await b.newPage({ viewport: { width: +w, height: +h } });
  await pg.setContent(`<html><body style="margin:0;background:#fff">${fs.readFileSync(svgf, 'utf8')}</body></html>`);
  await pg.screenshot({ path: png, clip: { x: 0, y: 0, width: +w, height: +h } }); await b.close();
})();
"""


# ------------------------------------------------------------------ people: reading react-peeps
def parse_file(path):
    src = Path(path).read_text()
    out = []
    stack = []  # (close_depth, (tx, ty))
    depth = 0
    i = 0
    n = len(src)
    while i < n:
        c = src[i]
        if c in "'\"`":
            j = i + 1
            while j < n and src[j] != c:
                j += 2 if src[j] == "\\" else 1
            i = j + 1
            continue
        if src.startswith("createElement(", i):
            depth += 1
            m = re.match(r'createElement\("(\w+)",\s*', src[i:])
            tag = m.group(1)
            j = i + m.end()
            props = ""
            if src[j] == "{":
                k, b = j, 0
                while True:
                    ch = src[k]
                    if ch in "'\"":
                        q = ch; k += 1
                        while src[k] != q:
                            k += 1
                    elif ch == "{":
                        b += 1
                    elif ch == "}":
                        b -= 1
                        if b == 0:
                            break
                    k += 1
                props = src[j:k + 1]
            tm = re.search(r"transform: '([^']*)'", props)
            tx = ty = 0.0
            if tm:
                mm = re.fullmatch(r"translate\(\s*([-\d.e]+)[ ,]+([-\d.e]+)\s*\)", tm.group(1).strip())
                if not mm:
                    raise ValueError(tm.group(1))
                tx, ty = float(mm.group(1)), float(mm.group(2))
            px = sum(s[1][0] for s in stack) + tx
            py = sum(s[1][1] for s in stack) + ty
            if tag == "path":
                d = re.search(r"d: '([^']*)'", props).group(1)
                if not re.fullmatch(r"[MmLlHhVvCcSsQqTtAaZz0-9eE.,\s+-]*", d):
                    raise ValueError("odd path data")
                fm = re.search(r"fill: (\w+) \|\| '([^']*)'", props)
                fill = "ink" if fm and fm.group(1) == "strokeColor" else "paper" if fm else "ink"
                rule = "evenodd" if "fillRule: 'evenodd'" in props else "nonzero"
                out.append({"x": px, "y": py, "d": d, "fill": fill, "rule": rule})
            stack.append((depth, (tx, ty)))
            i = j
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            if stack and stack[-1][0] == depth:
                stack.pop()
            depth -= 1
        i += 1
    return out


def find(kind, name):
    for p in ([ROOT / "pose/standing", ROOT / "pose/sitting", ROOT / "pose/bust"] if kind == "pose" else [ROOT / kind]):
        f = p / f"{name}.js"
        if f.exists():
            return f
    raise FileNotFoundError(kind + "/" + name)

def peep(body, hair, face, facial=None, acc=None):
    parts = parse_file(find("pose", body))
    for kind, name, (ox, oy) in (("hair", hair, (0, 0)), ("face", face, (159, 186)),
                                 ("facialHair", facial, (123, 338)), ("accessories", acc, (47, 241))):
        if not name:
            continue
        for p in parse_file(find(kind, name)):
            p = dict(p, x=p["x"] + 225 + ox, y=p["y"] + oy)
            parts.append(p)
    return parts


# ------------------------------------------------------------------ people: tracing pen strokes
NUM = re.compile(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?|[A-Za-z]")
ARGS = {"M": 2, "L": 2, "C": 6, "Q": 4, "Z": 0}

def bake(d, tx, ty, nd=1):
    """Absolute M/L/C/Q/Z path moved by (tx, ty), numbers rounded."""
    toks = NUM.findall(d); out = []; i = 0; cmd = None
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t; out.append(t); i += 1
            if cmd == "Z": continue
            continue
        n = ARGS[cmd]
        vals = [float(v) for v in toks[i:i + n]]; i += n
        for k in range(0, n, 2):
            x, y = vals[k] + tx, vals[k + 1] + ty
            out.append(f"{round(x, nd):g} {round(y, nd):g}")
        if cmd == "M": cmd = "L"
    s = " ".join(out)
    s = re.sub(r" ?([A-Za-z]) ?", r"\1", s)
    return s.replace(" -", "-")

def compose(spec):
    parts = peep(*spec)
    return [(p["fill"], p["rule"], bake(p["d"], p["x"], p["y"])) for p in parts]

def bbox(art):
    xs, ys = [], []
    for fill, rule, d in art:
        for sub in svgpath.parse(d, 4):
            xs += [p[0] for p in sub]; ys += [p[1] for p in sub]
    return min(xs), min(ys), max(xs), max(ys)

def render(art, box, scale, path):
    x0, y0, x1, y1 = box
    w, h = math.ceil((x1 - x0) * scale), math.ceil((y1 - y0) * scale)
    body = "".join(f'<path d="{d}" fill="{"#000" if f == "ink" else "#fff"}" fill-rule="{r}"/>' for f, r, d in art)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="{x0} {y0} {x1 - x0} {y1 - y0}" style="display:block">{body}</svg>'
    f = path.with_suffix(".svg"); f.write_text(svg)
    js = WORK / "raster.js"
    js.write_text(RASTER_JS)
    subprocess.run(["node", str(js), str(f), str(path), str(w), str(h)], check=True)
    return np.asarray(Image.open(path).convert("L")) < 128

N8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]

def graph(sk):
    """Skeleton pixels -> edges (pixel paths) between nodes (end points and junction clusters)."""
    H, W = sk.shape
    pix = set(zip(*np.nonzero(sk)))
    deg = {p: sum((p[0] + dy, p[1] + dx) in pix for dy, dx in N8) for p in pix}
    junc = {p for p, d in deg.items() if d >= 3}
    # junction clusters
    lab = {}
    for p in junc:
        if p in lab: continue
        stack = [p]; lab[p] = p
        while stack:
            q = stack.pop()
            for dy, dx in N8:
                r = (q[0] + dy, q[1] + dx)
                if r in junc and r not in lab:
                    lab[r] = p; stack.append(r)
    nodes = {p: ("j", lab[p]) for p in junc}
    for p, d in deg.items():
        if d <= 1: nodes[p] = ("e", p)
    edges = []
    def walk(a, b):
        path = [a, b]; prev, cur = a, b
        while cur not in nodes:
            nxt = [(cur[0] + dy, cur[1] + dx) for dy, dx in N8 if (cur[0] + dy, cur[1] + dx) in pix and (cur[0] + dy, cur[1] + dx) != prev]
            nxt = [n for n in nxt if n not in path[-3:]]
            if not nxt: break
            # prefer 4-neighbours to avoid corner skipping duplicates
            nxt.sort(key=lambda n: abs(n[0] - cur[0]) + abs(n[1] - cur[1]))
            prev, cur = cur, nxt[0]; path.append(cur)
            if len(path) > 20000: break
        return path
    used = set()
    for p in nodes:
        for dy, dx in N8:
            q = (p[0] + dy, p[1] + dx)
            if q not in pix: continue
            if q in nodes and nodes[q][1] == nodes[p][1]: continue  # inside the same junction cluster
            key = (p, q)
            if key in used: continue
            path = walk(p, q)
            for i in range(len(path) - 1):
                used.add((path[i], path[i + 1])); used.add((path[i + 1], path[i]))
            edges.append(path)
    # loops with no nodes
    inedge = {q for e in edges for q in e}
    rest = pix - inedge - set(nodes)
    while rest:
        p = rest.pop(); path = [p]; cur = p
        while True:
            nxt = [(cur[0] + dy, cur[1] + dx) for dy, dx in N8 if (cur[0] + dy, cur[1] + dx) in rest]
            if not nxt: break
            nxt.sort(key=lambda n: abs(n[0] - cur[0]) + abs(n[1] - cur[1]))
            cur = nxt[0]; rest.discard(cur); path.append(cur)
        path.append(p)
        edges.append(path)
    return edges, nodes

def endkey(nodes, p):
    return nodes.get(p, ("x", p))[1]

def strokes_from(edges, nodes, dt):
    # prune spurs: short edges hanging off a junction
    def r_at(p): return dt[p]
    keep = []
    for e in edges:
        a, b = nodes.get(e[0], ("x",))[0], nodes.get(e[-1], ("x",))[0]
        L = len(e)
        if (a == "e") != (b == "e") and L < max(4, 1.6 * max(r_at(e[0]), r_at(e[-1]))):
            continue
        keep.append(e)
    edges = keep
    # join edges through junctions where the line carries on straight
    ends = {}
    for i, e in enumerate(edges):
        for side in (0, 1):
            ends.setdefault(endkey(nodes, e[0] if side == 0 else e[-1]), []).append((i, side))
    def direction(e, side, k=7):
        pts = e if side == 0 else e[::-1]
        a, b = pts[0], pts[min(len(pts) - 1, k)]
        return (b[0] - a[0], b[1] - a[1])
    link = {}
    for key, lst in ends.items():
        if len(lst) < 2: continue
        cands = []
        for x in range(len(lst)):
            for y in range(x + 1, len(lst)):
                (i, si), (j, sj) = lst[x], lst[y]
                if i == j: continue
                u, v = direction(edges[i], si), direction(edges[j], sj)
                nu, nv = math.hypot(*u) or 1, math.hypot(*v) or 1
                cos = (u[0] * v[0] + u[1] * v[1]) / (nu * nv)  # straight through = -1
                cands.append((cos, (i, si), (j, sj)))
        cands.sort()
        for cos, a, b in cands:
            if cos > -0.55: break
            if a in link or b in link: continue
            link[a] = b; link[b] = a
    done = set(); out = []
    for i in range(len(edges)):
        if i in done: continue
        # walk to one end of the chain
        cur, side = i, 0
        seen = {i}
        while (cur, side) in link:
            j, sj = link[(cur, side)]
            if j in seen: break
            seen.add(j); cur, side = j, 1 - sj
        # now walk forward from (cur, side) as the start
        chain = []; c, s = cur, side; seen = set()
        while c not in seen:
            seen.add(c); done.add(c)
            e = edges[c] if s == 0 else edges[c][::-1]
            chain += e if not chain else e[1:]
            nxt = link.get((c, 1 - s))
            if not nxt: break
            c, s = nxt[0], nxt[1]
        out.append(chain)
    return out

def rdp(pts, tol):
    return svgpath.simplify(pts, tol)

def split_by_width(chain, dt):
    """Pieces of a chain whose thickness stays about the same: (radius, points)."""
    rs = [dt[p] for p in chain]
    pieces, cur, lo, hi = [], [chain[0]], rs[0], rs[0]
    for p, r in zip(chain[1:], rs[1:]):
        nlo, nhi = min(lo, r), max(hi, r)
        if nhi > max(4.5, nlo * 1.8) and len(cur) > 12:
            pieces.append((hi, cur)); cur = [cur[-1], p]; lo = hi = r
        else:
            cur.append(p); lo, hi = nlo, nhi
    pieces.append((hi, cur))
    return pieces

def build(name, spec, scale=0.6, head_first=True):
    art = compose(spec)
    box = bbox(art)
    pad = 6
    box = (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad)
    ink = render(art, box, scale, WORK / f"{name}.png")
    from scipy import ndimage
    from skimage.morphology import skeletonize
    dt = ndimage.distance_transform_edt(ink)
    sk = skeletonize(ink)
    edges, nodes = graph(sk)
    chains = strokes_from(edges, nodes, dt)
    strokes = []
    for ch in chains:
        if len(ch) < 3 and dt[ch[0]] < 2.5:
            continue
        for r, piece in split_by_width(ch, dt):
            pts = [(p[1] + 0.5, p[0] + 0.5) for p in piece]
            if len(pts) > 2:
                pts = rdp(pts, 0.6)
            strokes.append((r, pts))
    def coverage(strokes):
        H, W = ink.shape
        cov = Image.new("L", (W, H), 0); dr = ImageDraw.Draw(cov)
        for r, pts in strokes:
            w = max(2, int(math.ceil(2 * r + 2.5)))
            if len(pts) > 1:
                dr.line([tuple(p) for p in pts], fill=255, width=w, joint="curve")
            for p in (pts[0], pts[-1]):
                dr.ellipse([p[0] - w / 2, p[1] - w / 2, p[0] + w / 2, p[1] + w / 2], fill=255)
        return ink & ~(np.asarray(cov) > 0)
    for _ in range(3):  # bits no stroke passes over (dots, corners of filled shapes) get a short stroke of their own
        miss = coverage(strokes)
        lab, n = ndimage.label(miss, structure=np.ones((3, 3)))
        if not n:
            break
        for k, sl in enumerate(ndimage.find_objects(lab), 1):
            ys, xs = np.nonzero(lab[sl] == k)
            if len(xs) < 2:
                continue
            ys = ys + sl[0].start; xs = xs + sl[1].start
            pts = np.stack([xs + 0.5, ys + 0.5], 1)
            c = pts.mean(0)
            if len(pts) > 2:
                u, s, vt = np.linalg.svd(pts - c, full_matrices=False)
                ax = vt[0]
            else:
                ax = np.array([1.0, 0.0])
            proj = (pts - c) @ ax
            perp = np.abs((pts - c) @ np.array([-ax[1], ax[0]]))
            r = max(1.5, float(perp.max()) + 0.8)
            a, b = c + ax * (proj.min() + r * 0.6), c + ax * (proj.max() - r * 0.6)
            if proj.max() - proj.min() < 2 * r * 0.6:
                a = b = c
            strokes.append((r - 1.0, [tuple(a), tuple(b)] if tuple(a) != tuple(b) else [tuple(c), (c[0] + 0.5, c[1])]))
    miss = coverage(strokes)
    return art, box, strokes, ink, miss, scale


def order(strokes, head_box):
    """Drawing order: the head first, long lines before details, each next line near where the pen is."""
    def mid(s):
        p = s[1][len(s[1]) // 2]
        return p
    def L(s):
        return svgpath.length(s[1]) if len(s[1]) > 1 else 0.0
    hx0, hy0, hx1, hy1 = head_box
    head = [s for s in strokes if hx0 <= mid(s)[0] <= hx1 and hy0 <= mid(s)[1] <= hy1]
    body = [s for s in strokes if s not in head]
    out, pen = [], None
    for group in (head, body):
        longest = max((L(s) for s in group), default=0)
        major = [s for s in group if L(s) >= max(18, longest * 0.18)]
        minor = [s for s in group if s not in major]
        for tier in (major, minor):
            left = list(tier)
            if pen is None and left:
                first = min(left, key=lambda s: min(p[1] for p in s[1]))  # start at the top
                left.remove(first)
                pts = first[1] if first[1][0][1] <= first[1][-1][1] else first[1][::-1]
                out.append((first[0], pts)); pen = pts[-1]
            while left:
                best, rev, dist = None, False, 1e18
                for s in left:
                    for rv, p in ((False, s[1][0]), (True, s[1][-1])):
                        dd = math.dist(pen, p)
                        if dd < dist:
                            best, rev, dist = s, rv, dd
                left.remove(best)
                pts = best[1][::-1] if rev else best[1]
                out.append((best[0], pts)); pen = pts[-1]
    return out


CAST = [  # id, moods, (body, hair, face, facial hair, accessory)
    ("explain", ["explain", "neutral", "talk"], ["Explaining", "Short", "Explaining"]),
    ("idea", ["idea", "realise"], ["PointingUp", "Bun", "Awe"]),
    ("doubt", ["doubt", "suspicious"], ["ArmsCrossed", "Medium", "Suspicious"]),
    ("calm", ["calm", "relaxed", "neutral"], ["Coffee", "Afro", "Calm"]),
    ("worried", ["worried", "phone"], ["Device", "LongCurly", "Concerned"]),
    ("shocked", ["shocked", "bill"], ["Paper", "ShortWavy", "ConcernedFear"]),
    ("happy", ["happy", "rich"], ["Sweater", "MediumStraight", "SmileBig"]),
    ("happy2", ["happy", "excited"], ["Dress", "Hijab", "SmileTeeth"]),
    ("tired", ["tired", "broke"], ["Hoodie", "ShortMessy", "Tired"]),
    ("angry", ["angry"], ["ButtonShirt", "GrayShort", "Angry", "Full"]),
    ("confused", ["confused"], ["Whatever", "BunCurly", "Concerned"]),
    ("proud", ["proud", "confident"], ["PocketShirt", "Turban", "Smile", "Full"]),
    ("scared", ["scared", "shocked"], ["StripedShirt", "MediumShort", "Hectic"]),
    ("excited", ["excited", "love", "greedy"], ["BlazerBlackTee", "ShortCurly", "LoveGrin"]),
    ("determined", ["determined", "serious"], ["Shirt", "Pomp", "Driven"]),
    ("sad", ["sad", "old"], ["Turtleneck", "GrayBun", "Solemn"]),
]


def r1(v):
    return round(v, 1)


def build_people():
    out = []
    for cid, moods, spec in CAST:
        art, box, strokes, ink, miss, scale = build(cid, spec)
        nb = len(parse_file(find("pose", spec[0])))
        hb = bbox(art[nb:])
        hb_px = ((hb[0] - box[0]) * scale, (hb[1] - box[1]) * scale, (hb[2] - box[0]) * scale, (hb[3] - box[1]) * scale)
        strokes = order(strokes, hb_px)
        ox, oy = box[0], box[1]
        def back(p):
            return (r1(p[0] / scale), r1(p[1] / scale))
        st = []
        for r, pts in strokes:
            w = r1((2 * r + 2.5) / scale)
            flat = []
            for p in pts:
                flat += list(back(p))
            st.append([w, flat])
        # art moved so the box starts at 0,0
        art2 = [[("i" if f == "ink" else "p") + ("e" if rule == "evenodd" else "n"), bake(d, -ox, -oy)] for f, rule, d in art]
        item = {"id": cid, "moods": moods, "w": r1(box[2] - box[0]), "h": r1(box[3] - box[1]),
                "head": [r1(hb[0] - ox), r1(hb[1] - oy), r1(hb[2] - ox), r1(hb[3] - oy)], "art": art2, "strokes": st}
        out.append(item)
        print(cid, len(st), "missed", int(miss.sum()), "art", sum(len(a[1]) for a in art2), "strokes chars", len(json.dumps(st)))
    blob = json.dumps({"source": "Open Peeps by Pablo Stanley (CC0), path data from react-peeps (MIT)", "people": out}, separators=(",", ":"))
    dest = OUT / "people.json.gz"; dest.write_bytes(gzip.compress(blob.encode(), 9))
    print("total", len(blob), "gz", dest.stat().st_size)


# ------------------------------------------------------------------ countries
EXTRA = {  # everyday names people say
    "USA": ["america", "usa", "us", "u.s.", "u.s.a.", "the us", "the united states", "united states", "the states"],
    "GBR": ["uk", "u.k.", "britain", "great britain", "england", "the uk", "united kingdom", "scotland", "wales"],
    "ARE": ["uae", "the uae", "emirates", "dubai"], "RUS": ["russia", "russian federation"], "KOR": ["korea", "south korea"],
    "PRK": ["north korea"], "CZE": ["czech republic", "czechia"], "NLD": ["holland", "the netherlands", "netherlands"],
    "CIV": ["ivory coast"], "MMR": ["burma", "myanmar"], "COD": ["drc", "dr congo", "congo-kinshasa"], "COG": ["congo-brazzaville"],
    "CHN": ["china", "mainland china"], "TWN": ["taiwan"], "IRN": ["iran", "persia"], "SYR": ["syria"], "VNM": ["vietnam", "viet nam"],
    "LAO": ["laos"], "TUR": ["turkey", "turkiye", "türkiye"], "SWZ": ["swaziland", "eswatini"], "MKD": ["macedonia", "north macedonia"],
    "BOL": ["bolivia"], "VEN": ["venezuela"], "TZA": ["tanzania"], "PSX": ["palestine"], "VAT": ["vatican"], "CPV": ["cape verde"],
    "TLS": ["east timor", "timor-leste"], "BHS": ["bahamas", "the bahamas"], "GMB": ["gambia", "the gambia"], "PHL": ["philippines", "the philippines"],
    "SAU": ["saudi", "saudi arabia", "ksa"], "DEU": ["germany"], "JPN": ["japan"], "IND": ["india"], "PAK": ["pakistan"],
}
DROP_FAR = {"USA": lambda lon, lat: lon < -127 or lat < 23}  # the lower 48 states, the way people draw the US
KEEP_ALL = {"MYS"}  # both halves, though the sea between them is wide

def ring_area(r):
    a = 0.0
    for i in range(len(r)):
        x0, y0 = r[i - 1]; x1, y1 = r[i]
        a += x0 * y1 - x1 * y0
    return abs(a) / 2

def ring_box(rs):
    xs = [p[0] for r in rs for p in r]; ys = [p[1] for r in rs for p in r]
    return min(xs), min(ys), max(xs), max(ys)

def gap(a, b):
    dx = max(0, max(a[0], b[0]) - min(a[2], b[2])); dy = max(0, max(a[1], b[1]) - min(a[3], b[3]))
    return math.hypot(dx, dy)


def build_countries(src):
    out = []
    for f in src["features"]:
        p = f["properties"]; g = f["geometry"]
        if not g:
            continue
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        a3 = p["ADM0_A3"]
        if a3 in DROP_FAR:
            polys = [poly for poly in polys if not DROP_FAR[a3](sum(pt[0] for pt in poly[0]) / len(poly[0]), sum(pt[1] for pt in poly[0]) / len(poly[0]))]
        lons = [pt[0] for poly in polys for ring in poly for pt in ring]
        wrap = max(lons) - min(lons) > 180
        def fix(pt):
            lon, lat = pt[0], pt[1]
            if wrap and lon < 0:
                lon += 360
            return (lon, lat)
        polys = [[[fix(pt) for pt in ring] for ring in poly] for poly in polys]
        if a3 == "ATA" or not polys:
            continue
        # rough projection for choosing parts: degrees with longitude shrunk at this latitude
        lat0 = sum(pt[1] for poly in polys for pt in poly[0]) / sum(len(poly[0]) for poly in polys)
        k = math.cos(math.radians(lat0))
        proj = [[[(pt[0] * k, -pt[1]) for pt in ring] for ring in poly] for poly in polys]
        areas = [ring_area(poly[0]) for poly in proj]
        main = max(range(len(proj)), key=lambda i: areas[i])
        D = 0.6 * math.sqrt(areas[main]) * (4 if a3 in KEEP_ALL else 1)
        group = {main}
        boxes = [ring_box([poly[0]]) for poly in proj]
        changed = True
        while changed:  # islands join when they are near the main land or near an island that joined
            changed = False
            for i in range(len(proj)):
                if i not in group and any(gap(boxes[i], boxes[j]) <= D for j in group):
                    group.add(i); changed = True
        total = sum(areas[i] for i in group)
        keep = sorted((i for i in group if areas[i] >= total * 0.0025 or i == main), key=lambda i: -areas[i])[:24]
        lat0 = sum(-y for i in keep for (x, y) in proj[i][0]) / sum(len(proj[i][0]) for i in keep)
        k = math.cos(math.radians(lat0))
        rings = []
        for i in keep:
            poly = polys[i]
            outer = [(pt[0] * k, -pt[1]) for pt in poly[0]]
            rings.append(outer)
            for hole in poly[1:]:
                h = [(pt[0] * k, -pt[1]) for pt in hole]
                if ring_area(h) >= total * 0.004:
                    rings.append(h)
        x0, y0, x1, y1 = ring_box(rings)
        s = 1000 / max(x1 - x0, y1 - y0)
        flat = []
        for r in rings:
            pts = [((x - x0) * s, (y - y0) * s) for x, y in r]
            pts = svgpath.simplify(pts + [pts[0]], 1.1)
            if len(pts) < 4:
                continue
            flat.append([v for pt in pts for v in (round(pt[0]), round(pt[1]))])
        if not flat:
            continue
        name = p["NAME"] if "." not in p["NAME"] else p["NAME_EN"] or p["ADMIN"]
        keys = {p[x].lower() for x in ("NAME", "NAME_LONG", "ADMIN", "NAME_EN", "FORMAL_EN", "BRK_NAME", "GEOUNIT", "SUBUNIT") if p.get(x)}
        keys |= {x.lower() for x in (p["ISO_A3"], a3) if x and x != "-99"}
        keys |= set(EXTRA.get(a3, []))
        out.append({"name": name, "a3": a3, "keys": sorted(keys), "w": round((x1 - x0) * s), "h": round((y1 - y0) * s),
                    "pop": p.get("POP_EST") or 0, "rings": flat})
    out.sort(key=lambda c: -c["pop"])
    blob = json.dumps({"source": "Natural Earth 1:50m admin-0 countries (public domain), naturalearthdata.com", "countries": out}, separators=(",", ":"))
    (OUT / "countries.json.gz").write_bytes(gzip.compress(blob.encode(), 9))
    print(len(out), len(blob), (OUT / "countries.json.gz").stat().st_size)
    for c in out[:12]:
        print(c["name"], c["w"], c["h"], len(c["rings"]), sum(len(r) // 2 for r in c["rings"]))


# ------------------------------------------------------------------ quiz facts (geo.json.gz)
# Common English names where Natural Earth's are long or formal
GEO_NAMES = {"USA": "United States", "GBR": "United Kingdom", "COD": "DR Congo", "COG": "Republic of the Congo",
             "CAF": "Central African Republic", "BIH": "Bosnia and Herzegovina", "DOM": "Dominican Republic",
             "PRK": "North Korea", "KOR": "South Korea", "LAO": "Laos", "SWZ": "Eswatini", "CZE": "Czechia",
             "MKD": "North Macedonia", "TLS": "East Timor", "CIV": "Ivory Coast", "CPV": "Cape Verde", "RUS": "Russia",
             "VNM": "Vietnam", "SYR": "Syria", "IRN": "Iran", "BOL": "Bolivia", "VEN": "Venezuela", "TZA": "Tanzania",
             "MDA": "Moldova", "BRN": "Brunei", "GMB": "Gambia", "BHS": "Bahamas", "FSM": "Micronesia",
             "GNQ": "Equatorial Guinea", "SLB": "Solomon Islands", "MHL": "Marshall Islands", "STP": "Sao Tome and Principe",
             "VCT": "Saint Vincent and the Grenadines", "KNA": "Saint Kitts and Nevis", "ATG": "Antigua and Barbuda",
             "TTO": "Trinidad and Tobago", "PNG": "Papua New Guinea", "ARE": "United Arab Emirates", "SSD": "South Sudan",
             "SDS": "South Sudan", "CHN": "China"}
# Capitals Natural Earth leaves out or spells the local way (all undisputed)
GEO_CAPITALS = {"NGA": "Abuja", "JPN": "Tokyo", "PHL": "Manila", "CZE": "Prague", "MNE": "Podgorica",
                "DNK": "Copenhagen", "KAZ": "Astana", "MMR": "Naypyidaw", "MAR": "Rabat"}
GEO_CITY_NAMES = {"Bur Said": "Port Said", "Banghazi": "Benghazi", "Ōsaka": "Osaka", "Mt. Hagen": "Mount Hagen",
                  "København": "Copenhagen"}
# Territories, not countries
GEO_SKIP = {"ATA", "KOS", "SOL", "CYN", "HKG", "MAC", "CUW", "JEY", "ABW", "IMN", "GGY", "GRL", "SXM", "ALD"}
# Shapes or capitals people argue about: never asked about (the map would upset viewers, or the answer is disputed)
GEO_NO_SHAPE = {"IND", "PAK", "CHN", "NPL", "BTN", "ISR", "PSE", "MAR", "ESH", "RUS", "UKR", "GEO", "AZE", "ARM", "CYP",
                "SRB", "SOM", "SDN", "SSD", "SDS", "TWN", "GUY", "VEN", "ARG"}
GEO_NO_CAPITAL = {"ISR", "PSE", "BOL", "ZAF", "NLD", "MYS", "CIV", "TZA", "LKA", "BEN", "CHL", "SWZ", "TWN", "ESH",
                  "BDI", "PLW", "GNQ"}


def _geo_area(rings_lonlat):
    """Area in km2 of a polygon given as [outer, hole...] rings of (lon, lat) (spherical approximation)."""
    R = 6371.0088

    def ring(r):
        total = 0.0
        for (x1, y1), (x2, y2) in zip(r, r[1:] + r[:1]):
            total += math.radians(x2 - x1) * (2 + math.sin(math.radians(y1)) + math.sin(math.radians(y2)))
        return abs(total * R * R / 2)

    return ring(rings_lonlat[0]) - sum(ring(h) for h in rings_lonlat[1:])


def build_geo(admin, places):
    caps, alts, cities = {}, {}, {}
    for f in places["features"]:
        p = f["properties"]
        a3, cla = p.get("adm0_a3"), p.get("featurecla", "")
        if cla == "Admin-0 capital":
            caps.setdefault(a3, []).append(p["name"])
        elif cla == "Admin-0 capital alt":
            alts.setdefault(a3, []).append(p["name"])
        if cla in ("Admin-0 capital", "Admin-0 capital alt", "Admin-1 capital", "Populated place", "Admin-1 region capital"):
            cities.setdefault(a3, []).append((p.get("pop_max") or 0, p["name"], cla))
    out = []
    for f in admin["features"]:
        p, g = f["properties"], f["geometry"]
        if not g or p["TYPE"] not in ("Sovereign country", "Country") or p["ADM0_A3"] in GEO_SKIP:
            continue
        a3 = p["ADM0_A3"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        area = sum(_geo_area([[tuple(pt[:2]) for pt in ring] for ring in poly]) for poly in polys)
        cap = caps.get(a3, [])
        capital = cap[0] if len(cap) == 1 and not alts.get(a3) and a3 not in GEO_NO_CAPITAL else ""
        capital = {"København": "Copenhagen"}.get(capital, capital)
        capital = GEO_CAPITALS.get(a3, capital)
        # a former capital (Lagos) is a good wrong answer; a second capital (La Paz) never is
        skip = {capital} | (set() if a3 in GEO_CAPITALS else set(alts.get(a3, [])))
        big = [GEO_CITY_NAMES.get(n, n) for _pop, n, cla in sorted(cities.get(a3, []), reverse=True)
               if n not in skip and GEO_CITY_NAMES.get(n, n) not in skip][:4]
        out.append({"a3": a3, "name": GEO_NAMES.get(a3, p["NAME_EN"] or p["NAME"]), "continent": p["CONTINENT"],
                    "region": p["SUBREGION"], "pop": int(p["POP_EST"] or 0), "area": round(area),
                    "rank": int(p["LABELRANK"] or 9), "capital": capital, "cities": big,
                    "shape": a3 not in GEO_NO_SHAPE and area > 15000})
    out.sort(key=lambda c: -c["pop"])
    blob = json.dumps({"source": "Natural Earth 1:50m admin-0 countries and populated places (public domain), "
                                 "naturalearthdata.com; areas computed by TubePilot", "countries": out},
                      separators=(",", ":"), ensure_ascii=False)
    (OUT / "geo.json.gz").write_bytes(gzip.compress(blob.encode(), 9))
    print(len(out), (OUT / "geo.json.gz").stat().st_size)
    for c in out:
        print(c["a3"], c["name"], "|", c["continent"], "|", c["capital"], "|", ", ".join(c["cities"][:3]), "|", c["area"], c["rank"], c["shape"])


if __name__ == "__main__":
    what, where = sys.argv[1], Path(sys.argv[2])
    if what == "people":
        ROOT = where
        build_people()
    elif what == "geo":  # geo <ne_50m_admin_0_countries.geojson> <ne_50m_populated_places_simple.geojson>
        build_geo(json.loads(where.read_text()), json.loads(Path(sys.argv[3]).read_text()))
    else:
        build_countries(json.loads(where.read_text()))
