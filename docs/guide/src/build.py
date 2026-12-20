"""Builds docs/guide/setup-guide.html: the by Nuria setup guide (visual-first, Night style, A4 pages)."""
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
SITE = "https://ameer-studio.duckdns.org"
HOST = "ameer-studio.duckdns.org"

I = {
    "home": '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
    "idea": '<path d="M9 18h6M10 22h4M12 2a7 7 0 0 0-4 12.7c.6.5 1 1.3 1 2.1V17h6v-.2c0-.8.4-1.6 1-2.1A7 7 0 0 0 12 2z"/>',
    "review": '<rect x="3" y="4" width="18" height="14" rx="2"/><path d="m10 8.5 5 2.5-5 2.5z"/><path d="M8 21h8"/>',
    "channels": '<path d="m12 2 9 5-9 5-9-5z"/><path d="m3 12 9 5 9-5"/><path d="m3 17 9 5 9-5"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M2 12h3M19 12h3M4.9 19.1 7 17M17 7l2.1-2.1"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "mic": '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0 0 14 0M12 17v5"/>',
    "spark": '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.8 2.8M15.6 15.6l2.8 2.8M5.6 18.4l2.8-2.8M15.6 8.4l2.8-2.8"/>',
    "arrow": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "x": '<path d="M18 6 6 18M6 6l12 12"/>',
    "bot": '<rect x="4" y="8" width="16" height="12" rx="3"/><path d="M12 4v4M9 13h.01M15 13h.01"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    "film": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M7 3v18M17 3v18M3 7.5h4M3 12h18M3 16.5h4M17 7.5h4M17 16.5h4"/>',
    "play": '<path d="M8 5v14l11-7z"/>',
    "send": '<path d="M22 2 11 13M22 2l-7 20-4-9-9-4z"/>',
    "link": '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "copy": '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>',
    "yt": '<rect x="2.5" y="5" width="19" height="14" rx="4"/><path d="m10 9 5 3-5 3z"/>',
    "chart": '<path d="M3 3v18h18"/><path d="m7 15 4-4 3 3 6-7"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "moon": '<path d="M20.5 14.2A8.5 8.5 0 0 1 9.8 3.5a8.5 8.5 0 1 0 10.7 10.7z"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "key": '<circle cx="7.5" cy="15.5" r="4.5"/><path d="m10.7 12.3 9.3-9.3M17 6l3 3M14.5 8.5l2.5 2.5"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "lock": '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "phone": '<rect x="6" y="2" width="12" height="20" rx="3"/><path d="M11 18h2"/>',
    "shield": '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    "cal": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "alert": '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h.01"/>',
    "term": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m7 9 3 3-3 3M13 15h4"/>',
    "cloud": '<path d="M7 18a5 5 0 1 1 1-9.9A6 6 0 0 1 19.5 10 4 4 0 0 1 18 18z"/>',
    "type": '<path d="M4 7V4h16v3M9 20h6M12 4v16"/>',
    "image": '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-5-5L5 21"/>',
    "wand": '<path d="m4 20 11-11"/><path d="m13 7 4 4"/><path d="M18 3v3M16.5 4.5h3M20 9v2M19 10h2M10 2v2M9 3h2"/>',
    "quiz": '<circle cx="12" cy="12" r="9.5"/><path d="M9.3 9.2a2.8 2.8 0 0 1 5.4 1c0 1.9-2.7 2.4-2.7 4"/><path d="M12 17.4h.01"/>',
    "book": '<path d="M12 6.5C10 5 7 4.5 3.5 5v13.5C7 18 10 18.5 12 20c2-1.5 5-2 8.5-1.5V5C17 4.5 14 5 12 6.5z"/><path d="M12 6.5V20"/>',
    "lang": '<path d="M4 5h8M8 3v2M5 9c1.5 3 4 5 7 6M11 5c-1 4-3.5 7.5-7 9.5"/><path d="m13 21 4-9 4 9M14.5 18h5"/>',
    "volume": '<path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 6a8.5 8.5 0 0 1 0 12"/>',
    "kbd": '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
    "refresh": '<path d="M21 12a9 9 0 1 1-2.6-6.4L21 8M21 3v5h-5"/>',
    "edit": '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    "list": '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
    "scissors": '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 8.1 15.9M14.5 14.5 20 20M8.1 8.1 12 12"/>',
    "brain": '<path d="M9 4a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 3 3h0a3 3 0 0 0 3-3V7a3 3 0 0 0-3-3z"/><path d="M15 4a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-3 3h0a3 3 0 0 1-3-3"/>',
    "server": '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>',
}


def ic(n, cls="ic"):
    return f'<svg class="{cls}" viewBox="0 0 24 24" aria-hidden="true">{I[n]}</svg>'


LOGO = ('<svg class="mark" viewBox="0 0 64 64" aria-hidden="true"><rect x=".75" y=".75" width="62.5" height="62.5" rx="15" '
        'fill="#1b1916" stroke="rgba(255,244,228,.16)" stroke-width="1.5"/><path d="M18 44.5V19.5L38 44.5V19.5" fill="none" '
        'stroke="#f3efe8" stroke-width="4.6" stroke-linecap="round" stroke-linejoin="round"/><circle cx="45.1" cy="40.6" r="3.6" fill="#e3b55b"/></svg>')
BRAND = f'<span class="brand">{LOGO}<i>by</i><b>Nuria</b></span>'


def shot(src, pins=(), cls="", style="", alt=""):
    ps = "".join(f'<span class="pin" style="left:{x}%;top:{y}%">{n}</span>' for n, x, y in pins)
    return f'<figure class="shot {cls}" style="{style}"><img src="img/{src}" alt="{alt}">{ps}</figure>'


def legend(items, cols=2, start=1, cls=""):
    out = "".join(f'<div class="li"><span class="n">{i}</span><div><b>{t}</b><span>{d}</span></div></div>'
                  for i, (t, d) in enumerate(items, start))
    return f'<div class="legend c{cols} {cls}">{out}</div>'


def chip(text, icon_name=None, cls=""):
    return f'<span class="chip {cls}">{ic(icon_name) if icon_name else ""}{text}</span>'


def where(*parts):
    return '<div class="where">' + "".join(parts) + "</div>"


STOPS = ["Account", "Keys", "Channel", "Google app", "Connect", "Go live"]


def foot(stop=0, label=""):
    trail = ""
    if stop:
        trail = '<span class="trail">' + "".join(
            f'<i class="{"on" if i == stop else ("done" if i < stop else "")}">{i}</i>' for i in range(1, 7)) + "</span>"
    return f'<footer class="foot"><span>by Nuria · {label or "Setup guide"}</span>{trail}<span class="pn"></span></footer>'


def stop_head(n, mins, title, lead):
    return f'''<header class="ph">
  <div class="stopno"><small>Stop</small>{n}</div>
  <div class="ph-t"><div class="kicker">Stop {n} · {mins}</div><h1>{title}</h1><p class="lead">{lead}</p></div>
</header>'''


def head(kicker, title, lead=""):
    return f'<header class="hd"><div class="kicker">{kicker}</div><h1>{title}</h1>{f"<p class=lead>{lead}</p>" if lead else ""}</header>'


def page(body, stop=0, label="", cls=""):
    return f'<section class="page {cls}">{body}{foot(stop, label)}</section>'


def win(url, body, cls=""):
    """A plain browser-window mock (light content) for Google screens. No logos."""
    return (f'<div class="win {cls}"><div class="win-bar"><i></i><i></i><i></i><span>{url}</span></div>'
            f'<div class="win-body">{body}</div></div>')


pages = []

# ------------------------------------------------------------------ 1 cover
pages.append(f'''<section class="page cover">
  <div class="cv-top">{BRAND}<span class="mono dim">Setup guide · December 2026</span></div>
  <div class="cv-title">
    <div class="kicker">Your AI YouTube studio</div>
    <h1 class="xl">From zero<br>to <em>autopilot.</em></h1>
    <p class="lead">Ideas, scripts, voice, editing, thumbnails, Shorts and posting, done for you. Set it up once; it runs every day.</p>
  </div>
  <div class="cv-meta">
    <div><b>6</b><span>setup stops</span></div>
    <div><b>~60<small>min</small></b><span>one time only</span></div>
    <div><b>0<small>cost</small></b><span>every key is free</span></div>
    <div><b>3</b><span>languages</span></div>
  </div>
  <div class="cv-art">
    <img class="cv-desk" src="img/studio.jpg" alt="">
    <div class="cv-phone"><img src="img/phone.jpg" alt=""></div>
  </div>
</section>''')

# ------------------------------------------------------------------ 2 roadmap
route = [
    ("user", "Get your account", "A name and password from the owner", "2 min"),
    ("key", "Collect free keys", "Gemini writes, Pixabay brings footage", "10 min"),
    ("channels", "Create your channel", "Topic, language, voice and look", "5 min"),
    ("globe", "Build your Google app", "Your own free key to YouTube", "20 min"),
    ("link", "Connect YouTube", "One click, pick your channel", "3 min"),
    ("spark", "Go live", "Verify, test once, switch on Autopilot", "10 min"),
]
rows = "".join(f'''<div class="rt"><span class="rt-dot">{i}</span><div class="rt-card"><span class="rt-ic">{ic(icn)}</span>
  <div class="rt-txt"><b>{t}</b><span>{d}</span></div><span class="chip">{ic("clock")}{m}</span></div></div>'''
               for i, (icn, t, d, m) in enumerate(route, 1))
flow = [("idea", "Idea"), ("edit", "Script"), ("volume", "Voice"), ("film", "Edit"), ("image", "Thumbnail"), ("scissors", "Shorts"), ("send", "Post")]
flow_html = "".join(f'<div class="fl"><span class="fl-ic">{ic(n)}</span><span>{t}</span></div>' for n, t in flow)
need = [("kbd", "A computer", "Chrome works best for setup"), ("yt", "Your YouTube channel", "the one Nuria will post to"),
        ("globe", "A Google account", "any, for the free Google app"), ("phone", "Your phone", "to verify the channel once")]
need_html = "".join(f'<div class="nd"><span class="nd-ic">{ic(n)}</span><b>{t}</b><span>{d}</span></div>' for n, t, d in need)
pages.append(page(f'''{head("The route", "Six stops. About an hour.", "Do them once, in order. After that Nuria works by itself, every day.")}
<div class="route">{rows}</div>
<div class="sub-k">Then, every day, by itself</div>
<div class="flow">{flow_html}</div>
<div class="sub-k">What it makes for you</div>
<div class="makes">
  <div><img src="img/thumb1.jpg" alt=""><b>Long videos</b><span>Stock footage, motion graphics or whiteboard, with captions, music and sound.</span></div>
  <div><img src="img/thumb3.jpg" alt=""><b>Shorts</b><span>Vertical clips cut from each video, plus new ones of their own.</span></div>
  <div><img src="img/thumb2.jpg" alt=""><b>Thumbnails</b><span>An AI-painted picture with your words in your style.</span></div>
</div>
<div class="sub-k">Before you start</div>
<div class="need">{need_html}</div>''', label="Roadmap"))

# ------------------------------------------------------------------ 3 meet your studio
studio_pins = [(1, 16.8, 8.0), (2, 17.0, 18.0), (3, 33.0, 2.4), (4, 77.8, 2.4), (5, 97.7, 2.4), (6, 20.6, 25.1),
               (7, 54.2, 42.4), (8, 95.3, 42.4), (9, 79.5, 58.2), (10, 89.5, 92.8)]
pages.append(page(f'''{head("Your studio", "Everything on one screen.", "This is the Studio, where you land after logging in. The numbers show what each part does.")}
{shot("studio.jpg", studio_pins, "big")}
{legend([
    ("New video", "Start a video from any page. Key: <kbd>N</kbd>"),
    ("Workspace", "Studio, Ideas, Videos, Analytics, Channels, Settings"),
    ("Channel switcher", "Pick which channel you are working on"),
    ("Search", "<kbd>Ctrl</kbd> <kbd>K</kbd>: jump to any page, video or action"),
    ("Night / Day", "Switch the look. It remembers your choice"),
    ("Topic", "Type what the video is about"),
    ("Look", "Auto, stock footage, motion graphics or whiteboard"),
    ("Make video", "Nuria writes, voices and edits it"),
    ("Autopilot", "Off, Review first or Full auto"),
    ("Ask Nuria", "Say what to fix, in plain words"),
], cols=2)}
<div class="sub-k">Good to know</div>
<div class="know">
  <div>{ic("shield")}<b>Nothing goes public by surprise</b><span>In Review first, every video waits for your Approve.</span></div>
  <div>{ic("server")}<b>Close the browser any time</b><span>Videos are made on the server, not on your computer.</span></div>
  <div>{ic("channels")}<b>One studio, many channels</b><span>Switch channel at the top. Each has its own plan.</span></div>
</div>''', label="Your studio"))

# ------------------------------------------------------------------ 4 stop 1
pages.append(page(f'''{stop_head(1, "2 minutes", "Get your account", "Nuria is private: there is no public sign-up. The owner makes your account and gives you its name and a first password.")}
<div class="two">
  {shot("login.jpg", [(1, 77.7, 47), (2, 77.7, 61.3), (3, 77.7, 76.3)], "w-login")}
  <div class="steps">
    <div class="st"><span class="sn">1</span><div><b>Open Nuria</b><span class="mono-s">{SITE}</span><span>Chrome on a computer is easiest.</span></div></div>
    <div class="st"><span class="sn">2</span><div><b>Sign in to a different account</b><span>Click it under the password. The Account box appears.</span></div></div>
    <div class="st"><span class="sn">3</span><div><b>Type your account and password</b><span>Exactly as the owner gave them, then <em>Log in</em>.</span></div></div>
    <div class="st"><span class="sn">4</span><div><b>Change your password</b><span>Settings → Change password. At least 8 characters.</span></div></div>
  </div>
</div>
<div class="two t-acc">
  <div class="msg"><small>From the owner, for example</small><div class="bubble"><p>Your Nuria account is ready.</p><p><span>Address</span>{HOST}</p><p><span>Account</span>sara</p><p><span>Password</span>••••••••</p></div></div>
  <div><div class="note" style="margin-top:0">{ic("lock")}<div><b>Your space is yours alone.</b> Your channels, videos, ideas and keys are separate from every other account. Nobody else sees them.</div></div>
  <div class="note">{ic("key")}<div><b>Forgot your password?</b> Ask the owner to set a new one with the second command below.</div></div></div>
</div>
<div class="sub-k">Step 4 · Settings → Change password</div>
{shot("password.jpg", [(1, 21.5, 34.4), (2, 66.3, 34.4), (3, 26, 79)], "flat")}
<div class="term"><div class="term-bar"><i></i><i></i><i></i><span>For the owner · making an account for a friend</span></div>
<pre><span class="c"># connect to the server, then:</span>
sudo tubepilot accounts --create their-name --name "Their Name"
sudo tubepilot password --account their-name   <span class="c"># asks for their first password</span></pre></div>''', stop=1, label="Account"))

# ------------------------------------------------------------------ 5 stop 2 keys
keys = [
    ("G", "#7fadef", "Gemini", True, "Writes ideas, scripts and titles", "aistudio.google.com/apikey", "Create API key"),
    ("P", "#63c895", "Pixabay", True, "Free stock video for every scene", "pixabay.com/api/docs", "sign up, the key is on that page"),
    ("P", "#a7a29a", "Pexels", False, "More footage, fewer repeats", "pexels.com/api", "Your API key"),
    ("Q", "#f2846c", "Groq", False, "Backup writer when Gemini is busy", "console.groq.com/keys", "Create API key"),
    ("Y", "#e9c277", "YouTube Data API", False, "Faster niche research", "Google Cloud → Credentials", "API key (made in Stop 4)"),
    ("C", "#f0a35a", "Cloudflare", False, "AI pictures for thumbnails", "dash.cloudflare.com", "Account ID + Workers AI token"),
]
kc = "".join(f'''<div class="kc{" req" if need else ""}"><div class="kc-top"><span class="kc-l" style="--c:{c}">{l}</span><b>{n}</b>
  {chip("Needed", None, "gold") if need else chip("Optional")}</div><p>{d}</p><div class="kc-w"><span class="mono-s">{u}</span><span>{h}</span></div></div>'''
             for l, c, n, need, d, u, h in keys)
pages.append(page(f'''{stop_head(2, "10 minutes", "Collect your free keys", "A key is a long code that lets Nuria use a free service for you. Copy it from the website, paste it into Nuria. None of them costs money.")}
<div class="keys">{kc}</div>
<div class="two t-keys">
  {shot("keys.jpg", [(1, 96, 17.6), (2, 20, 22.5), (3, 3.6, 94.3), (4, 33.6, 94.3)], "w-keys")}
  <div>
    <div class="sub-k" style="margin-top:0">Settings → Free API keys</div>
    {legend([("Paste the key", "into its box"), ("No key yet?", "this link opens the right page"), ("Save keys", "a saved key shows its last 4 characters"), ("Test AI", "says OK when the writer works")], cols=1)}
    <div class="callout ok">{ic("check")}<div><b>Minimum to start:</b> Gemini + Pixabay. Add the rest whenever you like.</div></div>
    <div class="callout warn">{ic("alert")}<div>Never paste keys into a chat or email. If Chrome fills a box by itself, clear it before saving.</div></div>
  </div>
</div>''', stop=2, label="Keys"))

# ------------------------------------------------------------------ 6 stop 3 channel
ch_pins = [(1, 20.6, 32.0), (2, 20.6, 53.9), (3, 57.9, 58.6), (4, 20.6, 63.6), (5, 57.9, 63.6), (6, 20.6, 76.0), (7, 20.6, 85.5)]
more = [("edit", "Tone and rules"), ("film", "Look and editing"), ("volume", "Voice and speed"), ("image", "Thumbnail style"), ("cal", "Posting plan"), ("spark", "Autopilot")]
more_html = "".join(f'<div class="mt">{ic(n)}<span>{t}</span></div>' for n, t in more)
pages.append(page(f'''{stop_head(3, "5 minutes", "Create your channel", "A channel tells Nuria what your YouTube channel is about, and how its videos should look and sound.")}
{where(chip("Channels → New channel", "channels", "gold"), chip("Change anything later", "refresh"))}
{shot("channel.jpg", ch_pins, "big")}
{legend([
    ("Channel type", "Normal, quiz or kids stories (next page)"),
    ("What it posts", "Long videos + Shorts, or Shorts only"),
    ("Made for kids", "Tick it for a children's channel"),
    ("Channel name", "Like your YouTube channel"),
    ("Language", "English, Hinglish or Urdu (next page)"),
    ("Niche", "“Money explained simply”"),
    ("Audience", "Who watches, and what they want"),
], cols=2)}
<div class="sub-k">Further down the same page</div>
<div class="more">{more_html}</div>
<div class="callout ok">{ic("check")}<div>Press <b>Create channel</b>. Then try one video: <b>New video</b> → type a topic. It is ready in 20 to 60 minutes.</div></div>''', stop=3, label="Channel"))

# ------------------------------------------------------------------ 7 types, language, voice
pages.append(page(f'''{head("Stop 3 · Your channel's personality", "Type, language and voice.")}
{shot("kinds.jpg", [], "flat")}
<div class="types">
  <div><span class="ty-ic">{ic("wand")}</span><b>Normal</b><span>Any topic. Auto picks stock footage, motion graphics or whiteboard for each video.</span></div>
  <div><span class="ty-ic blue">{ic("quiz")}</span><b>Quiz</b><span>Math and geography. Countdown, the answer turns green. Made in English.</span></div>
  <div><span class="ty-ic">{ic("book")}</span><b>Kids stories</b><span>A painted picture for every scene, one storyteller, read-along words.</span></div>
</div>
<div class="sub-k">Language · spoken the way people really talk</div>
<div class="langs">
  <div class="lg"><div class="lg-h"><b>English</b>{chip("natural spoken English")}</div>
    <div class="lg-row"><small>Captions</small><p>Inflation quietly eats your savings.</p></div></div>
  <div class="lg"><div class="lg-h"><b>Hinglish</b>{chip("Hindi + everyday English", None, "gold")}</div>
    <div class="lg-row"><small>Captions</small><p>Inflation chupchaap aapki savings kha raha hai.</p></div>
    <div class="lg-row"><small>Voice reads</small><p class="deva">इन्फ्लेशन चुपचाप आपकी सेविंग्स खा रहा है।</p></div></div>
  <div class="lg"><div class="lg-h"><b>Urdu</b>{chip("Urdu + everyday English", None, "gold")}</div>
    <div class="lg-row"><small>Captions</small><p>Mehngai chupke se aap ki savings kha rahi hai.</p></div>
    <div class="lg-row"><small>Voice reads</small><p class="urdu" dir="rtl">مہنگائی چپکے سے سیونگز کھا رہی ہے۔</p></div></div>
</div>
<p class="fine">No bookish words: “inflation”, “economy” and “investment” stay in English, like people say them. Captions and thumbnails use Roman letters.</p>
<div class="two t-voice">
  <div>{shot("lang.jpg", [(1, 2.2, 30)], "flat")}{shot("voice.jpg", [(2, 2.2, 30), (3, 77, 48)], "flat", "margin-top:12px")}</div>
  <div>
    {legend([("Pick the language", "the voice list changes to match"), ("Pick a voice", "only voices for your language are shown"), ("Listen", "hear a sample line before you choose")], cols=1)}
    <div class="vlist"><small>Hindi</small>{chip("Madhur")}{chip("Swara")}<small>Urdu</small>{chip("Asad")}{chip("Uzma")}{chip("Salman")}{chip("Gul")}
    <small>English</small>{chip("Andrew")}{chip("Ava")}{chip("Thomas")}{chip("Neerja")}{chip("+ more")}</div>
  </div>
</div>''', stop=3, label="Type, language, voice"))

# ------------------------------------------------------------------ 8 stop 4 (1/2)
g_flow = [("Project", "new"), ("Auth platform", "get started"), ("Branding", "3 links"), ("Publish", "in production"), ("APIs", "enable two"), ("Client", "ID + secret"), ("Paste", "into Nuria")]
gf = "".join(f'<div class="gf"><span class="gf-n">{i}</span><b>{t}</b><span>{d}</span></div>' for i, (t, d) in enumerate(g_flow, 1))
m1 = win("console.cloud.google.com", '''<div class="g-drop">Select a project <span>▾</span></div>
  <div class="g-menu"><div class="g-mi hl">+ New project</div></div>
  <div class="g-field"><label>Project name</label><div class="g-in">Nuria</div></div>
  <div class="g-btn">Create</div>''')
m2 = win("console.cloud.google.com/auth", '''<div class="g-title">Google Auth Platform</div>
  <div class="g-field"><label>App name</label><div class="g-in">Nuria</div></div>
  <div class="g-field"><label>User support email</label><div class="g-in muted">you@gmail.com</div></div>
  <div class="g-radio"><span class="r on"></span>External <span class="r"></span>Internal</div>
  <div class="g-btn">Create</div>''')
m3 = win("console.cloud.google.com/auth/branding", f'''<div class="g-title">Branding</div>
  <div class="g-field"><label>App home page</label><div class="g-in">{SITE}/about</div></div>
  <div class="g-field"><label>Privacy policy</label><div class="g-in">{SITE}/privacy</div></div>
  <div class="g-field"><label>Terms of service</label><div class="g-in">{SITE}/terms</div></div>
  <div class="g-field"><label>Authorized domain</label><div class="g-in">{HOST}</div></div>
  <div class="g-nologo"><span>App logo</span><b>leave empty</b></div>''')
m4 = win("console.cloud.google.com/auth/audience", '''<div class="g-title">Audience</div>
  <div class="g-status"><span>Publishing status</span><b class="test">Testing</b></div>
  <div class="g-btn">Publish app</div>
  <div class="g-arrow">↓</div>
  <div class="g-status"><span>Publishing status</span><b class="prod">● In production</b></div>''')
pages.append(page(f'''{stop_head(4, "20 minutes", "Build your Google app", "YouTube lets a tool post for you only through a Google “app”. You make your own, free, in Google Cloud. Any Google account works; the channel is chosen later.")}
{where(chip("console.cloud.google.com", "globe", "gold"), chip("Free, no card needed", "check"))}
<div class="gflow">{gf}</div>
<div class="gsteps">
  <div class="gs"><div class="gs-h"><span class="sn">1</span><div><b>Create a project</b><span>Project picker (top bar) → New project → name it Nuria → Create. Then select it.</span></div></div>{m1}</div>
  <div class="gs"><div class="gs-h"><span class="sn">2</span><div><b>Start the Google Auth Platform</b><span>Search for it → Get started. Audience: <em>External</em>. Accept → Create.</span></div></div>{m2}</div>
  <div class="gs"><div class="gs-h"><span class="sn">3</span><div><b>Fill in Branding</b><span>The three links and the domain, then Save. Don't upload a logo: it starts a long check.</span></div></div>{m3}</div>
  <div class="gs"><div class="gs-h"><span class="sn">4</span><div><b>Publish the app</b><span>Audience → Publish app → Confirm. In “Testing”, Google logs you out every 7 days.</span></div></div>{m4}</div>
</div>''', stop=4, label="Google app"))

# ------------------------------------------------------------------ 9 stop 4 (2/2)
m5 = win("console.cloud.google.com/apis/library", '''<div class="g-search">YouTube</div>
  <div class="g-api"><span class="g-api-ic">▶</span><div><b>YouTube Data API v3</b><small>uploads videos and Shorts</small></div><span class="g-on">✓ Enabled</span></div>
  <div class="g-api"><span class="g-api-ic">▲</span><div><b>YouTube Analytics API</b><small>views and watch time</small></div><span class="g-on">✓ Enabled</span></div>''')
m6 = win("console.cloud.google.com/auth/clients", f'''<div class="g-title">Create OAuth client</div>
  <div class="g-field"><label>Application type</label><div class="g-in">Web application <span>▾</span></div></div>
  <div class="g-field"><label>Name</label><div class="g-in">Nuria</div></div>
  <div class="g-field"><label>Authorized redirect URIs</label><div class="g-in hl small">{SITE}/api/connect/youtube/callback</div></div>
  <div class="g-btn">Create</div>
  <div class="g-keys"><div><label>Client ID</label><span>1234…apps.googleusercontent.com</span></div><div><label>Client secret</label><span>GOCSPX-••••••••</span></div></div>''')
pages.append(page(f'''{head("Stop 4 · Google app, continued", "Two switches, one client, one paste.")}
<div class="gsteps g2">
  <div class="gs"><div class="gs-h"><span class="sn">5</span><div><b>Turn on the YouTube services</b><span>Search each one → <em>Enable</em>. You need both.</span></div></div>{m5}</div>
  <div class="gs"><div class="gs-h"><span class="sn">6</span><div><b>Create the client</b><span>Clients → Create client → Web application. Paste the redirect address from Nuria (step 7, pin 1).</span></div></div>{m6}</div>
</div>
<div class="gs wide"><div class="gs-h"><span class="sn">7</span><div><b>Paste the Client ID and secret into Nuria</b><span>Settings → Publishing → Save publishing settings.</span></div></div>
  {shot("publishing.jpg", [(1, 93, 52.1), (2, 3.8, 73), (3, 3.8, 94.3)], "flat")}
  {legend([("Copy the Google address", "use it in step 6, exactly as it is"), ("Client ID", "from step 6"), ("Client secret", "from step 6")], cols=3)}
  <div class="callout">{ic("info")}<div>Also want a <b>YouTube Data API key</b> (Stop 2)? In the same project: Credentials → Create credentials → API key. Paste it in Settings → Free API keys.</div></div>
</div>''', stop=4, label="Google app"))

# ------------------------------------------------------------------ 10 stop 5 connect
c1 = win("accounts.google.com", '''<div class="g-title c">Choose an account</div>
  <div class="g-acc"><span class="av">Y</span><div><b>Your Name</b><small>personal</small></div></div>
  <div class="g-acc hl"><span class="av gold">E</span><div><b>Educating Finance</b><small>YouTube channel</small></div></div>''', "tall")
c2 = win("accounts.google.com", '''<div class="g-warn">!</div><div class="g-title c">Google hasn't verified this app</div>
  <div class="g-lines"><i></i><i></i><i style="width:60%"></i></div>
  <div class="g-link">Advanced</div><div class="g-link hl">Go to Nuria (unsafe)</div>''', "tall")
c3 = win("accounts.google.com", '''<div class="g-title c">Nuria wants access</div>
  <div class="g-chk"><span>✓</span>Manage your YouTube videos</div>
  <div class="g-chk"><span>✓</span>View your YouTube account</div>
  <div class="g-chk"><span>✓</span>View YouTube Analytics reports</div>
  <div class="g-btn r">Continue</div>''', "tall")
pages.append(page(f'''{stop_head(5, "3 minutes", "Connect YouTube", "Sign in with the Google account that owns or manages the channel. It doesn't have to be the account that made the Google app.")}
{where(chip("Channels → your channel → YouTube → Connect", "yt", "gold"))}
{shot("connect.jpg", [(1, 38.6, 26)], "flat")}
<div class="sub-k">Then three Google screens</div>
<div class="gconn">
  <div>{c1}<p><span class="sn s">1</span><b>Pick the channel</b>, not your personal name.</p></div>
  <div>{c2}<p><span class="sn s">2</span><b>Advanced → Go to Nuria.</b> Normal: the app is your own.</p></div>
  <div>{c3}<p><span class="sn s">3</span><b>Tick every box</b>, then Continue.</p></div>
</div>
<div class="sub-k">What Nuria can then do</div>
<div class="know">
  <div>{ic("send")}<b>Upload for you</b><span>Long videos and Shorts, at the times on your plan.</span></div>
  <div>{ic("image")}<b>Set the thumbnail</b><span>Once the channel's phone is verified (Stop 6).</span></div>
  <div>{ic("chart")}<b>Read your numbers</b><span>Views and watch time, so it learns what works.</span></div>
</div>
<div class="done-row"><span class="done-ic">{ic("check")}</span>{shot("connected.jpg", [], "flat w-conn")}<p>Back in Nuria, the card says <b>Connected</b> with your channel's name.</p></div>
<div class="callout warn">{ic("alert")}<div><b>Channel not in the list?</b> That account isn't its Owner or Manager. YouTube Studio → Settings → Permissions → add it as Manager, then Connect again.</div></div>
<div class="sub-k">Later, if you like · Instagram</div>
<div class="ig"><span class="ig-ic">{ic("image")}</span><div><b>Post the Shorts as Reels too</b><span>Needs an Instagram Professional account (Creator or Business) and a free Meta app, the same idea as the Google app. The steps are in <em>docs/CONNECT-ACCOUNTS.md</em>. Then press Connect on the Instagram card.</span></div></div>''', stop=5, label="Connect"))

# ------------------------------------------------------------------ 11 stop 6 go live
day = [("02:00", "edit", "Video is made", "by Autopilot"), ("09:00", "scissors", "Short", ""), ("18:00", "play", "Long video", "goes up"), ("21:00", "scissors", "Short", "")]
day_html = "".join(f'<div class="dy{" big" if t == "18:00" else ""}"><span class="dy-t">{t}</span><span class="dy-ic">{ic(n)}</span><b>{a}</b><small>{b}</small></div>' for t, n, a, b in day)
pages.append(page(f'''{stop_head(6, "10 minutes", "Go live", "Two quick checks, then choose how much Nuria does by itself.")}
<div class="gl">
  <div class="gl-c"><span class="gl-l">A · 2 min</span><span class="gl-ic">{ic("phone")}</span><b>Verify your phone</b><span>At <em>youtube.com/verify</em>, signed in as the channel. Unlocks custom thumbnails and videos over 15 minutes.</span></div>
  <div class="gl-c"><span class="gl-l">B · 3 min</span><span class="gl-ic">{ic("send")}</span><b>Test one upload</b><span>Open a ready video → <em>Approve</em> → Publish tab → Post at another time → Now. Look in YouTube Studio → Content.</span></div>
</div>
<div class="sub-k">C · Choose your Autopilot · Studio</div>
{shot("autopilot.jpg", [], "flat strip")}
<div class="modes">
  <div class="md"><span class="md-t">Off</span><b>You drive</b><span>Nothing happens by itself. You start and post each video.</span></div>
  <div class="md on"><span class="md-t">Review first {chip("start here", None, "gold")}</span><b>Nuria makes, you approve</b><span>It picks ideas and makes the videos and Shorts. You press Approve; it posts on your plan.</span></div>
  <div class="md"><span class="md-t">Full auto</span><b>Hands off</b><span>Videos that pass the quality checks post by themselves. Anything doubtful waits for you.</span></div>
</div>
<div class="two t-ap">
  {shot("apbox.jpg", [(1, 96.5, 9), (2, 2, 33), (3, 2, 74)], "flat")}
  <div>{legend([("On", "makes a video for every posting day"), ("Start time", "night is good: it takes an hour or two"), ("Post automatically", "this is Full auto")], cols=1)}<p class="fine">Channels → your channel → Autopilot. The Studio switch sets the same thing.</p></div>
</div>
<div class="sub-k">D · A posting day · example</div>
<div class="day">{day_html}</div>
<div class="callout">{ic("brain")}<div><b>It learns as it goes.</b> Numbers update every 6 hours. After about 3 videos the AI writes lessons from your results and follows them. See Analytics → What the AI learned.</div></div>''', stop=6, label="Go live"))

# ------------------------------------------------------------------ 12 make a video
comp_pins = [(1, 1.6, 20), (2, 3.0, 50), (3, 22.5, 50), (4, 44.2, 50), (5, 59.2, 50), (6, 85.3, 50), (7, 1.6, 78)]
pages.append(page(f'''{head("Every day · Making videos", "Make a video yourself.", "Autopilot does this on its own. When you want a video right now:")}
{where(chip("New video", "plus", "gold"), chip("or press N anywhere", "kbd"))}
{shot("composer.jpg", comp_pins, "big")}
{legend([
    ("Topic", "Type it, or press <kbd>Tab</kbd> for the suggested idea"),
    ("Voice", "AI voice, or record your own"),
    ("Length", "A long video, or one Short"),
    ("Look", "Auto picks the best look for the topic"),
    ("Shorts", "Also cut 3 Shorts from it"),
    ("Make video", "Start. That's all"),
    ("Thumbnail", "Optional: your picture idea and words"),
], cols=3)}
<div class="sub-k">Then watch it being made</div>
{shot("progress.jpg", [], "big")}
<div class="callout ok">{ic("clock")}<div><b>20 to 60 minutes.</b> You can close the browser; it keeps going on the server.</div></div>
<div class="two t-ideas">
  {shot("ideas.jpg", [], "flat")}
  <div><div class="sub-k" style="margin-top:0">No topic in mind?</div>
  {legend([("Ideas page", "AI ideas with a score: higher is more promising"), ("Generate 10 ideas", "it studies what gets views in your niche"), ("Make video", "one tap turns an idea into a video")], cols=1)}</div>
</div>''', label="Make a video"))

# ------------------------------------------------------------------ 13 review
pages.append(page(f'''{head("Every day · Review", "Watch, check, approve.", "Finished videos wait in Videos → To review. Nothing goes public until it's approved.")}
{shot("shorts.jpg", [(1, 58.5, 28.2), (2, 20.6, 32.9), (3, 71.1, 26.0)], "big")}
{legend([("Tabs", "Video, Shorts, Thumbnail, Script, Voice, Publish"), ("Shorts", "Play and download each one"), ("Publishing details", "Title, description and tags: edit freely")], cols=3)}
<div class="two t-dec">
  {shot("decision.jpg", [(1, 3.2, 18.1), (2, 92.9, 48.6), (3, 3.2, 89)], "w-dec")}
  <div>
    {legend([("Quality checks", "green is good, yellow is worth a look"), ("Ask Nuria to fix these", "one click, it does the work"), ("Approve", "it goes on your posting plan")], cols=1)}
    <div class="say"><span class="say-ic">{ic("bot")}</span><div><small>Or just tell Nuria</small><p>“Scene 4 sounds robotic.”</p><p>“Make the title shorter.”</p></div></div>
    <div class="callout">{ic("x")}<div><b>Reject</b> keeps it off YouTube. The idea goes back to the list.</div></div>
  </div>
</div>''', label="Review"))

# ------------------------------------------------------------------ 14 thumbnails
pages.append(page(f'''{head("Every day · Thumbnails", "Thumbnails, your way.", "The AI paints the picture from the topic, with no logos or writing in it. The words are yours.")}
<div class="gal">
  <figure class="g-big"><img src="img/thumb1.jpg" alt=""><figcaption>Modern font · boxes · <em>lying</em> in red</figcaption></figure>
  <figure><img src="img/thumb2.jpg" alt=""><figcaption>Tall bold · outline</figcaption></figure>
  <figure><img src="img/thumb3.jpg" alt=""><figcaption>Neon · numbers lit</figcaption></figure>
</div>
<div class="two t-thumb">
  {shot("thumbstyle.jpg", [(1, 97, 12.5), (2, 13.5, 49.4), (3, 2, 91)], "w-thumb")}
  <div class="steps">
    <div class="st"><span class="sn">{ic("image")}</span><div><b>Say what the picture shows</b><span>“A cracked piggy bank, gold coins spilling out.” Empty = the AI invents one.</span></div></div>
    <div class="st"><span class="sn">{ic("type")}</span><div><b>Write your words</b><span>Stars light up a word: The bank is <em>*lying*</em> to you</span></div></div>
    <div class="st"><span class="sn">1</span><div><b>Describe the look → Apply</b><span>“Huge yellow words, top right, black box.” The controls fill in.</span></div></div>
    <div class="st"><span class="sn">2</span><div><b>Or set it by hand</b><span>Position, font, effect, size, tilt, colours.</span></div></div>
    <div class="st"><span class="sn">3</span><div><b>Make it</b><span>New picture, or keep the picture and update the words. Every version is kept.</span></div></div>
  </div>
</div>
<div class="callout ok">{ic("check")}<div><b>Set it once for the channel:</b> Channels → your channel → Thumbnail style. Every new video follows it.</div></div>''', label="Thumbnails"))

# ------------------------------------------------------------------ 15 posting plan
week = [("Mon", ["s:09:00", "v:18:00", "s:21:00"]), ("Tue", ["s:09:00", "s:21:00"]), ("Wed", ["s:09:00", "v:18:00", "s:21:00"]),
        ("Thu", ["s:09:00", "s:21:00"]), ("Fri", ["s:09:00", "v:18:00", "s:21:00"]), ("Sat", ["s:09:00", "s:21:00"]), ("Sun", ["s:09:00", "s:21:00"])]


def slot(x):
    k, t = x.split(":", 1)
    return f'<span class="sl {"v" if k == "v" else "s"}">{ic("play" if k == "v" else "scissors")}<b>{"Video" if k == "v" else "Short"}</b><small>{t}</small></span>'


wk = "".join(f'<div class="wd"><span class="wd-h">{d}</span>{"".join(slot(x) for x in xs)}</div>' for d, xs in week)
pages.append(page(f'''{head("Every day · Posting", "Your posting plan.", "One place decides when things go up on YouTube.")}
{where(chip("Channels → your channel → Posting plan", "cal", "gold"))}
{shot("plan.jpg", [(1, 17.5, 15), (2, 5.5, 28.7), (3, 72, 28.7), (4, 15.5, 57.8), (5, 31.5, 79)], "big")}
{legend([("Long-video days", "tap days, or Whole week"), ("Time", "when the long video goes up"), ("Shorts per video", "cut from each long video (0–6)"), ("Shorts times", "filled in for you; change them if you like"), ("Summary", "what a week looks like")], cols=3, cls="tight")}
<div class="sub-k">The example above, as a week</div>
<div class="week">{wk}</div>
<div class="two t-plan">
  {shot("publish.jpg", [(1, 72.5, 19.6)], "w-pub2")}
  <div>{legend([("Approve = on the plan", "the next free day, by itself. Its Shorts follow after it.")], cols=1)}
  <p class="fine">Need another time? Publish tab → <b>Post at another time</b>: now, or any date. A Short never goes up before its own long video.</p></div>
</div>''', label="Posting plan"))

# ------------------------------------------------------------------ 16 ask nuria + search
keys_sc = [("Ctrl K", "Search everything: pages, videos, actions"), ("/", "Search, too"), ("N", "New video"), ("Tab", "Use the suggested idea"), ("Esc", "Close any window")]
sc = "".join(f'<div class="sc"><span>{"".join(f"<kbd>{k}</kbd>" for k in ks.split())}</span><b>{d}</b></div>' for ks, d in keys_sc)
pages.append(page(f'''{head("Every day · Help", "Ask Nuria, or just search.", "Say what to change in plain words. Nuria shows what it will do; you press Apply.")}
{shot("assistant.jpg", [(1, 69, 94.4), (2, 70, 29.9), (3, 70, 39.6)], "big")}
{legend([("Type it", "“Scene 4 sounds robotic”"), ("Its plan", "untick anything you don't want"), ("Apply", "it does the work and remembers")], cols=3)}
<div class="two t-pal">
  {shot("palette.jpg", [], "w-pal")}
  <div><div class="sub-k" style="margin-top:0">Keyboard shortcuts</div><div class="scs">{sc}</div>
  <p class="fine">On a Mac, <kbd>⌘</kbd> <kbd>K</kbd>. The (i) next to a setting explains it when you point at it.</p></div>
</div>''', label="Ask Nuria"))

# ------------------------------------------------------------------ 17 phone + night/day
pages.append(page(f'''{head("Anywhere", "On your phone. Night or Day.", "Nuria works in your phone's browser and installs like an app.")}
<div class="phones">
  <div class="ph-dev"><img src="img/phone.jpg" alt=""></div>
  <div class="ph-dev"><img src="img/phone-video.jpg" alt=""></div>
  <div class="inst">
    <div class="in-c"><b>{ic("phone")}Android</b><ol><li>Open Nuria in <em>Chrome</em></li><li>Menu ⋮ → <em>Add to Home screen</em></li><li>Open it from the new icon</li></ol></div>
    <div class="in-c"><b>{ic("phone")}iPhone</b><ol><li>Open Nuria in <em>Safari</em></li><li>Share → <em>Add to Home Screen</em></li><li>Open it from the new icon</li></ol></div>
    <p class="fine">The bar at the bottom holds every page. The round button is Ask Nuria.</p>
  </div>
</div>
<div class="sub-k">Night and Day · the moon / sun button, top right</div>
<div class="nd2">
  <figure>{shot("studio.jpg", [], "flat")}<figcaption>{ic("moon")}Night</figcaption></figure>
  <figure>{shot("day.jpg", [], "flat")}<figcaption>{ic("sun")}Day</figcaption></figure>
</div>''', label="Phone, Night and Day"))

# ------------------------------------------------------------------ 18 troubleshooting
tr = [
    ("link", "“Error 400: redirect_uri_mismatch” when connecting", "Copy the Google address again from Settings → Publishing and paste it into the client in Google Cloud. Save, wait 5 minutes."),
    ("lock", "“Access blocked”, or YouTube disconnects after a week", "Google Auth Platform → Audience must say In production. If it says Testing, press Publish app."),
    ("edit", "“Publish app” is greyed out", "Fill in the three Branding links and the domain (Stop 4, step 3) and Save."),
    ("yt", "An upload arrives as Private", "The Publish tab says why. Make it Public in YouTube Studio. Check the channel is verified (youtube.com/verify)."),
    ("chart", "“Watch-time numbers are missing”", "Enable the YouTube Analytics API, then Disconnect and Connect YouTube again."),
    ("channels", "The wrong channel got connected", "Disconnect, Connect again, and pick the channel, not your personal name."),
    ("bot", "Videos fail at the script, or “I need an AI key”", "Add a Gemini key in Settings and press Test AI. Add Groq as a backup."),
    ("volume", "A scene sounds robotic", "Ask Nuria: “scene 4 sounds robotic”. It records it again and remembers."),
    ("image", "I don't like a thumbnail", "Thumbnail tab: describe an idea → Make a new picture. Old versions stay."),
    ("cloud", "AI pictures are slow or fail", "Add a free Cloudflare account in Settings → AI pictures. Until then a frame from the video is used."),
    ("scissors", "Shorts times stay empty", "More Shorts a day than your videos give. Add a long-video day or lower Shorts per day."),
]
trh = "".join(f'<div class="tr"><span class="tr-ic">{ic(n)}</span><div class="tr-p">{p}</div><span class="tr-a">{ic("arrow")}</span><div class="tr-f">{f}</div></div>' for n, p, f in tr)
pages.append(page(f'''{head("If something goes wrong", "You see this → do this.")}
<div class="trs">{trh}</div>
<div class="callout">{ic("bot")}<div><b>Stuck on anything else?</b> Ask Nuria in plain words. It can see your channel and videos.</div></div>''', label="Troubleshooting"))

# ------------------------------------------------------------------ 19 checklist
cl = [
    ("user", "1 · Account", [("Logged in with my account name and password", "2 min"), ("Changed my password", "1 min")]),
    ("key", "2 · Keys", [("Gemini key saved, Test AI says OK", "needed"), ("Pixabay key saved", "needed"), ("Pexels, Groq, Cloudflare added", "optional")]),
    ("channels", "3 · Channel", [("Channel made: type, language, voice, look", "5 min"), ("Posting plan saved", "2 min"), ("First test video made and watched", "20–60 min")]),
    ("globe", "4 · Google app", [("Project made, Branding saved with the three links", "10 min"), ("Audience says In production", "1 min"), ("YouTube Data API v3 + YouTube Analytics API enabled", "2 min"), ("Client ID and secret saved in Settings → Publishing", "5 min")]),
    ("link", "5 · Connect", [("YouTube card says Connected with my channel's name", "3 min")]),
    ("spark", "6 · Go live", [("Phone verified at youtube.com/verify", "2 min"), ("Test upload visible in YouTube Studio", "3 min"), ("Autopilot set to Review first", "1 min")]),
]
clh = "".join(f'''<div class="cg"><div class="cg-h"><span class="cg-ic">{ic(n)}</span><b>{t}</b></div>
  {"".join(f'<div class="ci"><span class="box"></span><span class="ci-t">{a}</span><span class="ci-m">{m}</span></div>' for a, m in items)}</div>''' for n, t, items in cl)
pages.append(page(f'''{head("Tick as you go", "Setup checklist.")}
<div class="cl">{clh}</div>
<div class="sub-k">Your daily routine · about 2 minutes</div>
<div class="routine">
  <div><span class="sn">1</span><b>Open Videos</b><span>See what's ready to review.</span></div>
  <div><span class="sn">2</span><b>Watch, then Approve</b><span>Or ask Nuria to fix something first.</span></div>
  <div><span class="sn">3</span><b>Glance at Analytics</b><span>Once a week is plenty. Nuria learns from it.</span></div>
</div>
<div class="finish"><span class="fin-ic">{ic("check")}</span><div><b>All ticked? You're live.</b><span>Nuria now finds ideas, makes videos and Shorts, and posts them on your plan. Check Videos when you like.</span></div></div>''', label="Checklist"))

CSS = Path(__file__).with_name("guide.css").read_text()
html = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>by Nuria · Setup guide</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600;700&family=Geist+Mono:wght@400;500;600&family=Noto+Sans+Devanagari:wght@500&family=Noto+Nastaliq+Urdu:wght@500&display=swap" rel="stylesheet">
<style>
{CSS}
</style>
</head>
<body>
{chr(10).join(pages)}
</body>
</html>
'''
OUT.write_text(html)
print("pages", len(pages), "bytes", len(html))
