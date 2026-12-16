"""Small FFmpeg helpers shared by the other modules."""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)


class FFmpegError(RuntimeError):
    pass


def require_ffmpeg():
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise FFmpegError(f"{tool} is not installed. Install FFmpeg first (see README).")


def run(args: list[str], cwd: Path | None = None):
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)]
    log.debug("ffmpeg %s", " ".join(map(str, args)))
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if p.returncode != 0:
        raise FFmpegError(f"ffmpeg failed: {p.stderr.strip()[-1500:]}")


def probe_duration(path: Path) -> float:
    p = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        capture_output=True,
        text=True,
    )
    try:
        return float(json.loads(p.stdout)["format"]["duration"])
    except (KeyError, ValueError, json.JSONDecodeError) as e:
        raise FFmpegError(f"cannot read duration of {path}: {p.stderr[-300:]}") from e


def has_video_stream(path: Path) -> bool:
    p = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)],
        capture_output=True,
        text=True,
    )
    return "video" in p.stdout


# Shared encoder settings so segments can be joined without re-encoding.
FPS = 30
VIDEO_ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-r", str(FPS)]


def make_preview(src: Path, dst: Path, height: int = 720) -> Path:
    """A light copy for watching in the browser (about 2 Mbit/s instead of 6-10).
    The full-quality file is still what gets downloaded and published."""
    tmp = dst.with_suffix(".tmp.mp4")
    run([
        "-i", str(src),
        "-vf", f"scale=-2:{height}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "27",
        "-maxrate", "2500k", "-bufsize", "5000k", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(tmp),
    ])
    tmp.replace(dst)
    return dst
