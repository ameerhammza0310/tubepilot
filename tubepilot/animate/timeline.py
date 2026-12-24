"""Puts the storyboard on the clock: when each shot starts and ends, and the exact moment each part of
it appears (the moment the voice says it)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

FPS = 30
SCENE_PAUSE = 0.35  # breathing room after each scene (same as the footage editor)
CHAPTER_LEAD = 1.9  # silent seconds for a chapter title before the scene's voice
MIN_SHOT = 2.6  # a shot shorter than this is merged into the one before


def frame(t: float) -> float:
    return round(t * FPS) / FPS


@dataclass
class Shot:
    scene: int
    shape: str
    data: dict
    start: float
    end: float
    times: list[float] = field(default_factory=list)  # when each part lands, in reading order
    words: list = field(default_factory=list)  # the voice's words in this shot (absolute times)


@dataclass
class Clock:
    duration: float
    shots: list[Shot]
    scene_starts: list[float]  # where each scene's picture starts (chapter title included)
    speech_starts: list[float]  # where each scene's voice starts
    chapters: list[tuple[float, str]]


def _norm(w: str) -> str:
    return re.sub(r"[^a-z0-9$%€£]", "", w.lower())


def find_words(phrase: str, words) -> int:
    """Index of the word where `phrase` starts in the narration, or -1."""
    want = [_norm(w) for w in (phrase or "").split()]
    want = [w for w in want if w]
    if not want:
        return -1
    have = [_norm(w.text) for w in words]
    n = len(want)
    for i in range(len(have) - n + 1):  # exact run
        if have[i : i + n] == want:
            return i
    best, best_score = -1, 0.0
    for i in range(len(have)):  # best partial run (TTS may split "$31" or drop a comma)
        score = 0.0
        for k, w in enumerate(want):
            if i + k < len(have) and (have[i + k] == w or (len(w) > 3 and (have[i + k].startswith(w[:4]) or w.startswith(have[i + k][:4]) and len(have[i + k]) > 3))):
                score += 1
        if score > best_score:
            best, best_score = i, score
    return best if best_score >= max(1, n * 0.5) else -1


def _parts(shot: dict) -> list[str]:
    """The anchor phrase of every part of a shot, in reading order."""
    s = shot["shape"]
    if s in ("icons", "flow", "circuit", "timeline", "bars", "cycle", "mindmap"):
        return [i.get("at", "") for i in shot["items"]]
    if s in ("compare", "split"):
        return [shot["left"].get("at", ""), shot["right"].get("at", "")]
    if s == "myth":
        return [shot.get("at_wrong", ""), shot.get("at_right", "")]
    if s in ("number", "trend", "multiply", "donut", "waffle"):
        return [shot.get("at", "")]
    if s == "transfer":
        return [shot["a"].get("at", ""), shot["b"].get("at", ""), shot.get("at", "")]
    if s in ("checklist", "map"):
        return [i.get("at", "") for i in shot["items"]]
    if s == "person":
        return [shot.get("at", ""), shot.get("say_at", "")] if shot.get("say") else [shot.get("at", "")]
    if s in ("kinetic", "focus"):
        return [shot.get("at") or " ".join(shot.get("text", "").split()[:2])]
    return [""]  # title, quote: one beat when the shot starts


def build(scenes, boards, chapter_cards: bool = True, min_shot: float = MIN_SHOT) -> Clock:
    """scenes: objects with .audio_seconds, .words (scene-relative), .chapter. min_shot: the shortest a shot
    may be (dense motion films cut on every sentence)."""
    shots: list[Shot] = []
    scene_starts, speech_starts, chapters = [], [], []
    t = 0.0
    for si, (sc, board) in enumerate(zip(scenes, boards)):
        lead = CHAPTER_LEAD if (sc.chapter and chapter_cards and si > 0) else 0.0
        start, speech = frame(t), frame(t + lead)
        end = frame(t + lead + sc.audio_seconds + SCENE_PAUSE)
        scene_starts.append(start)
        speech_starts.append(speech)
        if sc.chapter:
            chapters.append((start, sc.chapter))
        words = sc.words
        # where each shot starts
        starts = []
        for k, sh in enumerate(board):
            if k == 0:
                starts.append(start)
                continue
            if k == 1 and lead and board[0]["shape"] == "title" and not sh.get("from"):
                starts.append(speech)  # the chapter title holds the silent lead, then the story begins
                continue
            if k == 1 and board[0].get("hook") and not sh.get("from"):
                starts.append(frame(start + HOOK_SECONDS))  # a Short's hook: long enough to read, then the story
                continue
            i = find_words(sh.get("from", ""), words)
            if i < 0:  # not found: share the scene's speech evenly between the remaining shots
                rest = len(board) - k
                prev = starts[-1]
                starts.append(frame(prev + max(min_shot, (end - prev) / (rest + 1))))
            else:
                starts.append(frame(speech + max(0.0, words[i].start - 0.12)))
        # keep the order and a minimum length
        fixed: list[tuple[float, dict]] = []
        for st, sh in zip(starts, board):
            st = max(st, fixed[-1][0] + (HOOK_SECONDS if fixed[-1][1].get("hook") else min_shot)) if fixed else st
            if st > end - min_shot and fixed:
                continue  # no room left for it in this scene
            fixed.append((frame(st), sh))
        for k, (st, sh) in enumerate(fixed):
            en = fixed[k + 1][0] if k + 1 < len(fixed) else end
            in_shot = [w for w in words if st <= speech + w.start < en]
            # after a Short's hook, the words said under the hook still bring their parts (as soon as it goes)
            after_hook = k == 1 and fixed[0][1].get("hook")
            named = [w for w in words if speech + w.start < en] if after_hook else in_shot
            times = []
            anchors = _parts(sh)
            for p in anchors:
                i = find_words(p, named)
                times.append(frame(max(speech + named[i].start, st + 0.2 if after_hook else 0.0)) if i >= 0 else None)
            if sh.get("hook"):  # on screen from the first frame
                times = _fill([frame(st + 0.05)] + times[1:], st, en, first_gap=0.05)
            else:
                times = _fill(times, st, en, early=not shots, first_gap=0.2 if after_hook else 0.45)
            abs_words = [type(w)(w.text, speech + w.start, speech + w.end) for w in in_shot]
            shots.append(Shot(si, sh["shape"], sh, st, en, times, abs_words))
        t = end
    _hold(shots)
    return Clock(frame(t), shots, scene_starts, speech_starts, chapters)


LEAD_IN = 0.75  # a new shot opens this long before its first part lands
HOOK_SECONDS = 1.4  # a Short's hook stays this long on screen before the story's pictures


def _hold(shots: list[Shot]) -> None:
    """The picture on screen stays until just before the next shot has something to show, so the
    screen never sits empty while the voice is still getting to the next idea."""
    for k in range(1, len(shots)):
        sh, prev = shots[k], shots[k - 1]
        if sh.shape == "title" or not sh.times:
            continue  # a chapter title owns its silent lead
        st = frame(sh.times[0] - LEAD_IN)
        if st - sh.start > 0.25:
            prev.end = sh.start = st


def _fill(times: list, st: float, en: float, early: bool = False, first_gap: float = 0.45) -> list[float]:
    """Parts the voice did not name appear evenly; everything keeps its order and some air."""
    first = st + first_gap
    n = len(times)
    if early and times and times[0] is not None and times[0] - st > 2.2:
        times = [st + 1.0] + times[1:]  # the film's first picture never waits long (later shots: see _hold)
    span_end = max(first, en - 1.4)
    out = []
    for k, x in enumerate(times):
        if x is None:
            x = first + (span_end - first) * (k / max(1, n - 1)) * (0.75 if n > 1 else 0)
        x = max(x, first, (out[-1] + 0.4) if out else first)
        out.append(frame(min(x, en - 0.5)))
    return out
