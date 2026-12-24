"""Settings (secret keys, folders) and channel profiles (what a channel is about).

Secret keys come from environment variables or a `.env` file in the project root.
Channel profiles are YAML files in the `channels/` folder, one per channel/topic.
"""
from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass, field, fields
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
ASSETS = Path(__file__).resolve().parent / "assets"
FONT_DIR = ASSETS / "fonts"

try:  # optional: load a .env file if python-dotenv is installed
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:  # pragma: no cover
    pass


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


OWNER = "owner"  # the server owner's account (the only one until accounts are sold)


@dataclass
class Settings:
    """Everything one account needs to make videos: its folder and its keys."""

    account_id: str
    data_dir: Path  # this account's folder: channels, projects, ideas
    stock_dir: Path  # shared cache of downloaded free stock footage
    llm_provider: str  # auto | gemini | groq | ollama | offline
    gemini_api_key: str
    gemini_model: str
    groq_api_key: str
    groq_model: str
    ollama_url: str
    ollama_model: str
    pexels_api_key: str
    pixabay_api_key: str
    youtube_api_key: str
    google_client_id: str  # publishing to YouTube (OAuth client from Google Cloud)
    google_client_secret: str
    instagram_app_id: str  # publishing to Instagram (Meta app, Instagram Login)
    instagram_app_secret: str
    image_provider: str  # AI thumbnail images: auto | gemini | cloudflare | pollinations | off
    cloudflare_account_id: str
    cloudflare_api_token: str
    pollinations_api_key: str
    timezone: str
    tavily_api_key: str = ""

    @classmethod
    def load(cls, account_id: str = OWNER) -> "Settings":
        acc = read_account(account_id)
        saved = acc.get("keys", {})

        def get(name: str, default: str = "") -> str:
            # Keys saved in the dashboard win. Only the owner account may fall back to
            # the server's .env / environment, so other accounts never use the owner's keys.
            env = _env(name, default) if account_id == OWNER else default
            return str(saved.get(name) or env).strip()

        stock = data_root() / "stock"
        stock.mkdir(exist_ok=True)
        return cls(
            account_id=account_id,
            data_dir=account_dir(account_id),
            stock_dir=stock,
            llm_provider=get("LLM_PROVIDER", "auto").lower(),
            gemini_api_key=get("GEMINI_API_KEY"),
            gemini_model=get("GEMINI_MODEL", "auto"),
            groq_api_key=get("GROQ_API_KEY"),
            groq_model=get("GROQ_MODEL", "auto"),
            ollama_url=get("OLLAMA_URL", "http://localhost:11434"),
            ollama_model=get("OLLAMA_MODEL", "llama3.1"),
            pexels_api_key=get("PEXELS_API_KEY"),
            pixabay_api_key=get("PIXABAY_API_KEY"),
            tavily_api_key=get("TAVILY_API_KEY"),
            youtube_api_key=get("YOUTUBE_API_KEY"),
            google_client_id=get("GOOGLE_CLIENT_ID"),
            google_client_secret=get("GOOGLE_CLIENT_SECRET"),
            instagram_app_id=get("INSTAGRAM_APP_ID"),
            instagram_app_secret=get("INSTAGRAM_APP_SECRET"),
            image_provider=get("IMAGE_PROVIDER", "auto").lower(),
            cloudflare_account_id=get("CLOUDFLARE_ACCOUNT_ID"),
            cloudflare_api_token=get("CLOUDFLARE_API_TOKEN"),
            pollinations_api_key=get("POLLINATIONS_API_KEY"),
            timezone=acc.get("timezone") or "UTC",
        )


# Keys that can be set from the dashboard (shown masked, never sent back in full).
EDITABLE_KEYS = (
    "GEMINI_API_KEY", "GROQ_API_KEY", "PEXELS_API_KEY", "PIXABAY_API_KEY", "YOUTUBE_API_KEY", "TAVILY_API_KEY",
    "LLM_PROVIDER", "GEMINI_MODEL", "GROQ_MODEL",
    "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "INSTAGRAM_APP_ID", "INSTAGRAM_APP_SECRET",
    "IMAGE_PROVIDER", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN", "POLLINATIONS_API_KEY",
)
ACCOUNT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")


def data_root() -> Path:
    d = Path(_env("TUBEPILOT_DATA_DIR", str(ROOT / "data")))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _read_json(f: Path) -> dict:
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def _write_private_json(f: Path, data: dict):
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(f)


# ---- server-wide settings (session signing secret)
def read_system() -> dict:
    return _read_json(data_root() / "system.json")


def write_system(data: dict):
    _write_private_json(data_root() / "system.json", data)


# ---- accounts: data/accounts/<id>/account.json holds name, password hash, keys, timezone
def account_dir(account_id: str) -> Path:
    if not ACCOUNT_ID.match(account_id or ""):
        raise ValueError(f"invalid account id: {account_id!r}")
    d = data_root() / "accounts" / account_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def account_exists(account_id: str) -> bool:
    return bool(ACCOUNT_ID.match(account_id or "")) and (data_root() / "accounts" / account_id / "account.json").exists()


def list_accounts() -> list[str]:
    root = data_root() / "accounts"
    return sorted(p.parent.name for p in root.glob("*/account.json")) if root.exists() else []


def read_account(account_id: str) -> dict:
    return _read_json(account_dir(account_id) / "account.json")


def write_account(account_id: str, data: dict):
    _write_private_json(account_dir(account_id) / "account.json", data)


def migrate_legacy_layout():
    """Before accounts existed, everything lived directly in data/. Move it into the owner account."""
    root = data_root()
    old_settings = root / "settings.json"
    old_dirs = [root / n for n in ("projects", "channels", "ideas") if (root / n).exists()]
    if not old_settings.exists() and not old_dirs:
        return False
    dest = account_dir(OWNER)
    for d in old_dirs:
        target = dest / d.name
        if not target.exists():
            d.rename(target)
    if old_settings.exists():
        old = _read_json(old_settings)
        acc = read_account(OWNER)
        acc.setdefault("name", "Owner")
        if old.get("password_hash") and not acc.get("password_hash"):
            acc["password_hash"] = old["password_hash"]
        acc.setdefault("keys", {}).update({k: v for k, v in old.get("keys", {}).items() if v})
        write_account(OWNER, acc)
        if old.get("secret") and not read_system().get("secret"):
            write_system({**read_system(), "secret": old["secret"]})
        old_settings.unlink()  # its contents now live in the owner account
    return True


LOOKS = ("footage", "motion", "whiteboard")  # what a normal channel's video can be made of
CHANNEL_LOOKS = ("auto", *LOOKS)  # "auto": Nuria picks the look that suits each topic
KINDS = ("general", "quiz", "stories")  # normal channel | quiz channel | kids story channel
QUIZ_TOPICS = ("math", "geography")

# Narrator voices: free Microsoft voices (edge-tts), each with the speed and pitch that suit its job. A story
# is read slowly and warmly, a quiz is hosted brightly, an explainer is clear and confident. "kinds" says which
# channel type a voice is made for; the first voice of a type is that type's default.
VOICE_PRESETS = (
    {"id": "story-ava", "label": "Ava: warm storyteller (woman, US)", "voice": "en-US-AvaMultilingualNeural",
     "rate": "-8%", "pitch": "+0Hz", "kinds": ["stories"]},
    {"id": "story-sonia", "label": "Sonia: gentle storyteller (woman, UK)", "voice": "en-GB-SoniaNeural",
     "rate": "-10%", "pitch": "+0Hz", "kinds": ["stories"]},
    {"id": "story-emma", "label": "Emma: cheerful storyteller (woman, US)", "voice": "en-US-EmmaMultilingualNeural",
     "rate": "-6%", "pitch": "+0Hz", "kinds": ["stories"]},
    {"id": "story-ryan", "label": "Ryan: grandpa storyteller (man, UK)", "voice": "en-GB-RyanNeural",
     "rate": "-12%", "pitch": "-3Hz", "kinds": ["stories"]},
    {"id": "story-andrew", "label": "Andrew: calm storyteller (man, US)", "voice": "en-US-AndrewMultilingualNeural",
     "rate": "-8%", "pitch": "+0Hz", "kinds": ["stories"]},
    {"id": "quiz-guy", "label": "Guy: energetic quiz host (man, US)", "voice": "en-US-GuyNeural",
     "rate": "+6%", "pitch": "+0Hz", "kinds": ["quiz"]},
    {"id": "quiz-jenny", "label": "Jenny: friendly quiz host (woman, US)", "voice": "en-US-JennyNeural",
     "rate": "+5%", "pitch": "+0Hz", "kinds": ["quiz"]},
    {"id": "quiz-brian", "label": "Brian: relaxed quiz host (man, US)", "voice": "en-US-BrianMultilingualNeural",
     "rate": "+6%", "pitch": "+0Hz", "kinds": ["quiz"]},
    {"id": "quiz-libby", "label": "Libby: bright quiz host (woman, UK)", "voice": "en-GB-LibbyNeural",
     "rate": "+4%", "pitch": "+0Hz", "kinds": ["quiz"]},
    {"id": "explain-andrew", "label": "Andrew: confident explainer (man, US)", "voice": "en-US-AndrewMultilingualNeural",
     "rate": "+5%", "pitch": "+0Hz", "kinds": ["general"]},
    {"id": "explain-ava", "label": "Ava: clear explainer (woman, US)", "voice": "en-US-AvaMultilingualNeural",
     "rate": "+3%", "pitch": "+0Hz", "kinds": ["general"]},
    {"id": "explain-christopher", "label": "Christopher: calm, serious (man, US)", "voice": "en-US-ChristopherNeural",
     "rate": "+2%", "pitch": "+0Hz", "kinds": ["general"]},
    {"id": "explain-aria", "label": "Aria: upbeat explainer (woman, US)", "voice": "en-US-AriaNeural",
     "rate": "+4%", "pitch": "+0Hz", "kinds": ["general"]},
    {"id": "explain-thomas", "label": "Thomas: documentary (man, UK)", "voice": "en-GB-ThomasNeural",
     "rate": "+0%", "pitch": "+0Hz", "kinds": ["general"]},
    {"id": "explain-prabhat", "label": "Prabhat: Indian English (man)", "voice": "en-IN-PrabhatNeural",
     "rate": "+2%", "pitch": "+0Hz", "kinds": ["general"]},
    {"id": "explain-neerja", "label": "Neerja: Indian English (woman)", "voice": "en-IN-NeerjaNeural",
     "rate": "+2%", "pitch": "+0Hz", "kinds": ["general"]},
    # Hindi and Urdu: these voices read their own script (see languages.py), so the everyday mix of Hindi or
    # Urdu with English words sounds the way people really talk.
    {"id": "hi-madhur", "label": "Madhur: friendly explainer (man, India)", "voice": "hi-IN-MadhurNeural",
     "rate": "+4%", "pitch": "+0Hz", "kinds": ["general"], "lang": "hi"},
    {"id": "hi-swara", "label": "Swara: clear explainer (woman, India)", "voice": "hi-IN-SwaraNeural",
     "rate": "+3%", "pitch": "+0Hz", "kinds": ["general"], "lang": "hi"},
    {"id": "hi-swara-story", "label": "Swara: warm storyteller (woman, India)", "voice": "hi-IN-SwaraNeural",
     "rate": "-8%", "pitch": "+0Hz", "kinds": ["stories"], "lang": "hi"},
    {"id": "hi-madhur-story", "label": "Madhur: gentle storyteller (man, India)", "voice": "hi-IN-MadhurNeural",
     "rate": "-10%", "pitch": "-2Hz", "kinds": ["stories"], "lang": "hi"},
    {"id": "ur-asad", "label": "Asad: confident explainer (man, Pakistan)", "voice": "ur-PK-AsadNeural",
     "rate": "+3%", "pitch": "+0Hz", "kinds": ["general"], "lang": "ur"},
    {"id": "ur-uzma", "label": "Uzma: clear explainer (woman, Pakistan)", "voice": "ur-PK-UzmaNeural",
     "rate": "+2%", "pitch": "+0Hz", "kinds": ["general"], "lang": "ur"},
    {"id": "ur-salman", "label": "Salman: calm explainer (man, India)", "voice": "ur-IN-SalmanNeural",
     "rate": "+2%", "pitch": "+0Hz", "kinds": ["general"], "lang": "ur"},
    {"id": "ur-uzma-story", "label": "Uzma: warm storyteller (woman, Pakistan)", "voice": "ur-PK-UzmaNeural",
     "rate": "-8%", "pitch": "+0Hz", "kinds": ["stories"], "lang": "ur"},
    {"id": "ur-gul-story", "label": "Gul: soft storyteller (woman, India)", "voice": "ur-IN-GulNeural",
     "rate": "-8%", "pitch": "+0Hz", "kinds": ["stories"], "lang": "ur"},
    {"id": "ur-asad-story", "label": "Asad: gentle storyteller (man, Pakistan)", "voice": "ur-PK-AsadNeural",
     "rate": "-10%", "pitch": "-2Hz", "kinds": ["stories"], "lang": "ur"},
)
for _v in VOICE_PRESETS:
    _v.setdefault("lang", "en")


def default_voice(kind: str, lang: str = "en") -> dict:
    """The voice a new channel of this type (and language) starts with."""
    return next((v for v in VOICE_PRESETS if v["lang"] == lang and (kind in v["kinds"] or kind not in KINDS)),
                next((v for v in VOICE_PRESETS if v["lang"] == lang), VOICE_PRESETS[0]))


def voice_language(voice: str) -> str:
    """en / hi / ur for an AI voice name (hi-IN-SwaraNeural -> hi)."""
    return {"hi": "hi", "ur": "ur"}.get((voice or "").split("-")[0].lower(), "en")


def check_voice(voice: str, rate: str, pitch: str) -> tuple[str, str, str]:
    """Clean a voice name, speed (+5%) and pitch (-2Hz); ValueError when one is not valid."""
    voice, rate, pitch = (voice or "").strip(), (rate or "+0%").strip(), (pitch or "+0Hz").strip()
    if not re.match(r"^[a-z]{2,3}-[A-Za-z]{2,4}-[A-Za-z]{2,40}Neural$", voice):
        raise ValueError("AI voice name must look like en-US-AvaMultilingualNeural")
    if not re.match(r"^[+-]?\d{1,2}%$", rate):
        raise ValueError("Voice speed must look like +5% or -8%")
    if not re.match(r"^[+-]?\d{1,2}Hz$", pitch):
        raise ValueError("Voice pitch must look like +0Hz or -3Hz")
    rate = rate if rate[0] in "+-" else "+" + rate
    pitch = pitch if pitch[0] in "+-" else "+" + pitch
    return voice, rate, pitch


@dataclass
class Channel:
    """A channel profile. Every field has a sensible default, so a profile can be tiny."""

    id: str = "default"
    name: str = "My Channel"
    # What kind of channel this is:
    #   general - any topic; each video in the look that suits it (stock footage, motion graphics or whiteboard)
    #   quiz    - whiteboard quizzes (math, geography): question, countdown, the answer turns green, score yourself
    #   stories - picture-book stories for kids: a new AI painting for every scene, read-along captions
    kind: str = "general"
    # Made for kids: every upload is marked "made for kids" (the law requires it for videos aimed at children;
    # YouTube then turns off comments and personalised ads on them)
    for_kids: bool = False
    # "long": long videos (on post_days) + Shorts; "shorts": the channel posts only Shorts
    format: str = "long"
    # Shorts written separately every day, each on its own topic (on top of the Shorts made from long videos)
    daily_shorts: int = 0
    # Quiz channels: which quizzes to make
    quiz_topics: list[str] = field(default_factory=lambda: ["math", "geography"])
    # Story channels: the children's age and the look of the paintings (plain words)
    story_age: str = "4-8"
    story_style: str = ""
    niche: str = "General knowledge explained"
    audience: str = "Curious adults, English speaking"
    tone: str = "Clear, confident, curious. Short sentences. No hype, no clickbait lies."
    language: str = "en"
    # Content rules the writer must follow (policy safety lives here).
    rules: list[str] = field(default_factory=list)
    # Lessons learned from your feedback (added by you or by the assistant); every new script follows them.
    guidelines: list[str] = field(default_factory=list)
    # Long video
    target_minutes: float = 8.0
    # Voice: "ai" (free natural AI voice) or "human" (you record it; see tubepilot/human_voice.py)
    voice_mode: str = "ai"
    # AI voice (edge-tts voice name). List: `edge-tts --list-voices`
    voice: str = "en-US-AndrewMultilingualNeural"
    voice_rate: str = "+5%"
    voice_pitch: str = "+0Hz"  # lower (-3Hz) sounds older and calmer, higher sounds brighter
    # Look
    accent_color: str = "#FFD400"
    style: str = "documentary"  # documentary | punchy  (see tubepilot/styles.py)
    # What the picture is made of: stock footage with motion graphics on top, a whole film of premium
    # motion graphics, or a hand-drawn whiteboard film (see tubepilot/animate/)
    video_look: str = "auto"  # auto | footage | motion | whiteboard (normal channels)
    # Thumbnails: where the picture comes from (auto = AI picture when set up, else a video frame),
    # how they should look (plain words, e.g. "dark background, one glowing gold coin, red arrow"),
    # where the text goes (left | right | center | bottom | none) and the text colour
    thumb_source: str = "auto"
    thumb_style: str = ""
    thumb_layout: str = "left"
    thumb_text_color: str = "#FFFFFF"
    # How the words should look, in plain words ("huge yellow words top right on a black box"), and the
    # exact settings it was turned into (position, font, effect, size, colours, tilt; see thumbnail.py)
    thumb_text_look: str = ""
    thumb_look: dict = field(default_factory=dict)
    # With Gemini pictures: let Gemini write the words into the picture (looks the most professional)
    # instead of Nuria placing them on top
    thumb_ai_words: bool = True
    music_dir: str = ""  # folder with royalty-free music you own the rights to
    music_volume: float = 0.08
    sfx_amount: str = "normal"  # normal | light | off  (sound effects; see sfx.py)
    # Shorts
    shorts_per_video: int = 3
    # Text added to the end of every description
    description_footer: str = ""
    # Show a small animated subscribe button in videos (the voice never asks)
    subscribe_prompt: bool = True
    # Autopilot: make a video by itself on these days at this time (account timezone)
    autopilot: bool = False
    auto_days: list[str] = field(default_factory=lambda: ["mon", "wed", "fri"])
    auto_time: str = "17:00"
    # Full autopilot: approve and post autopilot videos by itself when the quality checks pass
    auto_publish: bool = False
    # Posting plan: the long video goes up on these days at post_time; `shorts_per_day` Shorts go up every
    # day at short_times (taken from any finished video, oldest first, each after its own long video).
    # Autopilot makes a new video on the posting days.
    post_days: list[str] = field(default_factory=lambda: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"])
    post_time: str = "18:00"
    shorts_per_day: int = 3
    short_times: list[str] = field(default_factory=lambda: ["09:00", "13:00", "21:00"])  # one Short per slot
    # Publishing: default YouTube visibility and Instagram hashtags (without #)
    yt_privacy: str = "public"
    hashtags: list[str] = field(default_factory=list)
    # Seed keywords for competitor research
    seed_keywords: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path) -> "Channel":
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        known = {f.name for f in fields(cls)}
        unknown = set(raw) - known
        if unknown:
            raise ValueError(f"Unknown keys in {path}: {', '.join(sorted(unknown))}")
        if "post_days" not in raw and raw.get("auto_days"):  # older channels: post on the days videos were made
            raw["post_days"] = list(raw["auto_days"])
        if "shorts_per_day" not in raw and isinstance(raw.get("short_times"), list):
            raw["shorts_per_day"] = len(raw["short_times"])
        ch = cls(**raw)
        if ch.kind == "general" and (ch.id == "money-explained" or (ch.id == "default" and ch.name == "Money Explained")):
            # Migrate only the exact old starter rule. Leave custom restrictions untouched.
            old = "Only use well-established historical facts. Do not invent numbers, dates or quotes."
            current = "Use dated, attributable reporting for current events and established facts for history. Never invent numbers, dates or quotes."
            ch.rules = [current if rule == old else rule for rule in ch.rules]
        if ch.id == "default":
            ch.id = slugify(ch.name)
        return ch

    def validate(self):
        days = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
        self.auto_days = [d for d in (x.lower()[:3] for x in self.auto_days) if d in days]
        if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", self.auto_time or ""):
            raise ValueError("Autopilot time must look like 17:00")
        hhmm = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
        if not hhmm.match(self.post_time or ""):
            raise ValueError("Posting time must look like 18:00")
        times = [t.strip() for t in self.short_times if str(t).strip()]
        bad = [t for t in times if not hhmm.match(t)]
        if bad:
            raise ValueError(f"Shorts times must look like 09:00 (got {bad[0]})")
        self.short_times = sorted(set(times))[:8]
        self.post_days = [d for d in days_order() if d in {x.lower()[:3] for x in self.post_days}]
        if not self.post_days and self.format == "long":
            raise ValueError("Pick at least one day for the long video")
        if not 0 <= int(self.shorts_per_day) <= 8:
            raise ValueError("Shorts per day must be 0-8")
        self.shorts_per_day = int(self.shorts_per_day)
        if not 0 <= int(self.shorts_per_video) <= 6:
            raise ValueError("Shorts per video must be 0-6")
        self.shorts_per_video = int(self.shorts_per_video)
        self.shorts_per_day = min(8, self.posting_slots())
        if len(self.short_times) != self.shorts_per_day:
            self.short_times = spread_times(self.shorts_per_day)
        self.auto_days = list(self.post_days)  # autopilot makes a video for every posting day
        if self.sfx_amount not in ("normal", "light", "off"):
            self.sfx_amount = "normal"
        if self.video_look not in CHANNEL_LOOKS:
            self.video_look = "auto"
        if self.kind not in KINDS:
            raise ValueError("Channel type must be general, quiz or stories")
        if self.format not in ("long", "shorts"):
            raise ValueError("Channel format must be long (long videos + Shorts) or shorts (Shorts only)")
        self.for_kids = bool(self.for_kids)
        if not 0 <= int(self.daily_shorts) <= 8:
            raise ValueError("Separate Shorts per day must be 0-8")
        self.daily_shorts = int(self.daily_shorts)
        if self.format == "shorts" and self.daily_shorts < 1:
            raise ValueError("A Shorts-only channel needs at least 1 Short a day")
        self.quiz_topics = [t for t in QUIZ_TOPICS if t in {str(x).lower() for x in self.quiz_topics}] or list(QUIZ_TOPICS)
        self.story_age = (self.story_age or "4-8").strip()[:20]
        self.story_style = (self.story_style or "").strip()[:400]
        if self.voice_mode not in ("ai", "human"):
            raise ValueError("voice_mode must be ai or human")
        self.voice, self.voice_rate, self.voice_pitch = check_voice(self.voice, self.voice_rate, self.voice_pitch)
        from .languages import normalize

        # Quizzes are English for now (their questions, answers and countdown lines are written in English).
        self.language = "en" if self.kind == "quiz" else normalize(self.language)
        if voice_language(self.voice) != self.language:  # never an English voice reading Hindi, or the other way
            v = default_voice(self.kind, self.language)
            self.voice, self.voice_rate, self.voice_pitch = v["voice"], v["rate"], v["pitch"]
        if not 1 <= float(self.target_minutes) <= 30:
            raise ValueError("Video length must be 1-30 minutes")
        if not 0 <= int(self.shorts_per_video) <= 6:
            raise ValueError("Shorts per video must be 0-6")
        if self.yt_privacy not in ("private", "unlisted", "public"):
            raise ValueError("YouTube visibility must be private, unlisted or public")
        self.hashtags = [h.strip().lstrip("#") for h in self.hashtags if h.strip().lstrip("#")][:15]
        self.guidelines = [g.strip()[:300] for g in self.guidelines if g and g.strip()][:40]
        self.thumb_ai_words = bool(self.thumb_ai_words)
        if self.thumb_source not in ("auto", "ai", "footage"):
            raise ValueError("Thumbnail picture must be auto, ai or footage")
        if self.thumb_layout not in ("top-left", "top", "top-right", "left", "center", "right",
                                     "bottom-left", "bottom", "bottom-right", "none"):
            raise ValueError("Unknown thumbnail text position")
        for name, col in (("Accent colour", self.accent_color), ("Thumbnail text colour", self.thumb_text_color)):
            if not re.match(r"^#[0-9a-fA-F]{6}$", col or ""):
                raise ValueError(f"{name} must look like #FFD400")
        self.thumb_style = (self.thumb_style or "").strip()[:600]
        self.thumb_text_look = (self.thumb_text_look or "").strip()[:500]
        from .thumbnail import normalize_look

        self.thumb_look = normalize_look(self.thumb_look if isinstance(self.thumb_look, dict) else {},
                                         {"position": self.thumb_layout, "text_color": self.thumb_text_color,
                                          "accent_color": self.accent_color})
        self.thumb_layout, self.thumb_text_color = self.thumb_look["position"], self.thumb_look["text_color"]

    def posting_slots(self) -> int:
        """Shorts that go up each day: the separate daily Shorts, plus the Shorts made from long videos
        (spread over the week)."""
        if self.format == "shorts":
            return self.daily_shorts
        from_long = math.ceil(len(self.post_days) * self.shorts_per_video / 7)
        return self.daily_shorts + from_long

    @property
    def makes_long(self) -> bool:
        return self.format == "long"

    def fixed_look(self) -> str | None:
        """The one look a quiz or story channel always uses (None: a normal channel chooses)."""
        return {"quiz": "quiz", "stories": "storybook"}.get(self.kind)

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    def save(self, path: str | Path):
        Path(path).write_text(yaml.safe_dump(self.to_dict(), sort_keys=False, allow_unicode=True), encoding="utf-8")


def days_order() -> list[str]:
    return ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def spread_times(n: int) -> list[str]:
    """n times spread over the day, 09:00 to 21:00 (one Short each)."""
    if n <= 0:
        return []
    if n == 1:
        return ["13:00"]
    return sorted({f"{round(9 + 12 * i / (n - 1)):02d}:00" for i in range(n)})[:n] if n <= 13 else []


def slugify(text: str, max_len: int = 60) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return text[:max_len].strip("-") or "untitled"


def hex_to_ass(color: str, alpha: int = 0) -> str:
    """'#RRGGBB' -> ASS '&HAABBGGRR'."""
    c = color.lstrip("#")
    r, g, b = c[0:2], c[2:4], c[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
