# Roadmap

| Phase | What | Status |
|---|---|---|
| 1. Core engine | topic → story plan → script → voice (AI or yours) → footage → styled edit → thumbnail → Shorts | ✅ done |
| 2. Dashboard | Studio, Ideas, Review (incl. voice recording), Channels, Settings; login; background worker | ✅ done |
| 3. Research | YouTube Data API competitor scan, outlier videos, idea scoring | next |
| 4. Publishing | Connect YouTube + Instagram per channel, publish/schedule video, Shorts and Reels, AI disclosure, view counts | ✅ done |
| 5. Autopilot | separate accounts, per-channel schedule into the Review queue, timezone, Oracle server installer + guide | ✅ done |
| 6. Product | sign-up page, account admin, subscriptions (accounts and own keys already exist) | later |

## Hosting plan (all free)
- Oracle Cloud Always Free VM (4 ARM cores, 24 GB RAM, 200 GB disk) runs engine + dashboard 24/7.
- Free HTTPS address via DuckDNS + Caddy.
- Instagram downloads Reels from a temporary signed link on the server itself (no extra storage service).
- Not GitHub Actions: its terms limit it to software development work.

## Known limits
- YouTube can still keep an upload private (channel restrictions); TubePilot checks each upload and says so.
- Free AI tiers have daily limits; Groq is the automatic backup.
- True AI-generated video is not free; stock footage is used instead (plug-in point kept in `stock.py`).
