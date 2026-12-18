"""The end of every Short: "Watch the full video".

A video-player card slides up with the long video's thumbnail, title, channel and length; the play button is
tapped, the progress bar starts and the picture leans in, as if the full video is starting. It is rendered
once per Short (HyperFrames; a still card when that is not installed) and joined to the Short's end with a
slide, while the Short's music carries on under it.
"""
from __future__ import annotations

import html
import logging
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from . import motion, sfx
from .config import FONT_DIR
from .media_tools import FPS, VIDEO_ENC, probe_duration, run
from .render import _pick_music

log = logging.getLogger(__name__)

SECONDS = 4.0
XFADE = 0.4  # the outro slides in over the Short's last moment

# what you hear (time, sound, gain): the card arriving, the play button, the tap
EVENTS = [(0.55, "whoosh_soft", 0.5, "peak"), (0.86, "pop", 0.7, "onset"), (1.92, "click", 0.9, "onset")]


def _cover(img: Image.Image, w: int, h: int) -> Image.Image:
    s = max(w / img.width, h / img.height)
    img = img.resize((max(w, round(img.width * s)), max(h, round(img.height * s))), Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def _assets(thumb: Path | None, size, out_dir: Path):
    W, H = size
    if thumb and thumb.exists():
        src = Image.open(thumb).convert("RGB")
    else:
        src = Image.new("RGB", (1280, 720), (24, 26, 32))
    bg = _cover(src, W, H).filter(ImageFilter.GaussianBlur(38))
    ImageEnhance.Brightness(bg).enhance(0.5).save(out_dir / "bg.jpg", quality=88)
    _cover(src, 1280, 720).save(out_dir / "thumb.jpg", quality=92)


def _duration_label(seconds: float) -> str:
    s = max(0, round(seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


CSS = """
@font-face { font-family: "PB"; src: url("assets/Poppins-Bold.ttf"); }
@font-face { font-family: "PS"; src: url("assets/Poppins-SemiBold.ttf"); }
html, body { margin: 0; background: #000; }
#root { position: relative; width: %(w)dpx; height: %(h)dpx; overflow: hidden; background: #0d1016; font-family: "PS"; color: #fff; --u: %(u).2fpx; --acc: %(acc)s; --on: %(on)s; }
.bg { position: absolute; inset: 0; } .bg img { width: 100%%; height: 100%%; display: block; transform-origin: 50%% 40%%; }
.shade { position: absolute; inset: 0; background: linear-gradient(180deg, rgba(0,0,0,.25), rgba(0,0,0,.05) 40%%, rgba(0,0,0,.45)); }
.stage { position: absolute; inset: 0; }
.head { position: absolute; left: 0; right: 0; top: 11%%; text-align: center; }
.kick { font-family: "PB"; font-size: calc(var(--u) * 2.9); letter-spacing: .32em; color: rgba(255,255,255,.75); }
.h1 { font-family: "PB"; font-size: calc(var(--u) * 11.5); line-height: 1.04; margin-top: calc(var(--u) * 2.4); letter-spacing: -.02em; }
.wm { display: inline-block; overflow: hidden; vertical-align: top; padding: .04em .03em .12em; margin: -.04em 0 -.12em; }
.wi { display: inline-block; }
.hl { color: var(--on); background: linear-gradient(var(--acc), var(--acc)) 0 50%% / 0%% 100%% no-repeat; padding: 0 .14em; border-radius: .14em; }
.card { position: absolute; left: 6%%; width: 88%%; top: 33%%; background: #111318; border-radius: calc(var(--u) * 3.6); overflow: hidden;
  box-shadow: 0 calc(var(--u) * 3) calc(var(--u) * 9) rgba(0,0,0,.55), 0 0 0 1px rgba(255,255,255,.08); }
.thumb { position: relative; width: 100%%; aspect-ratio: 16 / 9; overflow: hidden; background: #000; }
.thumb img { width: 100%%; height: 100%%; display: block; object-fit: cover; transform-origin: 50%% 50%%; }
.dur { position: absolute; right: calc(var(--u) * 2.2); bottom: calc(var(--u) * 2.6); font-family: "PB"; font-size: calc(var(--u) * 3);
  background: rgba(0,0,0,.78); padding: calc(var(--u) * .4) calc(var(--u) * 1.2); border-radius: calc(var(--u) * .9); }
.play { position: absolute; left: 50%%; top: 50%%; width: calc(var(--u) * 19); height: calc(var(--u) * 19); margin: calc(var(--u) * -9.5) 0 0 calc(var(--u) * -9.5);
  border-radius: 50%%; background: rgba(12,12,14,.62); box-shadow: 0 0 0 calc(var(--u) * .5) rgba(255,255,255,.85); display: grid; place-items: center; }
.play svg { width: 44%%; height: 44%%; margin-left: 9%%; }
.ripple { position: absolute; left: 50%%; top: 50%%; width: calc(var(--u) * 19); height: calc(var(--u) * 19); margin: calc(var(--u) * -9.5) 0 0 calc(var(--u) * -9.5);
  border-radius: 50%%; background: rgba(255,255,255,.55); opacity: 0; }
.prog { position: absolute; left: 0; right: 0; bottom: 0; height: calc(var(--u) * 1.1); background: rgba(255,255,255,.28); }
.fill { position: absolute; left: 0; top: 0; bottom: 0; width: 100%%; background: var(--acc); transform-origin: 0 50%%; transform: scaleX(0); }
.meta { display: flex; gap: calc(var(--u) * 3); padding: calc(var(--u) * 3.4) calc(var(--u) * 3.6) calc(var(--u) * 3.8); align-items: flex-start; }
.avatar { flex: none; width: calc(var(--u) * 9.5); height: calc(var(--u) * 9.5); border-radius: 50%%; background: var(--acc); color: var(--on);
  display: grid; place-items: center; font-family: "PB"; font-size: calc(var(--u) * 4.6); }
.ttl { font-family: "PB"; font-size: calc(var(--u) * 4.5); line-height: 1.22; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.ch { font-size: calc(var(--u) * 3.2); color: rgba(255,255,255,.62); margin-top: calc(var(--u) * 1); }
.foot { position: absolute; left: 0; right: 0; top: 77%%; text-align: center; font-family: "PB"; font-size: calc(var(--u) * 4.4); }
.foot .pillb { display: inline-flex; align-items: center; gap: calc(var(--u) * 1.8); background: var(--acc); color: var(--on);
  padding: calc(var(--u) * 1.8) calc(var(--u) * 4.4); border-radius: 99px; box-shadow: 0 calc(var(--u) * 1.5) calc(var(--u) * 5) rgba(0,0,0,.4); }
.foot svg { width: calc(var(--u) * 4.2); height: calc(var(--u) * 4.2); }
"""

RUNTIME = r"""
const tl = gsap.timeline({ paused: true });
const q = (s) => document.querySelector(s);
tl.fromTo(q(".bg img"), { scale: 1.14 }, { scale: 1.0, duration: SPEC.d, ease: "none" }, 0);
tl.fromTo(q(".shade"), { opacity: 0 }, { opacity: 1, duration: 0.5 }, 0);
tl.fromTo(q("#kick"), { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 0.5, ease: "power3.out" }, 0.12);
tl.fromTo(document.querySelectorAll(".h1 .wi"), { yPercent: 115 }, { yPercent: 0, duration: 0.7, ease: "power4.out", stagger: 0.09 }, 0.18);
tl.fromTo(q(".hl"), { backgroundSize: "0% 100%" }, { backgroundSize: "100% 100%", duration: 0.45, ease: "power2.out" }, 0.72);
tl.fromTo(q("#card"), { y: 160, opacity: 0, scale: 0.94 }, { y: 0, opacity: 1, scale: 1, duration: 0.75, ease: "back.out(1.4)" }, 0.22);
tl.fromTo(q("#play"), { scale: 0, opacity: 0 }, { scale: 1, opacity: 1, duration: 0.5, ease: "back.out(2.2)" }, 0.84);
tl.to(q("#play"), { scale: 0.86, duration: 0.1, ease: "power2.out" }, 1.84);
tl.fromTo(q("#rip"), { scale: 0.3, opacity: 0.6 }, { scale: 2.6, opacity: 0, duration: 0.7, ease: "power2.out" }, 1.9);
tl.to(q("#play"), { scale: 1.25, opacity: 0, duration: 0.35, ease: "power2.in" }, 2.02);
tl.fromTo(q("#fill"), { scaleX: 0 }, { scaleX: 0.42, duration: SPEC.d - 2.15, ease: "none" }, 2.15);
tl.fromTo(q(".thumb img"), { scale: 1 }, { scale: 1.07, duration: SPEC.d - 2.15, ease: "sine.out" }, 2.15);
tl.fromTo(q("#foot"), { opacity: 0, y: 40 }, { opacity: 1, y: 0, duration: 0.6, ease: "back.out(1.6)" }, 1.15);
tl.to(q("#foot .pillb"), { scale: 1.06, duration: 0.45, ease: "sine.inOut", yoyo: true, repeat: 3 }, 1.9);
tl.set({}, {}, SPEC.d);
window.__timelines = window.__timelines || {};
window.__timelines.main = tl;
"""


def _page(size, title: str, channel: str, duration: str, accent: str) -> str:
    from .animate.premium import _lum, _rgb  # the same colour rules as the films

    W, H = size
    on = "#101217" if _lum(_rgb(accent)) > 0.38 else "#ffffff"
    css = CSS % {"w": W, "h": H, "u": W / 100, "acc": accent, "on": on}
    e = html.escape
    initial = e((channel.strip()[:1] or "T").upper())
    play = '<svg viewBox="0 0 24 24"><path d="M6 4l14 8l-14 8z" fill="#fff"/></svg>'
    arrow = '<svg viewBox="0 0 24 24"><path d="M5 12h14M13 6l6 6l-6 6" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    body = f"""
<div class="clip bg" data-start="0" data-duration="{SECONDS}"><img src="assets/bg.jpg" alt=""></div>
<div class="clip shade" data-start="0" data-duration="{SECONDS}"></div>
<div class="clip stage" data-start="0" data-duration="{SECONDS}">
  <div class="head"><div class="kick" id="kick">FULL VIDEO</div>
    <div class="h1"><span class="wm"><span class="wi">Watch</span></span> <span class="wm"><span class="wi">the</span></span><br>
      <span class="wm"><span class="wi hl">full video</span></span></div></div>
  <div class="card" id="card"><div class="thumb"><img src="assets/thumb.jpg" alt=""><div class="dur">{e(duration)}</div>
      <div class="ripple" id="rip"></div><div class="play" id="play">{play}</div><div class="prog"><div class="fill" id="fill"></div></div></div>
    <div class="meta"><div class="avatar">{initial}</div><div><div class="ttl">{e(title)}</div><div class="ch">{e(channel)} &middot; Full video</div></div></div></div>
  <div class="foot" id="foot"><span class="pillb">On the channel now {arrow}</span></div>
</div>"""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width={W}, height={H}">
<script src="gsap.min.js"></script><style>{css}</style></head>
<body><div id="root" data-composition-id="main" data-start="0" data-duration="{SECONDS}" data-width="{W}" data-height="{H}" data-fps="{FPS}">
{body}
</div><script>const SPEC = {{"d": {SECONDS}}};
{RUNTIME}</script></body></html>"""


def _still(size, title: str, channel: str, duration: str, accent: str, out_dir: Path) -> Path:
    """Without HyperFrames: the same card as one still picture."""
    W, H = size
    u = W / 100
    img = Image.open(out_dir / "bg.jpg").convert("RGB")
    d = ImageDraw.Draw(img)
    big = ImageFont.truetype(str(FONT_DIR / "Poppins-Bold.ttf"), int(u * 11))
    small = ImageFont.truetype(str(FONT_DIR / "Poppins-SemiBold.ttf"), int(u * 4.2))
    d.text((W / 2, H * 0.13), "Watch the", font=big, fill="white", anchor="mm")
    d.text((W / 2, H * 0.2), "full video", font=big, fill=accent, anchor="mm")
    cw = int(W * 0.88)
    th = Image.open(out_dir / "thumb.jpg").resize((cw, cw * 9 // 16), Image.LANCZOS)
    x0, y0 = int(W * 0.06), int(H * 0.33)
    d.rounded_rectangle((x0, y0, x0 + cw, y0 + th.height + int(u * 17)), radius=int(u * 3.6), fill="#111318")
    img.paste(th, (x0, y0))
    d.ellipse((W / 2 - u * 9.5, y0 + th.height / 2 - u * 9.5, W / 2 + u * 9.5, y0 + th.height / 2 + u * 9.5), fill=(20, 20, 22), outline="white", width=int(u * 0.5))
    cx, cy = W / 2 + u * 0.8, y0 + th.height / 2
    d.polygon([(cx - u * 3, cy - u * 4), (cx + u * 4.5, cy), (cx - u * 3, cy + u * 4)], fill="white")
    d.text((x0 + u * 3.6, y0 + th.height + u * 4), title[:48], font=small, fill="white")
    d.text((x0 + u * 3.6, y0 + th.height + u * 10), f"{channel} · {duration}", font=small, fill=(170, 170, 170))
    still = out_dir / "still.png"
    img.save(still)
    return still


def make(thumb: Path | None, title: str, channel: str, video_seconds: float, accent: str, workdir: Path,
         size=(1080, 1920)) -> Path:
    """Render the outro clip (no sound) into workdir. Returns the clip."""
    from .animate import render as anim

    proj = workdir / "outro"
    if proj.exists():
        shutil.rmtree(proj)
    (proj / "assets").mkdir(parents=True)
    _assets(thumb, size, proj / "assets")
    out = workdir / "outro.mp4"
    label = _duration_label(video_seconds)
    if motion.available():
        try:
            for f in ("Poppins-Bold.ttf", "Poppins-SemiBold.ttf"):
                shutil.copy2(FONT_DIR / f, proj / "assets" / f)
            shutil.copy2(motion.MOTION_DIR / "node_modules" / "gsap" / "dist" / "gsap.min.js", proj / "gsap.min.js")
            (proj / "index.html").write_text(_page(size, title, channel, label, accent), encoding="utf-8")
            return anim.render_picture(proj, out)
        except Exception as e:  # noqa: BLE001 - the still card below always works
            log.warning("Animated outro failed (%s); using a still card", e)
    still = _still(size, title, channel, label, accent, proj / "assets")
    run(["-loop", "1", "-t", f"{SECONDS}", "-i", still.resolve(), "-vf", f"fade=t=in:d=0.3,scale={size[0]}:{size[1]}",
         *VIDEO_ENC, out.resolve()])
    return out


def attach(short: Path, clip: Path, out: Path, workdir: Path, music_dir: str = "", music_volume: float = 0.08,
           seed: int = 0, sfx_volume: float = 1.0) -> Path:
    """The Short, then the outro sliding up over its last moment; the Short's music carries on to the end."""
    D = probe_duration(short)
    at = max(0.0, D - XFADE)
    track = np.zeros(int((SECONDS + 0.5) * sfx.SR))
    for t, name, gain, align in EVENTS:
        snd = sfx.sound(name)
        sfx.place(track, snd, t - (sfx.peak_time(snd) if align == "peak" else 0.0), gain)
    fx = sfx.write_wav(track, workdir / "outro_sfx.wav", sfx_volume)
    inputs = ["-i", str(short.resolve()), "-i", str(clip.resolve()), "-i", str(fx.resolve())]
    ms = int(at * 1000)
    af = (f"[0:a]aresample=48000,aformat=channel_layouts=stereo,afade=t=out:st={max(0.0, D - 0.5):.3f}:d=0.5[s];"
          f"[2:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}:all=1[o];")
    music = _pick_music(music_dir, seed)
    if music:
        inputs += ["-stream_loop", "-1", "-i", str(music.resolve())]
        af += (f"[3:a]aresample=48000,aformat=channel_layouts=stereo,atrim=start={at:.3f},asetpts=PTS-STARTPTS,"
               f"volume={music_volume * 2.2:.3f},afade=t=in:d=0.4,afade=t=out:st={SECONDS - 0.9:.2f}:d=0.9,adelay={ms}:all=1[m];"
               "[s][o][m]amix=inputs=3:duration=longest:normalize=0,alimiter=limit=0.95[a]")
    else:
        af += "[s][o]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95[a]"
    vf = (f"[0:v]fps={FPS},format=yuv420p,settb=AVTB,setpts=PTS-STARTPTS[v0];[1:v]fps={FPS},format=yuv420p,settb=AVTB,setpts=PTS-STARTPTS[v1];"
          f"[v0][v1]xfade=transition=slideup:duration={XFADE}:offset={at:.3f}[v]")
    run([*inputs, "-filter_complex", f"{vf};{af}", "-map", "[v]", "-map", "[a]", *VIDEO_ENC, "-c:a", "aac", "-b:a", "192k",
         "-ac", "2", "-t", f"{at + SECONDS:.3f}", "-movflags", "+faststart", out.resolve()], cwd=workdir)
    return out
