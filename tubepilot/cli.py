"""Command line: `python -m tubepilot make "topic"` and `python -m tubepilot doctor`."""
from __future__ import annotations

import argparse
import logging
import shutil
import sys
from pathlib import Path

from .config import ROOT, Channel, Settings


def _channel(path: str | None) -> Channel:
    if path:
        return Channel.load(path)
    found = sorted((ROOT / "channels").glob("*.yaml"))
    if not found:
        return Channel()
    return Channel.load(found[0])


def cmd_make(a):
    from .pipeline import Project, new_project, run_project

    s = Settings.load()
    ch = _channel(a.channel)
    if a.resume:
        p = Project(Path(a.resume))
    else:
        if not a.topic:
            sys.exit("Give a topic, e.g.: python -m tubepilot make \"Why the dollar rules the world\"")
        p = new_project(s, ch, a.topic, a.voice)
    run_project(p, s, ch, make_shorts=not a.no_shorts)
    if p.data.get("status") == "needs_voice":
        print(f"\nScript ready. Record your voice-over, then resume:\n  teleprompter: {p.dir / 'teleprompter.txt'}"
              f"\n  put recordings in: {p.dir / 'voice_in'}\n  then run: python -m tubepilot make --resume {p.dir}")
        return
    print(f"\nDone. Files are in: {p.dir}")
    for k, v in p.data["outputs"].items():
        print(f"  {k}: {v}")


def cmd_doctor(_a):
    s = Settings.load()
    ok = lambda b: "OK " if b else "-- "  # noqa: E731
    print("TubePilot check\n")
    print(ok(shutil.which("ffmpeg")), "FFmpeg installed")
    try:
        import edge_tts  # noqa: F401

        print(ok(True), "edge-tts voice engine installed")
    except ImportError:
        print(ok(False), "edge-tts missing (pip install -r requirements.txt)")
    print(ok(shutil.which("espeak-ng")), "espeak-ng offline backup voice (optional)")
    from .human_voice import whisper_available

    print(ok(whisper_available()), "faster-whisper for your own voice-overs (optional)")
    print(ok(s.gemini_api_key), "GEMINI_API_KEY (free AI writer)")
    print(ok(s.groq_api_key), "GROQ_API_KEY (free backup AI, optional)")
    print(ok(s.pexels_api_key), "PEXELS_API_KEY (free stock footage)")
    print(ok(s.pixabay_api_key), "PIXABAY_API_KEY (free stock footage, optional)")
    print(ok(s.youtube_api_key), "YOUTUBE_API_KEY (research, phase 3)")
    if s.gemini_api_key or s.groq_api_key:
        from .llm import get_llm

        try:
            llm = get_llm(s)
            print("\nAI test:", llm.complete("Reply with exactly: ready").strip()[:40], f"({llm.name})")
        except Exception as e:  # noqa: BLE001
            print("\nAI test failed:", e)
    print(f"\nData folder: {s.data_dir}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tubepilot", description="Free YouTube automation engine")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make", help="make a video (+ thumbnail + Shorts) from a topic")
    m.add_argument("topic", nargs="?")
    m.add_argument("--channel", help="channel profile YAML (default: first file in channels/)")
    m.add_argument("--no-shorts", action="store_true")
    m.add_argument("--voice", choices=["ai", "human"], help="override the channel's voice mode for this video")
    m.add_argument("--resume", help="continue an unfinished project folder")
    m.set_defaults(fn=cmd_make)
    sub.add_parser("doctor", help="check what is installed and configured").set_defaults(fn=cmd_doctor)
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    a.fn(a)


if __name__ == "__main__":
    main()
