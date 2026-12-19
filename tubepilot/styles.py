"""Editing styles. A channel picks one with `style:` in its profile.

documentary - story-driven explainers: chapter cards, stat/quote/list graphics, slow camera
              pushes, cinematic grade, clean subtitles, music ducking.
punchy      - fast business/marketing style: cuts every ~2 s, jump-zooms, big centred
              word-by-word captions, a flash on new scenes.

Cuts land on natural pauses in the voice; sfx.py decides which moments get a sound.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Style:
    name: str
    shot_seconds: float  # average time per visual
    zoom: float  # slow push-in/out amount per shot (0.06 = 6%)
    jump_zoom: float  # alternate shots are punched in by this much (0 = off)
    grade: str  # FFmpeg colour filter
    vignette: bool
    captions: str  # "lower" (subtitle line) | "center" (big word-by-word)
    caption_words: int
    caption_scale: float  # caption font size as a fraction of frame height
    caption_font: str
    caption_upper: bool
    flash_cuts: bool  # white flash when a new scene starts
    chapter_cards: bool
    sfx_volume: float
    music_duck: bool
    caption_box: bool = False  # a soft dark box behind each caption line (readable on any background)
    caption_karaoke: bool = False  # the whole line shows at once and the word being spoken turns yellow
    pops: bool = True  # numbers and key words pop up on screen when they are said


STYLES = {
    "documentary": Style(
        name="documentary",
        shot_seconds=4.5,
        zoom=0.07,
        jump_zoom=0.0,
        grade="eq=contrast=1.07:saturation=0.9:gamma=0.97:gamma_r=1.03:gamma_b=0.96",  # warm, cinematic
        vignette=True,
        captions="lower",
        caption_words=7,
        caption_scale=0.05,
        caption_font="Poppins SemiBold",
        caption_upper=False,
        flash_cuts=False,
        chapter_cards=True,
        sfx_volume=0.4,
        music_duck=True,
    ),
    "punchy": Style(
        name="punchy",
        shot_seconds=2.2,
        zoom=0.05,
        jump_zoom=0.14,
        grade="eq=contrast=1.12:saturation=1.22",
        vignette=False,
        captions="center",
        caption_words=3,
        caption_scale=0.075,
        caption_font="Anton",
        caption_upper=True,
        flash_cuts=True,
        chapter_cards=False,
        sfx_volume=0.45,
        music_duck=True,
    ),
    # picture-book stories for kids: one painting per scene with a slow, gentle camera, soft fades,
    # read-along captions (the word being read turns yellow), nothing popping up
    "storybook": Style(
        name="storybook",
        shot_seconds=60.0,
        zoom=0.06,
        jump_zoom=0.0,
        grade="eq=saturation=1.06:gamma=1.02",
        vignette=False,
        captions="lower",
        caption_words=7,
        caption_scale=0.052,
        caption_font="Poppins SemiBold",
        caption_upper=False,
        flash_cuts=False,
        chapter_cards=False,
        sfx_volume=0.2,
        music_duck=True,
        caption_box=True,
        caption_karaoke=True,
        pops=False,
    ),
}


def get_style(name: str) -> Style:
    try:
        return STYLES[name.lower()]
    except KeyError as e:
        raise ValueError(f"Unknown style '{name}'. Choose one of: {', '.join(STYLES)}") from e


def for_shorts(style: Style) -> Style:
    """Shorts always use fast pacing and big centred captions."""
    from dataclasses import replace

    return replace(
        style,
        shot_seconds=min(style.shot_seconds, 1.6),
        captions="center",
        caption_words=3,
        caption_scale=0.06,
        caption_font="Anton",
        caption_upper=True,
        chapter_cards=False,
        jump_zoom=style.jump_zoom or 0.1,
    )
