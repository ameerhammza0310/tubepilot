"""Quiz videos: questions with answers that are always right, and the script that asks them.

Answers are never left to the AI to remember:
  - maths questions are generated and calculated here (every option is checked to be a different number)
  - geography questions come from Natural Earth's public-domain data (geo.json.gz): country shapes, capitals,
    continents, sizes and populations (only comparisons with a clear margin, so the data's age never matters)
  - with an AI key, a few extra geography questions (rivers, mountains, oceans) are written by the AI and kept
    only when the AI answers them again, without seeing the answer, the same way
A long quiz has three rounds (easy, medium, hard), a countdown after each question, then the answer turns green
with one line of explanation, and the viewer scores themselves. A quiz Short is a quick-fire round.
"""
from __future__ import annotations

import gzip
import json
import logging
import math
import random
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)

ASSETS = Path(__file__).resolve().parent / "assets" / "anim"
LETTERS = "ABCD"
LEVELS = {1: "Easy", 2: "Medium", 3: "Hard"}
COUNT_LONG, COUNT_SHORT = 5, 3  # seconds to think
# The countdown never starts while the options are still coming: every option is on the board (and, in long
# videos, read out), then a breath, then the clock.
BREATH_LONG, BREATH_SHORT = 0.8, 0.6
SECONDS_PER_QUESTION = 17.5  # a long-video question with its countdown and answer, roughly


@dataclass
class Question:
    topic: str  # math | geography
    kind: str
    level: int  # 1 easy, 2 medium, 3 hard
    text: str  # written on the board
    say: str  # what the voice asks
    options: list[str]
    answer: int  # index into options
    explain: str  # one line after the answer
    picture: dict = field(default_factory=dict)  # {"map": "CHL"} draws the country's outline
    say_options: list[str] = field(default_factory=list)  # how the voice reads each option (default: as written)

    def to_dict(self):
        return asdict(self)


def ascii_name(s: str) -> str:
    """Plain letters (the pen writes Latin letters without accents)."""
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).replace("ı", "i")


# ------------------------------------------------------------------ maths
def _num(n) -> str:
    if isinstance(n, float) and n.is_integer():
        n = int(n)
    return f"{n:,}" if isinstance(n, int) and abs(n) >= 10000 else str(n)


def _options(correct, wrong: list, rng: random.Random, near: int = 0) -> tuple[list[str], int]:
    """The right answer and 3 different wrong ones (believable mistakes first, then near misses), shuffled."""
    pool = []
    for w in wrong:
        if w != correct and w not in pool and (not isinstance(w, (int, float)) or w > 0):
            pool.append(w)
    step = near or max(1, round(abs(correct) * 0.1)) if isinstance(correct, (int, float)) else 1
    k = 1
    while isinstance(correct, (int, float)) and len(pool) < 3:
        for cand in (correct + step * k, correct - step * k):
            if cand > 0 and cand != correct and cand not in pool and len(pool) < 3:
                pool.append(cand)
        k += 1
    picks = pool[:3]
    opts = picks + [correct]
    rng.shuffle(opts)
    return [_num(o) if not isinstance(o, str) else o for o in opts], opts.index(correct)


MATH_KINDS = {1: ["add", "sub", "times", "half"], 2: ["order", "percent", "divide", "square", "solve", "sequence"],
              3: ["solve2", "discount", "mixed", "root", "sequence2", "speed", "fraction"]}


def _math(level: int, rng: random.Random, kind: str | None = None) -> Question:
    kind = kind or rng.choice(MATH_KINDS[level])
    if kind == "add":
        a, b = rng.randint(14, 89), rng.randint(13, 79)
        c = a + b
        opts, ans = _options(c, [c + 10, c - 10, c + 1], rng)
        return Question("math", kind, level, f"{a} + {b} = ?", f"What is {a} plus {b}?", opts, ans, f"{a} + {b} = {c}.")
    if kind == "sub":
        a = rng.randint(52, 99)
        b = rng.randint(17, a - 12)
        c = a - b
        opts, ans = _options(c, [c + 10, c - 10, c + 2], rng)
        return Question("math", kind, level, f"{a} - {b} = ?", f"What is {a} minus {b}?", opts, ans, f"{a} - {b} = {c}.")
    if kind == "times":
        a, b = rng.randint(6, 9), rng.randint(6, 12)
        c = a * b
        opts, ans = _options(c, [a * (b + 1), a * (b - 1), c + 2], rng)
        return Question("math", kind, level, f"{a} \u00d7 {b} = ?", f"What is {a} times {b}?", opts, ans, f"{a} \u00d7 {b} = {c}.")
    if kind == "half":
        a = rng.randrange(52, 198, 2)
        c = a // 2
        opts, ans = _options(c, [c + 5, c - 5, c + 10], rng)
        return Question("math", kind, level, f"Half of {a} = ?", f"What is half of {a}?", opts, ans, f"Half of {a} is {c}.")
    if kind == "order":
        a, b, c = rng.randint(3, 12), rng.randint(3, 9), rng.randint(3, 9)
        right, wrong = a + b * c, (a + b) * c
        opts, ans = _options(right, [wrong, right + b, a * b + c], rng)
        return Question("math", kind, level, f"{a} + {b} \u00d7 {c} = ?", f"What is {a} plus {b} times {c}?", opts, ans,
                        f"Multiply first: {b} \u00d7 {c} = {b * c}, then add {a}: {right}.")
    if kind == "percent":
        p = rng.choice([10, 20, 25, 30, 40, 50, 75])
        base = rng.choice([40, 60, 80, 120, 140, 160, 200, 240, 300, 360])
        c = base * p // 100
        opts, ans = _options(c, [c * 2, c + 10, base - c], rng)
        return Question("math", kind, level, f"{p}% of {base} = ?", f"What is {p} percent of {base}?", opts, ans,
                        f"{p}% of {base} is {base} \u00d7 {p} \u00f7 100 = {c}.")
    if kind == "divide":
        b = rng.randint(6, 14)
        c = rng.randint(7, 16)
        a = b * c
        opts, ans = _options(c, [c + 1, c - 1, c + 2], rng)
        return Question("math", kind, level, f"{a} \u00f7 {b} = ?", f"What is {a} divided by {b}?", opts, ans, f"{b} \u00d7 {c} = {a}, so the answer is {c}.")
    if kind == "square":
        a = rng.randint(11, 19)
        c = a * a
        opts, ans = _options(c, [a * 2, c + a, c - 10], rng)
        return Question("math", kind, level, f"{a}\u00b2 = ?", f"What is {a} squared?", opts, ans, f"{a} \u00d7 {a} = {c}.")
    if kind == "solve":
        x, b = rng.randint(6, 30), rng.randint(7, 40)
        c = x + b
        opts, ans = _options(x, [c + b, x + 10, x - 2], rng)
        return Question("math", kind, level, f"x + {b} = {c}.  x = ?", f"If x plus {b} equals {c}, what is x?", opts, ans,
                        f"x = {c} - {b} = {x}.")
    if kind == "sequence":
        start, r = rng.randint(2, 5), rng.choice([2, 3])
        seq = [start * r ** i for i in range(5)]
        nxt = seq[-1] * r
        opts, ans = _options(nxt, [seq[-1] + (seq[-1] - seq[-2]), nxt + r, nxt - seq[0]], rng)
        shown = ", ".join(map(str, seq))
        return Question("math", kind, level, f"{shown}, ?", f"What comes next? {shown}.", opts, ans,
                        f"Each number is {r} times the one before: {seq[-1]} \u00d7 {r} = {nxt}.")
    if kind == "solve2":
        x, a, b = rng.randint(3, 15), rng.randint(2, 7), rng.randint(2, 25)
        c = a * x - b
        if c <= 0:
            c, b = a * x + b, -b
        sign, sb = ("-", abs(b)) if b > 0 else ("+", abs(b))
        opts, ans = _options(x, [x + 1, (c + (b if sign == "+" else -b)) // a if a else x + 2, x + 3], rng)
        return Question("math", kind, level, f"{a}x {sign} {sb} = {c}.  x = ?",
                        f"If {a} x {'minus' if sign == '-' else 'plus'} {sb} equals {c}, what is x?", opts, ans,
                        f"{a}x = {c} {'+' if sign == '-' else '-'} {sb} = {a * x}, so x = {x}.")
    if kind == "discount":
        price = rng.choice([40, 60, 80, 120, 150, 200, 240])
        p = rng.choice([10, 20, 25, 30, 40])
        c = price - price * p // 100
        opts, ans = _options(c, [price * p // 100, price - p, c + 10], rng)
        return Question("math", kind, level, f"${price}, {p}% off.  New price?",
                        f"A {price} dollar jacket is {p} percent off. What is the new price?",
                        [f"${o}" for o in opts], ans, f"{p}% of ${price} is ${price * p // 100}, so it costs ${c}.",
                        say_options=[f"{o} dollars" for o in opts])
    if kind == "mixed":
        a, b, c = rng.randint(12, 24), rng.randint(2, 9), rng.randint(3, 5)
        d = rng.randint(3, 6)
        right = (a - b) * c + d * d
        opts, ans = _options(right, [a - b * c + d * d, (a - b) * c + d * 2, right + 10], rng)
        return Question("math", kind, level, f"({a} - {b}) \u00d7 {c} + {d}\u00b2 = ?",
                        f"What is {a} minus {b}, in brackets, times {c}, plus {d} squared?", opts, ans,
                        f"Brackets first: {a - b}; \u00d7 {c} = {(a - b) * c}; plus {d * d} = {right}.")
    if kind == "root":
        a = rng.randint(12, 25)
        opts, ans = _options(a, [a + 1, a - 1, a * 2], rng)
        return Question("math", kind, level, f"\u221a{a * a} = ?", f"What is the square root of {a * a}?", opts, ans,
                        f"{a} \u00d7 {a} = {a * a}, so the root is {a}.")
    if kind == "sequence2":
        form = rng.choice(["fib", "squares", "plus_one"])
        if form == "fib":
            a, b = rng.randint(1, 3), rng.randint(2, 5)
            seq = [a, b]
            while len(seq) < 6:
                seq.append(seq[-1] + seq[-2])
            nxt, why = seq[-1] + seq[-2], "each number is the sum of the two before it"
            wrong = [seq[-1] * 2, seq[-1] + (seq[-1] - seq[-2]), nxt + 1]
        elif form == "squares":
            s0 = rng.randint(1, 4)
            seq = [(s0 + i) ** 2 for i in range(5)]
            nxt, why = (s0 + 5) ** 2, f"they are squares: {s0 + 5} \u00d7 {s0 + 5} = {(s0 + 5) ** 2}"
            wrong = [seq[-1] + (seq[-1] - seq[-2]), nxt + 1, nxt - 2]
        else:
            s0 = rng.randint(1, 3)
            seq = [(s0 + i) ** 2 + 1 for i in range(5)]
            nxt, why = (s0 + 5) ** 2 + 1, "each is a square plus one"
            wrong = [seq[-1] + (seq[-1] - seq[-2]), nxt - 1, nxt + 2]
        shown = ", ".join(map(str, seq))
        opts, ans = _options(nxt, wrong, rng)
        return Question("math", kind, level, f"{shown}, ?", f"What comes next? {shown}.", opts, ans, f"{why[0].upper()}{why[1:]}: {nxt}.")
    if kind == "speed":
        v = rng.choice([40, 45, 50, 60, 70, 75, 80, 90])
        h = rng.choice([2, 3, 4])
        d = v * h
        opts, ans = _options(v, [d - h, v + 10, d // (h + 1)], rng)
        return Question("math", kind, level, f"{d} km in {h} hours.  Speed?",
                        f"A car drives {d} kilometres in {h} hours. How fast is it going?",
                        [f"{o} km/h" for o in opts], ans, f"{d} \u00f7 {h} = {v} kilometres an hour.",
                        say_options=[f"{o} kilometres an hour" for o in opts])
    # fraction
    den = rng.choice([3, 4, 5, 8])
    num = rng.randint(1, den - 1)
    while math.gcd(num, den) != 1:
        num = rng.randint(1, den - 1)
    base = den * rng.randint(4, 15)
    c = base * num // den
    opts, ans = _options(c, [base // den, c + num, base - c], rng)
    why = f"{base} \u00f7 {den} = {c}." if num == 1 else f"{base} \u00f7 {den} = {base // den}, \u00d7 {num} = {c}."
    return Question("math", "fraction", level, f"{num}/{den} of {base} = ?", f"What is {num} {_den(den, num)} of {base}?",
                    opts, ans, why)


def _den(den: int, num: int) -> str:
    word = {2: "half", 3: "third", 4: "quarter", 5: "fifth", 8: "eighth"}[den]
    return word + ("s" if num > 1 else "")


# ------------------------------------------------------------------ geography
@lru_cache(maxsize=1)
def geo() -> list[dict]:
    data = json.loads(gzip.decompress((ASSETS / "geo.json.gz").read_bytes()))["countries"]
    for c in data:
        c["name"] = ascii_name(c["name"])
        c["capital"] = re.sub(r"Washington,\s*D\.C\.", "Washington D.C.", ascii_name(c["capital"]))
        c["cities"] = [ascii_name(x) for x in c["cities"]]
    return data


CONTINENTS = ["Africa", "Asia", "Europe", "North America", "South America", "Oceania"]
CAPITAL_MOVING = {"IDN"}  # moving its capital: skip until it is settled
THE = {"Philippines", "Netherlands", "United States", "United Kingdom", "United Arab Emirates", "Bahamas", "Gambia",
       "Czech Republic", "Central African Republic", "Dominican Republic", "Republic of the Congo", "Maldives",
       "Solomon Islands", "Marshall Islands", "Comoros", "DR Congo"}


def the(name: str) -> str:
    """'the Philippines' in a sentence."""
    return f"the {name}" if name in THE else name


TWO_CONTINENTS = {"RUS", "TUR", "EGY", "KAZ", "AZE", "GEO", "ARM", "CYP", "PAN", "IDN", "TLS", "PNG", "ISL"}


def _tiers() -> dict[int, list[dict]]:
    """Countries by how well known they are: 1 famous, 2 known, 3 harder."""
    countries = [c for c in geo() if c["pop"] > 400_000]
    ranked = sorted(countries, key=lambda c: (c["rank"], -c["pop"]))
    return {1: ranked[:40], 2: ranked[40:100], 3: ranked[100:]}


def _pick(pool: list[dict], rng: random.Random, used: set, ok=lambda c: True) -> dict | None:
    cands = [c for c in pool if c["a3"] not in used and ok(c)]
    return rng.choice(cands) if cands else None


def _geo(level: int, rng: random.Random, used: set, kinds: list[str] | None = None) -> Question | None:
    tiers = _tiers()
    pool = tiers[level]
    every = [c for t in tiers.values() for c in t]
    kinds = kinds or {1: ["shape", "shape", "capital", "continent", "in_continent"],
                      2: ["shape", "capital", "capital", "bigger", "people", "in_continent"],
                      3: ["shape", "capital", "capital", "bigger", "people", "largest"]}[level]
    for _ in range(12):
        kind = rng.choice(kinds)
        q = _geo_kind(kind, level, pool, every, rng, used)
        if q:
            return q
    return None


def _geo_kind(kind, level, pool, every, rng, used) -> Question | None:
    if kind == "shape":
        c = _pick(pool, rng, used, lambda c: c["shape"])
        if not c:
            return None
        near = [x for x in every if x["continent"] == c["continent"] and x["a3"] != c["a3"]]
        rng.shuffle(near)
        wrong = [x["name"] for x in near[: 2 if level == 1 else 3]]
        while len(wrong) < 3:
            x = rng.choice(every)
            if x["name"] not in wrong and x["a3"] != c["a3"]:
                wrong.append(x["name"])
        opts = wrong[:3] + [c["name"]]
        rng.shuffle(opts)
        used.add(c["a3"])
        return Question("geography", "shape", level, "Which country is this?", "Which country is this?", opts,
                        opts.index(c["name"]), f"It's {the(c['name'])}, in {c['continent']}.", {"map": c["a3"]})
    if kind == "capital":
        c = _pick(pool, rng, used, lambda c: c["capital"] and c["a3"] not in CAPITAL_MOVING
                  and c["capital"].lower() not in c["name"].lower())
        if not c:
            return None
        cap = c["capital"].lower()
        traps = [x for x in c["cities"] if x and x.lower() not in cap and cap not in x.lower()][:2]
        others = [x["capital"] for x in every if x["continent"] == c["continent"] and x["capital"] and x["a3"] != c["a3"]]
        rng.shuffle(others)
        wrong = (traps + [o for o in others if o not in traps])[:3]
        if len(wrong) < 3:
            return None
        opts = wrong + [c["capital"]]
        rng.shuffle(opts)
        used.add(c["a3"])
        why = f"The capital of {the(c['name'])} is {c['capital']}."
        if traps:
            why += f" {traps[0]} is a big city, but it isn't the capital."
        return Question("geography", "capital", level, f"What is the capital of {the(c['name'])}?",
                        f"What is the capital of {the(c['name'])}?", opts, opts.index(c["capital"]), why)
    if kind == "continent":
        c = _pick(pool, rng, used, lambda c: c["continent"] in CONTINENTS and c["a3"] not in TWO_CONTINENTS)
        if not c:
            return None
        wrong = [x for x in CONTINENTS if x != c["continent"]]
        rng.shuffle(wrong)
        opts = wrong[:3] + [c["continent"]]
        rng.shuffle(opts)
        used.add(c["a3"])
        return Question("geography", "continent", level, f"Which continent is {the(c['name'])} in?",
                        f"Which continent is {the(c['name'])} in?", opts, opts.index(c["continent"]),
                        f"{the(c['name'])[0].upper()}{the(c['name'])[1:]} is in {c['continent']}.", {"map": c["a3"]} if c["shape"] else {})
    if kind == "in_continent":
        cont = rng.choice(CONTINENTS)
        right = _pick(pool, rng, used, lambda c: c["continent"] == cont and c["a3"] not in TWO_CONTINENTS)
        if not right:
            return None
        wrong = [x for x in pool + every if x["continent"] != cont and x["continent"] in CONTINENTS
                 and x["a3"] not in TWO_CONTINENTS and x["a3"] != right["a3"]]
        rng.shuffle(wrong)
        names = []
        for x in wrong:
            if x["name"] not in names:
                names.append(x["name"])
            if len(names) == 3:
                break
        opts = names + [right["name"]]
        rng.shuffle(opts)
        used.add(right["a3"])
        return Question("geography", "in_continent", level, f"Which of these countries is in {cont}?",
                        f"Which of these countries is in {cont}?", opts, opts.index(right["name"]),
                        f"{right['name']} is in {cont}.")
    if kind == "bigger":
        for _ in range(30):
            a, b = rng.sample(pool if len(pool) > 5 else every, 2)
            if a["a3"] in used or b["a3"] in used:
                continue
            r = max(a["area"], b["area"]) / max(1, min(a["area"], b["area"]))
            if 1.3 <= r <= 3.5:
                big = a if a["area"] > b["area"] else b
                opts = [a["name"], b["name"]]
                used.update({a["a3"], b["a3"]})
                times = f"about {r:.1f} times" if r < 1.95 else f"about {round(r)} times"
                return Question("geography", "bigger", level, f"Which is bigger: {a['name']} or {b['name']}?",
                                f"Which country is bigger: {a['name']}, or {b['name']}?", opts, opts.index(big["name"]),
                                f"{big['name']} is {times} the size of {(b if big is a else a)['name']}.")
        return None
    if kind == "people":
        for _ in range(30):
            four = rng.sample(pool if len(pool) > 8 else every, 4)
            if any(x["a3"] in used for x in four):
                continue
            four.sort(key=lambda x: -x["pop"])
            if four[0]["pop"] >= four[1]["pop"] * 1.6 and four[0]["pop"] > 3_000_000:
                opts = [x["name"] for x in four]
                rng.shuffle(opts)
                top = four[0]
                used.add(top["a3"])
                return Question("geography", "people", level, "Which country has the most people?",
                                "Which of these countries has the most people?", opts, opts.index(top["name"]),
                                f"{top['name']} has more than {_safe_millions(top['pop'])} million people.")
        return None
    if kind == "largest":
        cont = rng.choice(["South America", "Oceania", "Africa", "Europe", "Asia", "North America"])
        inside = sorted([x for x in every if x["continent"] == cont and x["a3"] not in TWO_CONTINENTS], key=lambda x: -x["area"])
        if len(inside) < 4 or inside[0]["area"] < inside[1]["area"] * 1.2 or inside[0]["a3"] in used:
            return None
        opts = [x["name"] for x in inside[:4]]
        rng.shuffle(opts)
        used.add(inside[0]["a3"])
        return Question("geography", "largest", level, f"What is the largest country in {cont}?",
                        f"What is the largest country in {cont}?", opts, opts.index(inside[0]["name"]),
                        f"{inside[0]['name']} is the largest country in {cont}.", {"map": inside[0]["a3"]} if inside[0]["shape"] else {})
    return None


def _safe_millions(pop: int) -> int:
    """A round number safely below the population (the data is a few years old)."""
    m = pop * 0.9 / 1e6
    step = 100 if m > 400 else 50 if m > 150 else 10 if m > 30 else 5 if m > 8 else 1
    return max(1, int(m // step * step))


# ------------------------------------------------------------------ AI extras (checked twice)
AI_PROMPT = """Write {n} multiple-choice geography quiz questions about famous rivers, mountains, oceans, seas,
deserts, lakes and landmarks of the world. Difficulty: {level}.
Rules: only facts that every atlas agrees on (no "largest"/"longest" claims that experts dispute, no populations,
no recent events, no politics). Exactly 4 options, one clearly correct. Questions under 70 characters, options
under 22 characters. "explain": one short sentence (under 90 characters) with the correct fact.
Reply with JSON only: {{"questions": [{{"q": "", "options": ["", "", "", ""], "answer": 0, "explain": ""}}]}}"""

CHECK_PROMPT = """Answer these quiz questions. For each, give the index (0-3) of the correct option, or -1 if no option
is clearly correct or more than one could be.
{items}
Reply with JSON only: {{"answers": [0]}}"""


def ai_questions(llm, level: int, n: int, rng: random.Random) -> list[Question]:
    try:
        out = llm.complete_json(AI_PROMPT.format(n=n + 2, level=LEVELS[level].lower()), temperature=0.8)
        cands = []
        for x in out.get("questions", []):
            opts = [ascii_name(str(o)).strip()[:26] for o in x.get("options", [])]
            ans = int(x.get("answer", -1))
            q = ascii_name(str(x.get("q", ""))).strip()
            if len(opts) == 4 and 0 <= ans < 4 and q and len(set(o.lower() for o in opts)) == 4 and len(q) <= 90:
                cands.append((q, opts, ans, ascii_name(str(x.get("explain", ""))).strip()[:110]))
        if not cands:
            return []
        items = "\n".join(f"{i + 1}. {q} Options: " + " | ".join(f"{k}: {o}" for k, o in enumerate(opts)) for i, (q, opts, _a, _e) in enumerate(cands))
        check = llm.complete_json(CHECK_PROMPT.format(items=items), temperature=0.0).get("answers", [])
        keep = []
        for (q, opts, ans, why), again in zip(cands, check):
            if int(again) == ans:
                order = list(range(4))
                rng.shuffle(order)
                keep.append(Question("geography", "ai", level, q, q, [opts[i] for i in order], order.index(ans),
                                     why or f"The answer is {opts[ans]}."))
        return keep[:n]
    except Exception as e:  # noqa: BLE001 - the quiz is complete without them
        log.warning("AI quiz questions skipped: %s", e)
        return []


# ------------------------------------------------------------------ a whole quiz
THEMES = {
    "geography": [("mixed", "World Geography Quiz"), ("shapes", "Guess the Country by Its Shape"),
                  ("capitals", "Capital Cities Quiz")],
    "math": [("mixed", "Math Quiz"), ("mental", "Mental Math Challenge"), ("puzzles", "Number Puzzles Quiz")],
}
THEME_KINDS = {
    ("geography", "shapes"): {1: ["shape"], 2: ["shape"], 3: ["shape"]},
    ("geography", "capitals"): {1: ["capital"], 2: ["capital"], 3: ["capital"]},
    ("math", "mental"): {1: ["add", "sub", "times", "half"], 2: ["percent", "divide", "square", "order"],
                         3: ["discount", "root", "mixed", "fraction"]},
    ("math", "puzzles"): {1: ["sequence", "half", "times"], 2: ["sequence", "solve", "order"], 3: ["sequence2", "solve2", "speed"]},
}


def make_questions(topic: str, theme: str, n: int, seed: int, llm=None, levels: list[int] | None = None) -> list[Question]:
    """n questions, easy to hard (or the given levels), no country or sum asked twice."""
    rng = random.Random(seed)
    levels = levels or [1 + min(2, i * 3 // max(1, n)) for i in range(n)]
    used: set = set()
    seen: set = set()
    extra: dict[int, list[Question]] = {}
    if topic == "geography" and theme == "mixed" and llm is not None:
        for lv in sorted(set(levels)):
            want = max(0, levels.count(lv) // 5)
            if want:
                extra[lv] = ai_questions(llm, lv, want, rng)
    out = []
    for lv in levels:
        q = None
        if extra.get(lv) and rng.random() < 0.25:
            q = extra[lv].pop()
        for _ in range(20):
            if q and _key(q) not in seen:
                break
            if topic == "math":
                kinds = THEME_KINDS.get((topic, theme), {}).get(lv)
                q = _math(lv, rng, rng.choice(kinds) if kinds else None)
                q.level = lv
            else:
                q = _geo(lv, rng, used, THEME_KINDS.get((topic, theme), {}).get(lv))
        if q and _key(q) not in seen:
            seen.add(_key(q))
            out.append(q)
    return out


def _key(q: Question) -> str:
    return f"{q.text}|{q.options[q.answer]}"


def plan_quiz(topic: str, theme: str, minutes: float, seed: int, llm=None, short: bool = False) -> dict:
    """Everything a quiz video needs: title, questions, and the narration of each part."""
    if short:
        n = 5
        levels = [1, 1, 2, 2, 3]
    else:
        n = max(12, min(40, round((minutes * 60 - 45) / SECONDS_PER_QUESTION)))
        n -= n % 3
        levels = None
    qs = make_questions(topic, theme, n, seed, llm, levels)
    name = dict(THEMES[topic]).get(theme, THEMES[topic][0][1])
    return {"topic": topic, "theme": theme, "name": name, "short": short, "questions": [q.to_dict() for q in qs]}


def titles(plan: dict, rng: random.Random, for_kids: bool = False) -> tuple[str, str, str]:
    """(title, thumbnail tagline, description) for a quiz."""
    n, name, topic = len(plan["questions"]), plan["name"], plan["topic"]
    if plan["short"]:
        title = rng.choice([f"{name}: can you get all {n}? #shorts", f"Only geniuses get {n}/{n} #quiz",
                            f"{n} quick questions. What's your score? #shorts"])
        if topic == "math":
            title = title.replace("geniuses", "fast thinkers")
        return title[:95], rng.choice(["Can you get 5/5?", "Test your brain!", "Quick! 3 seconds"]), (
            f"{n} quick questions, 3 seconds each." + ("" if for_kids else " How many did you get?") + " #quiz #shorts")
    lead = {"geography": ["How good is your geography?", "Test your geography", "Can you score 100%?"],
            "math": ["No calculator allowed!", "Test your brain", "How fast is your brain?"]}[topic]
    title = rng.choice([f"{name}: {n} Questions from Easy to Impossible", f"{name} - {lead[0]} ({n} Questions)",
                        f"{lead[1]}: {n}-Question {name.replace(' Quiz', '')} Quiz"])
    tagline = rng.choice(["Test your IQ!", "Easy \u2192 Impossible", f"Can you get {n}/{n}?", "Only 1 try!"]).replace("\u2192", "to")
    desc = (f"{n} questions, from easy to hard. Pause if you need more time and count your points"
            + ("!" if for_kids else ", then write your score in the comments!")
            + "\n\nRounds: easy, medium and hard. One point for every right answer.")
    return title[:98], tagline, desc


# ------------------------------------------------------------------ narration
def scene_parts(plan: dict, for_kids: bool = False) -> list[dict]:
    """The quiz as scenes: each {"chapter", "card"|"question", "parts": [{"text", "before", "after"}]}.
    A question scene is one piece of sound: the question, silence to think, then the answer."""
    qs = [Question(**q) for q in plan["questions"]]
    short = plan["short"]
    count = COUNT_SHORT if short else COUNT_LONG
    breath = BREATH_SHORT if short else BREATH_LONG
    n = len(qs)
    out = []
    if short:
        out.append({"card": {"title": plan["name"], "lines": [f"{n} questions", "3 seconds each!"], "icon": "brain"},
                    "parts": [{"text": f"{n} quick questions, 3 seconds each. Ready? Go!", "before": 0.2, "after": 0.4}]})
    else:
        out.append({"chapter": "Intro", "card": {"title": plan["name"], "lines": [f"{n} questions: easy to hard",
                                                                                  "1 point for every right answer"],
                                                 "icon": "world" if plan["topic"] == "geography" else "calculator"},
                    "parts": [{"text": f"{n} questions. They start easy and get really hard. Give yourself one point for "
                                       f"every right answer, and keep count. Ready? Let's go!", "before": 0.4, "after": 0.8}]})
    level = 0
    for k, q in enumerate(qs, 1):
        if not short and q.level != level:
            level = q.level
            word = LEVELS[level]
            out.append({"chapter": f"Round {level}: {word}", "card": {"title": f"Round {level}", "lines": [word], "stars": level},
                        "parts": [{"text": f"Round {['', 'one', 'two', 'three'][level]}. {word}.", "before": 0.5, "after": 0.9}]})
        opts = q.say_options or q.options
        if short or q.kind == "bigger":
            ask = f"Question {k}. {q.say}" if not short else q.say
        else:
            ask = f"Question {k}. {q.say} " + " ".join(f"{LETTERS[i]}: {o}." for i, o in enumerate(opts))
        right = opts[q.answer]
        if short:
            reveal = f"{right}! {q.explain}" if q.kind in ("order", "mixed", "sequence2") else f"{right}!"
        else:
            reveal = f"The answer is {LETTERS[q.answer]}: {right}. {q.explain}" if q.kind != "bigger" else f"{right}. {q.explain}"
        out.append({"question": {**q.to_dict(), "n": k, "total": n, "count": count, "breath": breath, "round": LEVELS[q.level]},
                    "parts": [{"text": ask, "before": 0.9 if not short else 0.5, "after": breath + count + 0.15},
                              {"text": reveal, "before": 0.0, "after": 1.3 if not short else 0.7}]})
    if short:
        out.append({"card": {"title": "How many did you get?", "icon": "trophy",
                             "lines": [f"{n}/{n}: genius!", "A new quiz every day"]},
                    "parts": [{"text": "How many did you get? " + ("Tell me in the comments!" if not for_kids else "Well done!"),
                               "before": 0.4, "after": 0.8}]})
    else:
        lo, mid = n // 3, n * 2 // 3
        span = lambda a, b: f"{a}" if a == b else f"{a}-{b}"  # noqa: E731
        lines = [f"{span(0, lo)}: good start", f"{span(lo + 1, mid)}: really good", f"{span(mid + 1, n - 1)}: brilliant",
                 f"{n}/{n}: genius!"]
        tail = "" if for_kids else " Write your score in the comments, and see who else got them all."
        out.append({"chapter": "Your score", "card": {"title": "What's your score?", "lines": lines, "icon": "trophy"},
                    "parts": [{"text": f"That's the end! Count your points. {lo + 1} or more is really good, {mid + 1} or more "
                                       f"is brilliant, and {n} out of {n} is genius level.{tail}", "before": 0.6, "after": 1.5}]})
    return out


def taglines(plan: dict, rng: random.Random) -> list[str]:
    """Different thumbnail taglines to test against each other (short: they sit on a strip)."""
    n = len(plan["questions"])
    pool = [f"Can you get {n}/{n}?", "Test your IQ!", "Easy to impossible", f"Only 1% get {n}/{n}",
            "No calculator!" if plan["topic"] == "math" else "Geography genius?"]
    rng.shuffle(pool)
    return pool[:3]


def thumbnail_question(plan: dict) -> int:
    """Which question goes on the thumbnail: a picture question if there is one, else the first hard-looking one."""
    qs = plan["questions"]
    for i, q in enumerate(qs):
        if q.get("picture", {}).get("map") and q["level"] >= 2:
            return i
    for i, q in enumerate(qs):
        if q.get("picture", {}).get("map"):
            return i
    mids = [i for i, q in enumerate(qs) if q["level"] == 2]
    return mids[0] if mids else 0


def recent_quizzes(projects: list[dict]) -> list[dict]:
    """The quizzes a channel made lately, newest first, including the ones still waiting to be made."""
    out = []
    for p in projects:
        q = p.get("quiz") or ({"topic": p.get("quiz_topic"), "theme": p.get("quiz_theme")} if p.get("quiz_topic") else None)
        if q:
            out.append(q)
    return out


def next_theme(topics: list[str], recent: list[dict], rng: random.Random) -> tuple[str, str]:
    """The quiz to make next: the subject and theme used least lately (recent: past plans, newest first)."""
    topics = [t for t in topics if t in THEMES] or ["geography"]
    last = [(p.get("topic"), p.get("theme")) for p in recent[:12] if p.get("topic")]

    def uses(topic, theme=None):
        return sum(1 for i, (a, b) in enumerate(last) if a == topic and (theme is None or b == theme)) + (
            0.5 if last and last[0][0] == topic else 0)

    topic = min(topics, key=lambda t: (uses(t), rng.random()))
    theme = min((th for th, _ in THEMES[topic]), key=lambda th: (uses(topic, th), rng.random()))
    return topic, theme
