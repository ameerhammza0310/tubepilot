"""Settings (secret keys, folders) and channel profiles (what a channel is about).

Secret keys come from environment variables or a `.env` file in the project root.
Channel profiles are YAML files in the `channels/` folder, one per channel/topic.
"""
from __future__ import annotations

import json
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


@dataclass
class Settings:
    data_dir: Path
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

    @classmethod
    def load(cls) -> "Settings":
        data_dir = data_root()
        saved = read_saved_settings(data_dir).get("keys", {})

        def get(name: str, default: str = "") -> str:
            # Keys saved from the dashboard win over .env / environment variables.
            return str(saved.get(name) or _env(name, default)).strip()

        return cls(
            data_dir=data_dir,
            llm_provider=get("LLM_PROVIDER", "auto").lower(),
            gemini_api_key=get("GEMINI_API_KEY"),
            gemini_model=get("GEMINI_MODEL", "auto"),
            groq_api_key=get("GROQ_API_KEY"),
            groq_model=get("GROQ_MODEL", "auto"),
            ollama_url=get("OLLAMA_URL", "http://localhost:11434"),
            ollama_model=get("OLLAMA_MODEL", "llama3.1"),
            pexels_api_key=get("PEXELS_API_KEY"),
            pixabay_api_key=get("PIXABAY_API_KEY"),
            youtube_api_key=get("YOUTUBE_API_KEY"),
        )


# Keys that can be set from the dashboard (shown masked, never sent back in full).
EDITABLE_KEYS = (
    "GEMINI_API_KEY", "GROQ_API_KEY", "PEXELS_API_KEY", "PIXABAY_API_KEY", "YOUTUBE_API_KEY",
    "LLM_PROVIDER", "GEMINI_MODEL", "GROQ_MODEL",
)


def data_root() -> Path:
    d = Path(_env("TUBEPILOT_DATA_DIR", str(ROOT / "data")))
    d.mkdir(parents=True, exist_ok=True)
    return d


def read_saved_settings(data_dir: Path | None = None) -> dict:
    f = (data_dir or data_root()) / "settings.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def write_saved_settings(data: dict, data_dir: Path | None = None):
    f = (data_dir or data_root()) / "settings.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(f)


@dataclass
class Channel:
    """A channel profile. Every field has a sensible default, so a profile can be tiny."""

    id: str = "default"
    name: str = "My Channel"
    niche: str = "General knowledge explained"
    audience: str = "Curious adults, English speaking"
    tone: str = "Clear, confident, curious. Short sentences. No hype, no clickbait lies."
    language: str = "en"
    # Content rules the writer must follow (policy safety lives here).
    rules: list[str] = field(default_factory=list)
    # Long video
    target_minutes: float = 8.0
    # Voice: "ai" (free natural AI voice) or "human" (you record it; see tubepilot/human_voice.py)
    voice_mode: str = "ai"
    # AI voice (edge-tts voice name). List: `edge-tts --list-voices`
    voice: str = "en-US-AndrewMultilingualNeural"
    voice_rate: str = "+5%"
    # Look
    accent_color: str = "#FFD400"
    style: str = "documentary"  # documentary | punchy  (see tubepilot/styles.py)
    music_dir: str = ""  # folder with royalty-free music you own the rights to
    music_volume: float = 0.08
    # Shorts
    shorts_per_video: int = 3
    # Text added to the end of every description
    description_footer: str = ""
    # Seed keywords for competitor research
    seed_keywords: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path) -> "Channel":
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        known = {f.name for f in fields(cls)}
        unknown = set(raw) - known
        if unknown:
            raise ValueError(f"Unknown keys in {path}: {', '.join(sorted(unknown))}")
        ch = cls(**raw)
        if ch.id == "default":
            ch.id = slugify(ch.name)
        return ch

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    def save(self, path: str | Path):
        Path(path).write_text(yaml.safe_dump(self.to_dict(), sort_keys=False, allow_unicode=True), encoding="utf-8")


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
