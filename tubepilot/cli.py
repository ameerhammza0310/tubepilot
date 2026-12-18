"""Command line: `python -m tubepilot make "topic"` and `python -m tubepilot doctor`."""
from __future__ import annotations

import argparse
import logging
import shutil
import sys
from pathlib import Path

from .config import (
    OWNER, Channel, Settings, account_exists, list_accounts, migrate_legacy_layout, read_account, write_account,
)


def _channel(aid: str, ref: str | None) -> Channel:
    """A channel id (as shown in the dashboard) or a path to a YAML file. Default: the first channel."""
    from . import store

    if ref and (ref.endswith((".yaml", ".yml")) or "/" in ref):
        return Channel.load(ref)
    if ref:
        return store.get_channel(aid, ref)
    chans = store.list_channels(aid)
    return chans[0] if chans else Channel()


def cmd_make(a):
    from .pipeline import Project, new_project, run_project

    migrate_legacy_layout()
    s = Settings.load(a.account)
    ch = _channel(a.account, a.channel)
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


def cmd_doctor(a):
    migrate_legacy_layout()
    s = Settings.load(a.account)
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
    from . import motion

    print(ok(motion.available()), f"HyperFrames motion graphics: {motion.status()}")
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


def cmd_password(a):
    """Reset an account's password from the server's terminal (for when it is forgotten)."""
    import getpass

    from .server import _hash_pw

    migrate_legacy_layout()
    pw = getpass.getpass(f"New password for account '{a.account}': ")
    if len(pw) < 8 or pw != getpass.getpass("Repeat it: "):
        sys.exit("Passwords must match and be at least 8 characters.")
    acc = read_account(a.account)
    acc.update({"password_hash": _hash_pw(pw), "session_gen": acc.get("session_gen", 0) + 1})
    acc.setdefault("name", a.account)
    write_account(a.account, acc)
    print("Password changed. Every device has been logged out.")


def cmd_accounts(a):
    """List accounts, or create one (for selling access later)."""
    migrate_legacy_layout()
    if a.create:
        if account_exists(a.create):
            sys.exit("That account already exists.")
        write_account(a.create, {"name": a.name or a.create, "session_gen": 0})
        print(f"Created account '{a.create}'. Set its password with: python -m tubepilot password --account {a.create}")
        return
    for aid in list_accounts():
        acc = read_account(aid)
        print(f"{aid:20} {acc.get('name', ''):30} {'password set' if acc.get('password_hash') else 'NO PASSWORD'}")


def cmd_serve(a):
    import uvicorn

    print(f"TubePilot dashboard on http://{a.host}:{a.port}  (Ctrl+C to stop)")
    uvicorn.run("tubepilot.server:app", host=a.host, port=a.port, proxy_headers=True, forwarded_allow_ips="127.0.0.1", log_level="warning")


def cmd_motion_test(a):
    """Render a 2-second test graphic with HyperFrames and lay it over a test picture."""
    import tempfile
    from pathlib import Path

    from . import motion
    from .media_tools import run

    if not motion.available():
        print("Motion graphics not available:", motion.status())
        raise SystemExit(1)
    wd = Path(tempfile.mkdtemp(prefix="tp-motion-"))
    ov = motion.render_overlay([motion.Moment("stat", 0.0, 2.0, {"value": "73%", "label": "motion test"})], (1280, 720), "#FFD400", wd)
    if not ov:
        print("Motion graphics test FAILED (see the messages above). Videos will use the built-in graphics.")
        raise SystemExit(1)
    run(["-f", "lavfi", "-i", "color=c=0x334455:s=1280x720:d=2:r=30", "-c:v", "libvpx-vp9", "-i", ov.path,
         "-filter_complex", f"[1:v]setpts='{ov.setpts}'[o];[0:v][o]overlay=eof_action=pass", "-frames:v", "40", wd / "check.mp4"])
    print("Motion graphics OK: HyperFrames rendered and overlaid a test graphic.")
    # TubePilot 2.0 looks: a 3-second whiteboard page and a 3-second premium motion shot
    from .animate import render as anim
    from .animate.timeline import Clock, Shot

    tests = {
        "whiteboard": Shot(0, "person", {"shape": "person", "mood": "happy", "say": "TubePilot 2.0", "bubble": "say"}, 0.0, 3.0, [0.4, 1.6]),
        "motion": Shot(0, "number", {"shape": "number", "value": "73%", "label": "motion test", "icon": "chart-bar", "at": ""}, 0.0, 3.0, [0.45]),
    }
    ok = True
    for look, shot in tests.items():
        try:
            anim.write_project(look, Clock(3.0, [shot], [0.0], [0.0], []), (1280, 720), "#FFD400", wd / f"film_{look}")
            anim.render_picture(wd / f"film_{look}", wd / f"{look}.mp4", draft=True)
            print(f"{look.capitalize()} look OK.")
        except Exception as e:  # noqa: BLE001
            ok = False
            print(f"{look.capitalize()} look FAILED: {e}")
    shutil.rmtree(wd, ignore_errors=True)
    if not ok:
        raise SystemExit(1)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tubepilot", description="Free YouTube automation engine")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--account", default=OWNER, help="which account (default: owner)")
    # --account also works after the command (tubepilot password --account x)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--account", default=argparse.SUPPRESS, help="which account (default: owner)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make", parents=[common], help="make a video (+ thumbnail + Shorts) from a topic")
    m.add_argument("topic", nargs="?")
    m.add_argument("--channel", help="channel id or YAML file (default: your first channel)")
    m.add_argument("--no-shorts", action="store_true")
    m.add_argument("--voice", choices=["ai", "human"], help="override the channel's voice mode for this video")
    m.add_argument("--resume", help="continue an unfinished project folder")
    m.set_defaults(fn=cmd_make)
    sub.add_parser("doctor", parents=[common], help="check what is installed and configured").set_defaults(fn=cmd_doctor)
    sub.add_parser("motion-test", parents=[common], help="check that HyperFrames motion graphics render").set_defaults(fn=cmd_motion_test)
    sub.add_parser("password", parents=[common], help="reset an account's password").set_defaults(fn=cmd_password)
    ac = sub.add_parser("accounts", parents=[common], help="list accounts or create one")
    ac.add_argument("--create", metavar="ID", help="new account id (lowercase letters, numbers, dashes)")
    ac.add_argument("--name", help="display name for the new account")
    ac.set_defaults(fn=cmd_accounts)
    sv = sub.add_parser("serve", parents=[common], help="run the dashboard + background renderer")
    sv.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to allow other devices")
    sv.add_argument("--port", type=int, default=8000)
    sv.set_defaults(fn=cmd_serve)
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    a.fn(a)


if __name__ == "__main__":
    main()
