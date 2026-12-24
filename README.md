# by Nuria

*(formerly TubePilot)* A free, self-running YouTube studio. Give it a topic, or let autopilot pick one, and it makes a finished video:

**topic → AI script → natural voiceover → footage, motion graphics or whiteboard → edited video with captions → thumbnail → vertical Shorts**

Nuria can run on free tiers with Gemini or Groq, edge-tts, Pexels or Pixabay and FFmpeg.
Check your provider quotas. Extra writing and review passes use more AI calls.

> **3.4.0** introduces Relay, a mint and charcoal studio with a light theme available from the top bar.
> 3.0 brought channel types (normal, quiz, kids stories), Auto look, Shorts-only channels, daily Shorts,
> made-for-kids uploads, voices per channel type and thumbnail testing. See [docs/ROADMAP.md](docs/ROADMAP.md).
>
> The name is **by Nuria** in the logo and titles and **Nuria** in sentences. The code package, the server
> folders (`/opt/tubepilot`) and the `tubepilot` service keep their old names on purpose: renaming them would
> break the server setup, and you never see them.

---

## Put it online

Follow **[docs/SETUP-SERVER.md](docs/SETUP-SERVER.md)**: a free Oracle Cloud computer, a free
DuckDNS address with HTTPS, and a one-command installer (`deploy/setup.sh`). It runs 24/7,
restarts by itself and updates from GitHub every night.

### Update an existing Oracle installation

The standard installation already has a GitHub deploy key. In Windows PowerShell, run the command below.
Enter the full local path to your Oracle SSH private key, then the hostname or public IP of the Ubuntu server.
Keep the key file on your computer. This runs the existing fast-forward updater for `main`, which restarts
Nuria when there are changes, then checks the service and local dashboard and prints the installed commit.

```powershell
ssh -t -i ((Read-Host 'Oracle SSH private key path').Trim('"')) "ubuntu@$(Read-Host 'Oracle IP or hostname')" 'sudo bash /opt/tubepilot/app/deploy/update.sh && sudo systemctl is-active tubepilot && curl -fsS --retry 8 --retry-connrefused --retry-delay 2 http://127.0.0.1:8000/api/auth -o /dev/null && sudo -u tubepilot git -C /opt/tubepilot/app rev-parse --short HEAD'
```

## Research and editing in 3.3

Normal channels accept a brief of up to 2,400 characters in Studio. Include the exact names, period,
and question you want answered. For example, “How could ChatGPT, Astra and Claude affect the cost of
banking and who bears the cost of fraud?” Add context for names with multiple meanings.
Quiz and kids' story generation still have their own workflows.

- **Ideas** prioritizes your saved topics. Autopilot looks for reporting from the last seven days and
  uses recent YouTube metadata to measure demand. It records a proposed experiment alongside each
  generated idea. When performance data is available, the analyst compares results within each format
  and suggests the next test. This is feedback for later prompts, with no model training.
- **Research** on a new video shows its original brief, search phrases, dates, source links, available
  excerpts, and the reviewer's claim references. News discovery uses Google News and Bing News RSS
  and selected publisher feeds. Search providers receive phrases derived from the brief or channel
  keywords. Leave private data out of briefs. An optional Tavily key in Settings enables extra news
  excerpts and uses that account's credits. Follow-up searches for missing names use public feeds.
- **Script checks** look for topic drift, missing names, weak counterarguments and unsupported claims.
  Long videos and standalone Shorts get one rewrite if necessary. For current topics the writer looks
  back up to 21 days, or seven days for breaking stories. No matching recent reports or repeated
  review failures stop production. A weak source mix, missing evidence for a name or unavailable
  reviewer holds a rendered video for a person before automatic posting. Check the articles yourself,
  especially dates, disputed claims and figures. Excerpts can be incomplete and AI review can be wrong.
- **Motion graphics** rotates compatible layouts across scenes, including linked steps, split comparisons,
  a highlighted phrase and a 100-cell grid for integer percentage shares.

Start a fresh project to use new research. Resuming a render reuses the saved script. The offline test
writer skips online research. Run `python -m unittest discover -s tests -v` with dependencies and FFmpeg
installed for local tests using simulated sources and model replies.

## The dashboard

Open your address in Chrome. On the first visit you create your password (do this right away).
The Relay top bar keeps all six screens available. Choose a channel under the bar. In Studio,
open **Autopilot** to check or change its mode. The existing confirmation for Full auto still applies.

The left panel shows a title card for the latest available video. Play it or use the segmented
track to seek. Video loads on demand. Before a channel has a finished video, the panel shows its
name or a project in progress. Select a row in **Production queue** to open its review screen.
On a phone, the production brief sits directly below the preview.

| Screen | What you do there |
|---|---|
| **Studio** | type a topic, choose AI voice or your voice, press *Make video*; see what is rendering |
| **Ideas** | generate 10 AI ideas with strong hooks, add your own, turn one into a video in one tap |
| **Videos** | watch the video, Shorts and thumbnail; edit title, description and tags; approve or reject; record your voice scene by scene |
| **Analytics** | check views, audience retention and lessons for future videos |
| **Channels** | create and edit channels for any niche (topic, audience, tone, rules, style, voice, colour, autopilot) |
| **Settings** | paste your free API keys, timezone, test the AI, check the system, change password |

Videos render one at a time in the background, so you can close the page. Recording in the browser needs
the `https://` address; on a plain `http://` address use *Upload* with your phone's voice recorder.

**Publishing.** Connect YouTube and Instagram once per channel (guide:
[docs/CONNECT-ACCOUNTS.md](docs/CONNECT-ACCOUNTS.md)). After you approve a video, the **Publish** tab
posts the video to YouTube and the Shorts to YouTube Shorts and Instagram Reels, now or at set times,
with AI use disclosed. Posts show their links and view counts.

**Ask Nuria.** The robot button in the top bar opens a chat. Tell it what you want changed,
like you would tell an editor ("scene 4 sounds robotic", "thumbnails with fewer words", "make the
channel punchier"). It shows exactly what it will change (re-record scenes, rewrite a line, new
footage, thumbnail text, title, channel settings) and does nothing until you press *Apply*. Feedback
about future videos is saved as the channel's **Lessons learned**, which every new script follows.
Things it cannot do yet go on a **Wish list** instead of being faked.

**Quality checks.** After every edit Nuria checks the voice, caption timing, pauses, length,
footage and thumbnail, and shows the result next to the video. *Ask Nuria to fix these* hands the
problems to the assistant.

**Downloads.** The player shows a lighter 720p copy so it plays smoothly; *Download video* gives the
full HD file (the same one that gets published). Shorts and thumbnails have their own Download buttons.

### Posting plan

Each channel has one **Posting plan** (Channels → edit): the days the long video goes up (or the whole
week) and its time, and how many **Shorts per day** (their times are filled in for you). Shorts come from
any finished video, oldest first, each only after its own long video is up. **Approving** a video puts it
on the plan; Full autopilot does the same by itself. The Publish tab still lets you post at another time
or to Instagram.

### Thumbnails

Each channel has a **Thumbnail style** (Channels → edit): describe the look in plain words, choose the
text position and colour, and whether the picture comes from AI or from the video. On a video's
**Thumbnail** tab you can type an idea ("a cracked piggy bank on a dark table, gold coins spilling
out"), write any words (put `*stars*` around words to highlight them), describe how the words should look
("huge yellow words top right on a black box") or set position, font, effect, size, colours and tilt
yourself, then press *Make a new picture*, or *Keep picture, update text*. The New video form can take
the idea, words and look up front.
Every version is kept; click one to use it.

**Fully automatic AI thumbnails** (free): add a free Cloudflare account in Settings → AI pictures.
For every video Nuria writes one prompt: your channel's fixed style (Channels → Thumbnail style),
the topic, a picture idea, your words and text style, and the size (1280×720). Cloudflare's Lucid
Origin (then FLUX.2 klein) draws the whole thumbnail, words included. Your free Gemini key then looks
at the picture and checks every word is spelled right and it looks clean; if not, Nuria draws
again (3 tries at most), and if it still fails it places the words itself on a clean AI picture, so
a thumbnail is never broken. Cloudflare's free daily allowance (10,000 "neurons") covers about 3
thumbnails a day. Gemini pictures are used too if Google allows them on your key. With no AI service
set up, Nuria uses the best video frame. Keyless Pollinations is no longer used on auto (it now
returns small, low-quality pictures); it is used only with a Pollinations key.

Optional: *Or make it yourself in Gemini or ChatGPT* writes the same prompt for you to paste there;
upload the picture and it becomes the thumbnail.

**Autopilot** (per channel): pick days and a time. At that time Nuria takes the best unused idea
(writing new ones when fewer than 3 are left), makes the video and its Shorts, and puts them in Review.

**Full autopilot** (per channel, "Post automatically, no review needed"): when an autopilot video passes the
quality checks, Nuria approves it and schedules it on YouTube: the long video at the daily posting time,
each Short in the next free Shorts slot after it (default 09:00, 13:00, 21:00). A video that fails a check
waits in Videos with the reason. When 3 days of videos are already waiting, autopilot pauses making new ones.

**Analytics and learning** (Analytics page): every 6 hours Nuria reads each published video's views,
likes, average % watched and subscribers gained, plus channel subscribers. Every 3 days the AI compares the
best and worst performers and writes lessons (delete any you disagree with); new ideas and scripts follow
them. Every 3 days it also searches YouTube for your research keywords to see what is getting views in the
niche right now (YouTube API key in Settings, or the YouTube connection). Free quota: one video + 3 Shorts a
day plus research and analytics fits inside YouTube's free daily limit.

**Accounts.** Everything (channels, videos, ideas, keys) belongs to an account, stored in
`data/accounts/<id>/`. Yours is `owner`. Another person gets their own account and sees only their own work
and keys: `python -m tubepilot accounts --create their-name`, then they sign in with
*Sign in to a different account*.

## What it makes (per topic)

| File | What it is |
|---|---|
| `video.mp4` | 1920×1080 long video (~8 min): word-by-word captions synced to the voice, animated numbers, bars and keyword underlines, scene transitions, music if you add some |
| `preview.mp4` | light 720p copy for watching in the browser |
| `thumbnail.jpg` | 1280×720 thumbnail: an AI picture (or the best video frame) + big bold text; every version is kept in `thumbs/` |
| `short_1.mp4` … | 1080×1920 Shorts/Reels (under 58 s): each one tells one part of the story on its own and ends with a "Watch the full video" card |
| `project.json` | title, description, tags, footage credits, status |

Files are saved in `data/projects/<channel>/<date-topic>/`.

## Storytelling for normal channels

The writer compares five openings for long videos, builds an outline and drafts the narration.
It opens on a specific event, question or trade-off, then explains why the viewer should care.
Each chapter answers part of the original question. The writer tests the explanation against
a credible alternative, identifies limitations and ends with the conclusion the evidence supports.

The voice never asks viewers to subscribe, like or comment. Instead a small animated subscribe button
(with a click and a bell) appears on screen: about a third of the way into long videos and near the
end. Turn it off per channel. Shorts end with the "Watch the full video" card instead.

## Motion graphics (HyperFrames)

Graphics are built as HTML + GSAP animations and rendered by [HyperFrames](https://github.com/heygen-com/hyperframes)
(open source, Apache 2.0) into a transparent layer that FFmpeg places over the footage:

- big numbers that count up, with a filling bar for percentages; side-by-side comparisons with growing bars
- checklists, quote cards, keyword highlights, chapter title cards
- numbers pop up the moment the voice says them ("600%", "$2.5 trillion")
- Shorts: a hook on screen, key words slammed in, fast cuts (about every 1.6 s)

Only the seconds that have graphics are rendered, so a long video adds a few minutes, not the whole length.
The server installer sets it up (Node.js 22 and a headless Chrome). If it is missing or fails, videos still
render with simpler built-in graphics. Check it with `sudo tubepilot motion-test` or under Settings, System check.

The plan is saved in `script.json` under `outline`.

## Editing styles

Set `style:` in the channel file.

| Style | Feels like | What it does |
|---|---|---|
| `documentary` | story-driven explainers | chapter cards, animated stats, quotes, lists, "vs" comparisons, slow camera pushes, warm cinematic grade, clean subtitles, music that dips under the voice |
| `punchy` | fast business content | a cut every ~2 s, jump-zooms, big word-by-word captions, a flash on new scenes |

Shorts always use fast pacing and big centred captions, with the hook on screen for the first seconds.

## Shorts that stand on their own

A Short is not a clip cut out of the long video (a clip starts in the middle of a thought and leaves viewers
lost). For every Short the AI writes its own little script (60-140 words) from one strong part of the story:
a hook, the context a new viewer needs, the point, and a last line that makes them want the rest. It gets its
own voice and its own visuals in the video's look (footage, motion graphics or whiteboard).

Every Short then ends with a 4-second outro: "Watch the full video", the video's thumbnail on a player card
with its length, a tap on the play button and the progress bar starting, and the channel name. The music
carries on under it. Once the long video is posted, the Short's description links to it.

Without AI (or with your own recorded voice) a Short is cut from the long video as before, and still gets the
outro. The Short scripts are saved as `short_1_script.json` …, so a remake does not write them again.

## Video looks

Pick a look per channel (**Video look** in the channel settings) or per video (the menu next to *Make video*).
A finished video can be made again in another look from its page (*Remake*); the script and voice are kept.

| Look | What you get |
|---|---|
| Stock footage + graphics | real footage cut on the voice's pauses, with motion graphics on top (the classic look) |
| Premium motion graphics | the whole film is designed motion: words rise out of masks, numbers count up and land, icons draw themselves, charts grow, the camera travels along timelines; each chapter opens with a colour flood and lives in its own world (dark ink, warm paper, deep colour) |
| Whiteboard drawing | a marker draws the story on a whiteboard while the voice speaks: hand-written words, icons with a quick colour fill, arrows, circles, charts, doodle people who feel or say something (in a speech or thought bubble) and maps of the countries the voice names. Each chapter fills one board: its title at the top, then each new idea drawn beside the last (arrows link ideas that follow on). A full board is wiped with an eraser or fades away; the board itself never moves |

How the animated looks are made:

- **The director** (`tubepilot/animate/storyboard.py`) turns every scene into shots (a number, a flow, a
  comparison, a timeline, a myth vs fact…) and ties every part to the words of the voice that name it. The AI
  plans it; without AI a rule-based director does.
- **The clock** (`timeline.py`) puts those words on the frame they are spoken. Each part appears on its word.
- **Whiteboard people and maps** (`doodles.py`): 16 doodle characters, one per feeling (explaining, an idea,
  doubt, worried, shocked, happy, tired, angry, confused, proud, scared, excited, determined, sad, calm), and
  the outline of every country. The marker draws a person along the drawing's own lines, then the bubble and
  its words; a map is drawn coast by coast and coloured in. The director uses a person at most about one
  shot in four, and a map only for countries the voice actually names. Both are free artwork (see
  `tubepilot/assets/anim/NOTICE.md`), safe for monetised channels.
- **The engines** (`premium.py`, `whiteboard.py`) turn the timed storyboard into a HyperFrames film. The
  whiteboard plans every pen stroke itself, so the marker tip and the ink always move together. Long text is
  written faster (a whole word per sweep).
- **Whiteboard boards**: one board per chapter. The chapter's title is written across the top and
  underlined; each idea gets its own part of the board (up to 3 side by side in a long video, 4 in a Short)
  and earlier drawings stay while new ones are added. When a chapter has more ideas than fit, it continues on
  a fresh board. A board is cleared only once every drawing on it is finished and has been seen for a moment:
  an eraser wipes it row by row or column by column, or (inside a chapter) it fades away. The whiteboard is
  silent apart from the voice and music: no pen scratch and no whooshes.
- **The sound** is built from the same times as the picture, and a sound director decides which sounds are
  really played: the most meaningful win (a chapter opening, money arriving, a number landing), every sound
  gets room around it (about 2 s), alike sounds are spread further apart, and whooshes are rare (8 s or
  more apart). Most moves and most elements are silent. Nothing is added "per cut".
- **Motion graphics tell the story shot by shot.** The director gives a new shot to every sentence or clause
  (about every 6-14 words), so the picture changes as fast as the story does. Between two ideas the film
  makes a move, picked from what the voice is doing and never the same twice in a row: the camera travels
  along a drawn line (onward, up, down or across), whips with a blur, pushes through the old idea, pulls
  back from it, lifts the next idea in, or (on a "but" or "however") sweeps a band of colour across. An idea
  is always complete before the film moves on: a build that would still be running is played faster.
  Story shots: words that rise one by one as they are spoken (the key word marked), money or goods moving
  from one side to another, one icon multiplying into a crowd, a ring that fills to a percentage, a checklist
  that ticks itself. Plus numbers, comparisons, timelines, mind maps and the rest.
- **Captions on long animated videos** (motion graphics and whiteboard): simple captions at the bottom. The
  whole line shows at once and the word being spoken turns yellow, moving word by word. The pictures leave
  that strip free. Footage videos already have their own captions.
- Shorts use the same look in portrait, keep the lower part of the screen for word-by-word captions, and open
  with the hook written on screen.
- Rendering takes about 1.5-2.5 times the length of the video on a 4-core server (motion graphics, now with
  many more shots, about 3-4.5 times).

### Cuts and sound design

- Cuts land on natural pauses in the voice (sentence ends, commas, breaths), never in the middle of a word.
- A plain cut has no sound. Sounds mark things that happen on screen: the hook, a chapter title, a money
  amount (coin), a percentage (blip), a reveal (whoosh into a soft hit), the subscribe click.
- A library of 19 sounds (whooshes, swells, a riser, soft hits, impacts, booms, pops, blips, beeps, mouse
  click, typing, ticks, bell, coin, shutter), each in three slightly different pitches. The same sound is never
  used twice in a row, and some moments are left silent on purpose.
- Every sound lands on its picture: a pop or click starts one frame after the graphic arrives, and a whoosh
  is placed so its loudest instant is the fastest frame of the move (the middle of a blend, the moment a
  panel slides in).
- Important moments win; small ones are dropped when sounds would come too close together or too often.
  Sounds sit well under the voice.
- Channel setting **Sound effects**: Normal (key moments), Light (only the big moments) or Off.

All sound effects are generated by the code itself, so there are no copyright issues.

## Your own voice (optional)

AI voice is the default. To use your own voice for a video:

```bash
python -m tubepilot make "Why the dollar rules the world" --voice human
```

The engine writes the script and stops with `teleprompter.txt` in the project folder. Record each scene as
`voice_in/scene_001.m4a`, `scene_002.m4a`, … (a phone is fine), or read everything in one take as
`voice_in/full.m4a`. Then resume with `--resume <project folder>`. Your audio is cleaned (rumble, background
noise and dead air removed, levels evened out), and the captions follow your exact timing.
Install `faster-whisper` (`pip install faster-whisper`) for exact caption timing; it is required for a single full take.
To always use your voice on a channel, set `voice_mode: human` in its file.

## Free keys you need

| Key | Where to get it (free) | Needed for |
|---|---|---|
| `GEMINI_API_KEY` | https://aistudio.google.com/apikey | Writing scripts (required for real videos) |
| `PIXABAY_API_KEY` | https://pixabay.com/api/docs/ | Stock footage and photos (needed if you have no Pexels key) |
| `PEXELS_API_KEY` | https://www.pexels.com/api/ | More stock footage (optional; new keys were paused in Dec 2026) |
| `GROQ_API_KEY` | https://console.groq.com/keys | Backup AI writer (optional) |

Paste them in **Settings** on the dashboard; they are stored only on your server. (For command-line use,
`.env` works too for the owner account.) Never paste keys into a chat or commit them.

## Run it by hand (for testing)

```bash
sudo apt install -y ffmpeg espeak-ng python3-venv
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m tubepilot doctor
python -m tubepilot make "Why the dollar rules the world"
```

`doctor` shows what is installed and which keys are set. Without keys it still runs in **test mode**
(placeholder script, robot voice, plain backgrounds) so you can check the engine works.

If a run stops halfway, continue it: `python -m tubepilot make --resume data/accounts/owner/projects/<channel>/<folder>`

## Channels (any topic)

Create channels in the dashboard (**Channels → New channel**). The files in `channels/` are starters
copied into each new account; `money-explained.yaml` is the first one. Nuria runs several channels
side by side (for example a normal channel, a quiz channel and a kids story channel).

### Channel types

| Type | What it makes | Look |
|---|---|---|
| **Normal channel** | any topic, from AI ideas | **Auto** (default): for each video Nuria reads the script and picks stock footage (things a camera can film), premium motion graphics (numbers and data) or whiteboard (how and why something works), with some variety. You can still pick a look per video. |
| **Quiz channel** | math and geography quizzes, easy to hard; viewers score themselves | whiteboard quiz: the question and options are drawn and read, then a pause, then the countdown, then the right answer turns green with one line of explanation. Every answer is worked out (math) or taken from map data (Natural Earth), never guessed; AI-written extra questions are checked by a second AI pass. |
| **Kids stories** | gentle picture-book stories with a lesson, with recurring characters | storybook: a new AI painting for each scene, read by one storyteller (characters do not talk in their own voices), read-along captions |

Settings per channel:

- **What the channel posts**: long videos + Shorts, or **Shorts only**.
- **Made for kids**: every upload is marked "made for kids" on YouTube (YouTube then turns off comments,
  the notification bell and personalised ads for those videos).
- **Long video days** (for example 3 a week) and **Shorts per long video** (cut from it, ending on a "watch
  the full video" card with its thumbnail).
- **Separate Shorts every day**: extra Shorts each written on their own topic (any channel type). Quiz Shorts
  are quick-fire rounds (3-second countdowns), never clips. Shorts-only channels make only these.
- **Narrator voice**: free Microsoft voices with the speed and pitch that suit the channel type
  (storytellers read slowly and warmly, quiz hosts are bright, explainers are clear). Press **Listen** to
  hear a sample before choosing, or type any other voice name.
- **Language**: English, **Hindi (everyday Hinglish)** or **Urdu (everyday Urdu with English)**. Hindi and Urdu are
  written the way people really talk, with the English words everybody uses, never formal textbook language
  (`tubepilot/languages.py`). Captions are in Roman letters, as people type. The Hindi or Urdu voice reads the
  same words in its own script, so it sounds natural, and its word timings are mapped back onto the captions.
  Quizzes are English for now.

### Thumbnail testing (every channel)

Each long video gets a few clearly different thumbnails: the same picture with the words in another place
or colour, and another picture. The words never cover more than about 40% of the image, and a quiz
thumbnail always shows a real question from the video, not yet answered, with a short tagline. After the
video is posted, Nuria shows each version on YouTube in turn, one day at a time (A B C, then C B A),
reads the click-through rate from YouTube Analytics (views per day when that is not available), keeps the
winner and remembers what this channel's audience clicks for the next videos.

## Music

Put royalty-free tracks you have the rights to in `music/` (YouTube Studio → Audio Library,
"no attribution required"). One is picked per video and mixed quietly under the voice.

## Staying monetizable

YouTube does not pay for mass-produced, repetitive content. Nuria is built with that in mind:
every video gets an original script with channel rules, nothing is published without your review,
and AI use is disclosed on upload. Keep reviewing what it makes.

## How the code is organised

| File | Job |
|---|---|
| `tubepilot/config.py` | accounts, per-account settings and keys, channel profiles |
| `tubepilot/llm.py` | free AI providers (Gemini → Groq → Ollama), picks current models automatically |
| `tubepilot/script.py` | story plan + script: hook, chapters, graphics, Shorts picks, title, tags |
| `tubepilot/tts.py` | voiceover with word timings (edge-tts, espeak-ng backup) |
| `tubepilot/stock.py` | finds and downloads free footage (Pexels, Pixabay) |
| `tubepilot/styles.py` | editing styles (documentary, punchy) |
| `tubepilot/graphics.py` | captions and motion graphics |
| `tubepilot/sfx.py` | generated sound effects |
| `tubepilot/human_voice.py` | optional human voice-over: teleprompter, clean-up, timing |
| `tubepilot/render.py` | the editor (FFmpeg) |
| `tubepilot/thumbnail.py` | thumbnail designer (layouts, versions) |
| `tubepilot/imagegen.py` | AI pictures (Gemini, Cloudflare Workers AI, Pollinations) |
| `tubepilot/pipeline.py` | runs all steps, saves progress, resumable; sends quiz, story and Short-only videos to their makers |
| `tubepilot/looks.py` | the Auto look: picks footage, motion or whiteboard from the script |
| `tubepilot/quiz.py` | quiz questions with worked-out answers (math) and map data (geography), titles, narration |
| `tubepilot/quizvideo.py` | makes quiz videos and quick-fire quiz Shorts (whiteboard) |
| `tubepilot/stories.py` | kids stories: series bible, story writing, AI paintings, storybook video and Shorts |
| `tubepilot/shortvideo.py` | a Short made on its own (daily Shorts and Shorts-only channels) |
| `tubepilot/thumbtest.py` | thumbnail testing on YouTube and what each channel's audience clicks |
| `tubepilot/animate/quizboard.py` | the quiz board: question, options, countdown, answer reveal |
| `tubepilot/server.py` | the dashboard's web server, login and API |
| `tubepilot/worker.py` | background renderer (one video at a time) and autopilot scheduler |
| `tubepilot/store.py` | channels, projects and ideas on disk, per account |
| `tubepilot/ideas.py` | AI idea generator |
| `tubepilot/youtube.py` | YouTube connect (OAuth) and resumable uploads |
| `tubepilot/instagram.py` | Instagram connect and Reels publishing |
| `tubepilot/publish.py` | connected accounts per channel, publish queue, temporary links for Instagram |
| `tubepilot/web/` | the dashboard interface (plain HTML/CSS/JS, no build step) |
| `deploy/` | server installer (`setup.sh`) and updater (`update.sh`) |

## Storage (automatic clean-up)

Videos are kept on the server only as long as they are needed. Nuria cleans up by itself, once an hour:
edit pieces are deleted right after each edit; a video's big files (video, preview, Shorts) are deleted a
set number of days after the video **and all its Shorts** are posted (Settings → Storage: 1, 3, 7, 14 or
30 days, or never; default 7). Rejected videos go the same way, and so do autopilot videos nobody
reviewed for 30 days. Shorts made on their own are cleaned once they are posted. The title, script,
thumbnail, YouTube links and stats stay, so analytics and learning keep working. The stock footage cache is
kept under 8 GB. When free space drops under 12 GB, posted videos are cleaned at once; under 6 GB autopilot
pauses. Settings → Storage shows how much each channel's plan keeps on disk at a time (three busy channels
need roughly 25-30 GB in all, including the system).
