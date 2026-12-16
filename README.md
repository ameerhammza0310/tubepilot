# TubePilot

A free YouTube automation engine. Give it a topic and it makes a finished video:

**topic → AI script → natural voiceover → stock footage → edited video with captions → thumbnail → vertical Shorts**

Everything it uses is free: Gemini/Groq free AI tiers, edge-tts voices, Pexels/Pixabay footage, FFmpeg.
It does not need Claude to run.

> Status: **Phase 1 (core engine) done.** Next: dashboard, research, publishing, autopilot. See [docs/ROADMAP.md](docs/ROADMAP.md).

---

## What it makes (per topic)

| File | What it is |
|---|---|
| `video.mp4` | 1920×1080 long video (~8 min), word-by-word captions, music if you add some |
| `thumbnail.jpg` | 1280×720 thumbnail: best frame + big bold text |
| `short_1.mp4` … | 1080×1920 Shorts/Reels (under 58 s) made from the strongest parts |
| `project.json` | title, description, tags, footage credits, status |

Files are saved in `data/projects/<channel>/<date-topic>/`.

## Free keys you need

| Key | Where to get it (free) | Needed for |
|---|---|---|
| `GEMINI_API_KEY` | https://aistudio.google.com/apikey | Writing scripts (required for real videos) |
| `PEXELS_API_KEY` | https://www.pexels.com/api/ | Stock footage (strongly recommended) |
| `PIXABAY_API_KEY` | https://pixabay.com/api/docs/ | More stock footage (optional) |
| `GROQ_API_KEY` | https://console.groq.com/keys | Backup AI writer (optional) |

Copy `.env.example` to `.env` and paste the keys in. Never share `.env`.

## Run it (on the server)

```bash
sudo apt install -y ffmpeg espeak-ng python3-venv
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m tubepilot doctor
python -m tubepilot make "Why the dollar rules the world"
```

`doctor` shows what is installed and which keys are set. Without keys it still runs in **test mode**
(placeholder script, robot voice, plain backgrounds) so you can check the engine works.

If a run stops halfway, continue it: `python -m tubepilot make --resume data/projects/<channel>/<folder>`

## Channels (any topic)

Each channel is one small file in `channels/`. To start a channel on a new topic, copy
`channels/money-explained.yaml`, change the name, niche, audience, tone, rules, voice and colour,
then run with `--channel channels/your-file.yaml`.

## Music

Put royalty-free tracks you have the rights to in `music/` (YouTube Studio → Audio Library,
"no attribution required"). One is picked per video and mixed quietly under the voice.

## Staying monetizable

YouTube does not pay for mass-produced, repetitive content. TubePilot is built with that in mind:
every video gets an original script with channel rules, nothing is published without your review,
and AI use is disclosed on upload. Keep reviewing what it makes.

## How the code is organised

| File | Job |
|---|---|
| `tubepilot/config.py` | settings (.env) and channel profiles |
| `tubepilot/llm.py` | free AI providers (Gemini → Groq → Ollama), picks current models automatically |
| `tubepilot/script.py` | writes the video plan: scenes, footage searches, Shorts picks, title, tags |
| `tubepilot/tts.py` | voiceover with word timings (edge-tts, espeak-ng backup) |
| `tubepilot/stock.py` | finds and downloads free footage (Pexels, Pixabay) |
| `tubepilot/captions.py` | word-by-word captions |
| `tubepilot/render.py` | the editor (FFmpeg) |
| `tubepilot/thumbnail.py` | thumbnails |
| `tubepilot/pipeline.py` | runs all steps, saves progress, resumable |
