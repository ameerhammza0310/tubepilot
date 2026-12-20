"""The languages a channel can speak, and how the AI writes them.

English is plain English. Hindi and Urdu are written the way people really talk in India and Pakistan:
everyday Hindi or Urdu with the English words everybody uses ("Hinglish", Urdu mixed with English), never the
formal textbook language that nobody speaks.

Every scene of a Hindi or Urdu script has two texts:
- "narration": Roman script, the way people type on WhatsApp ("Aaj hum baat karenge ki inflation...").
  This is what viewers read in the captions, and what the editor works with.
- "say": the same words in Devanagari (Hindi) or Urdu script, for the AI voice, which pronounces its own
  script far better than Roman letters. The voice's word timings are then put back on the Roman words, so the
  captions still light up word by word in time with the voice.
"""
from __future__ import annotations

import logging
import re

log = logging.getLogger(__name__)

LANGUAGES = {
    "en": {"label": "English", "name": "English", "script": "Latin", "mixed": False},
    "hi": {"label": "Hindi (everyday Hinglish)", "name": "Hindi", "script": "Devanagari", "mixed": True},
    "ur": {"label": "Urdu (everyday Urdu with English)", "name": "Urdu", "script": "Urdu (Nastaliq)", "mixed": True},
}

_ALIASES = {
    "english": "en", "eng": "en", "en-us": "en", "en-gb": "en", "en-in": "en", "en_us": "en", "en_gb": "en",
    "hindi": "hi", "hinglish": "hi", "hi-in": "hi", "hi_in": "hi", "hin": "hi",
    "urdu": "ur", "ur-pk": "ur", "ur-in": "ur", "ur_pk": "ur", "urd": "ur", "roman urdu": "ur",
}


def normalize(value) -> str:
    """'English', 'en-US', 'hinglish', 'Urdu' -> en / hi / ur. Anything unknown becomes English."""
    v = str(value or "").strip().lower()
    if v in LANGUAGES:
        return v
    return _ALIASES.get(v, _ALIASES.get(v.split("-")[0].split("_")[0], "en"))


def is_mixed(lang: str) -> bool:
    """True for the languages that are written in Roman letters but spoken from their own script."""
    return LANGUAGES.get(lang, LANGUAGES["en"])["mixed"]


def name(lang: str) -> str:
    return LANGUAGES.get(lang, LANGUAGES["en"])["name"]


_RULES = {
    "hi": """LANGUAGE: Hindi, exactly the way people in India really talk (everyday Hinglish), never formal Hindi.
- Talk like a popular Indian YouTuber talks to a friend: Hindi sentences, with the English words people really
  use every day (phone, salary, bank, loan, EMI, interest, market, percent, actually, basically, problem, plan,
  simple, business, company, tax, government, savings, investment...). Whenever people would say the English
  word, use the English word.
- Never use formal, textbook or "shuddh" Hindi words that nobody says in conversation: say "inflation", not
  "mudrasphiti"; "economy", not "arthvyavastha"; "investment", not "nivesh"; "computer", not "sanganak".
  If a word would sound like a news anchor reading a government notice, use the everyday word.
- "{field}": Roman script, written the way people type Hinglish on WhatsApp
  (e.g. "Aaj hum baat karenge ki inflation aapki savings ko kaise kha jaati hai."). It becomes the captions.
- "say": the SAME words in the SAME order, written in Devanagari for the Hindi voice to read aloud. English words
  are written in Devanagari the way they are pronounced (inflation = इन्फ्लेशन, savings = सेविंग्स,
  bank = बैंक). Keep digits as digits. One "say" word for each "{field}" word whenever possible.
- Title, description and tags: Roman-script Hinglish or English, the way people in India search on YouTube.
- On-screen words, graphics, labels, chapter titles and thumbnail words: short, in Roman letters (simple English
  or Hinglish), never in Devanagari.""",
    "ur": """LANGUAGE: Urdu, exactly the way people in Pakistan really talk (everyday Urdu mixed with English), never formal Urdu.
- Talk like a popular Pakistani YouTuber talks to a friend: Urdu sentences, with the English words people really
  use every day (mobile, salary, bank, loan, interest, market, percent, actually, basically, problem, plan,
  simple, business, company, tax, government, savings, investment...). Whenever people would say the English
  word, use the English word.
- Never use heavy, literary or bookish Urdu that nobody says in conversation: say "mehngai" or "inflation", not
  "iftiraat-e-zar"; "economy", not "maeeshat"; "investment", not "sarmaya kari".
  If a word would sound like a PTV news bulletin or a poem, use the everyday word.
- "{field}": Roman Urdu, written the way people type it on WhatsApp
  (e.g. "Aaj hum baat karein ge ke mehngai aap ki savings ko kaise kha jati hai."). It becomes the captions.
- "say": the SAME words in the SAME order, written in Urdu script for the Urdu voice to read aloud. English words
  are written in Urdu script the way they are pronounced (inflation = انفلیشن, savings = سیونگز, bank = بینک).
  Keep digits as digits. One "say" word for each "{field}" word whenever possible.
- Title, description and tags: Roman Urdu or English, the way people in Pakistan search on YouTube.
- On-screen words, graphics, labels, chapter titles and thumbnail words: short, in Roman letters (simple English
  or Roman Urdu), never in Urdu script.""",
}


def rules(lang: str, field: str = "narration") -> str:
    """The language block for a writing prompt."""
    if lang in _RULES:
        return _RULES[lang].format(field=field)
    return "LANGUAGE: English (simple, natural spoken English)."


def say_field(lang: str) -> str:
    """The extra JSON key a scene gets in the reply shape (empty for English)."""
    return ', "say": ""' if is_mixed(lang) else ""


_NATIVE = {"hi": re.compile(r"[\u0900-\u097F]"), "ur": re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")}


def clean_say(lang: str, say, roman: str) -> str:
    """The voice text of a scene: kept only if it is really written in the language's own script."""
    if not is_mixed(lang):
        return ""
    s = re.sub(r"\s+", " ", str(say or "")).strip()
    if not s or not _NATIVE[lang].search(s):
        return ""
    # A "say" far shorter or longer than the caption is a different sentence, not the same words.
    n, m = len(roman.split()), len(s.split())
    if n and not (0.5 <= m / n <= 2.0):
        return ""
    return s[:1200]


TRANSLIT_PROMPT = """Rewrite each line below in {script} script, word for word, for a {name} text-to-speech voice.
The lines are everyday spoken {name} written in Roman letters, with English words mixed in. Keep the same words in
the same order. Write English words in {script} script the way they are pronounced. Keep digits as digits.
Do not translate, do not make it more formal, do not add or drop words.

LINES:
{lines}

Reply with JSON only: {{"lines": ["", ...]}} with exactly {n} lines, in the same order."""


def fill_say(llm, lang: str, scenes: list, text_of=lambda s: s.narration, get=lambda s: s.say,
             put=lambda s, v: setattr(s, "say", v)) -> int:
    """Write the missing voice texts (native script) in one AI call; returns how many were filled.
    Without AI (or if it fails) the Roman text is read as it is."""
    if not is_mixed(lang) or llm is None or getattr(llm, "name", "") == "offline":
        return 0
    todo = [s for s in scenes if text_of(s).strip() and not get(s)]
    if not todo:
        return 0
    filled = 0
    for start in range(0, len(todo), 30):
        batch = todo[start:start + 30]
        prompt = TRANSLIT_PROMPT.format(script=LANGUAGES[lang]["script"], name=name(lang), n=len(batch),
                                        lines="\n".join(f"{i + 1}. {text_of(s)}" for i, s in enumerate(batch)))
        try:
            out = llm.complete_json(prompt, temperature=0.2)
            lines = out.get("lines") if isinstance(out, dict) else out
            for s, line in zip(batch, lines or []):
                v = clean_say(lang, re.sub(r"^\d+\.\s*", "", str(line or "")), text_of(s))
                if v:
                    put(s, v)
                    filled += 1
        except Exception as e:  # noqa: BLE001 - the voice then reads the Roman text
            log.warning("Writing the %s voice text failed: %s", name(lang), e)
    return filled


def remap_words(roman: str, spoken: list, duration: float, word_cls) -> list:
    """Put the voice's word timings (spoken from the native script) onto the Roman caption words.
    The two texts are the same words, so word i of one is near word i of the other; when the counts differ the
    timings are spread proportionally, so the captions stay in time from the first word to the last."""
    tokens = roman.split()
    if not tokens:
        return []
    if not spoken:
        from .tts import estimate_words

        return estimate_words(roman, duration)
    n, m = len(tokens), len(spoken)
    if n == m:
        return [word_cls(t, w.start, w.end) for t, w in zip(tokens, spoken)]
    marks = [w.start for w in spoken] + [spoken[-1].end]  # mark k = when spoken word k starts (k = m: the end)

    def at(x: float) -> float:
        k = min(int(x), m - 1)
        f = x - k
        nxt = marks[k + 1] if k + 1 < len(marks) else marks[-1]
        return marks[k] + (nxt - marks[k]) * f

    out = []
    for i, t in enumerate(tokens):
        a, b = at(i * m / n), at((i + 1) * m / n)
        out.append(word_cls(t, round(a, 3), round(max(a + 0.05, b - 0.02), 3)))
    return out
