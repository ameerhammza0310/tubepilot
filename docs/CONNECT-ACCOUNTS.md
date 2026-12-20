# Connect YouTube and Instagram

Nuria posts for you through your own free "apps" at Google and Meta. You make them once
(about 30 minutes), paste four values into **Settings → Publishing**, then press **Connect**
on each channel. No coding.

Do this **after** Nuria runs on your server with its `https://` address
(see [SETUP-SERVER.md](SETUP-SERVER.md)). Both Google and Instagram send you back to that address.

First open **Settings → Publishing** in Nuria. It shows two **Redirect URIs**, for example:

```
https://ameer-studio.duckdns.org/api/connect/youtube/callback
https://ameer-studio.duckdns.org/api/connect/instagram/callback
```

Use the copy buttons; they must match exactly.

---

## Part A: YouTube (Google Cloud, free)

> Made these apps back when the tool was called TubePilot? Leave them as they are. The name in Google
> and Meta is only a label; it does not need to match.

1. Go to **console.cloud.google.com** and sign in with the Google account that owns your YouTube channel.
2. Top bar → project picker → **New project**. Name: `by Nuria`. **Create**, then make sure it is selected.
3. Search bar → **YouTube Data API v3** → **Enable**. Then search **YouTube Analytics API** → **Enable**
   (lets Nuria read how much of each video people watch, so it can learn what works).
4. Menu ☰ → **Google Auth Platform** (older screens: *APIs & Services → OAuth consent screen*) → **Get started**:
   - App name: `by Nuria`, support email: yours → **Next**
   - Audience: **External** → **Next**
   - Contact email: yours → **Next** → agree → **Create**
5. **Data Access** → **Add or remove scopes** → tick
   `.../auth/youtube.upload`, `.../auth/youtube.readonly` and `.../auth/yt-analytics.readonly` → **Update** → **Save**.
6. **Audience** → under *Publishing status* click **Publish app** → **Confirm**.
   This matters: while the app is in "Testing", Google disconnects you every 7 days.
   You don't need Google's verification for your own use; you will just see a
   "Google hasn't verified this app" screen when connecting (next part).
7. **Clients** → **Create client**:
   - Application type: **Web application**, name `by Nuria`
   - **Authorized redirect URIs** → **Add URI** → paste the **Google** redirect URI from Nuria
   - **Create**. Copy the **Client ID** and **Client secret**.
8. In Nuria: **Settings → Publishing** → paste them into *Google client ID* and *Google client secret* → **Save publishing settings**.
9. **Channels → your channel → YouTube → Connect**. Choose your account. On "Google hasn't verified this app"
   click **Advanced → Go to by Nuria (unsafe)**. It is your own app, so this is expected. Tick all the permissions → **Continue**.
   You land back in Nuria with "YouTube connected".

**Custom thumbnails:** YouTube only accepts them from phone-verified channels. Verify once at
**youtube.com/verify**.

### Public uploads

Google no longer needs an API audit for public uploads (YouTube API Services, December 2026), so
Nuria uploads with the privacy you pick (public by default). Right after each upload it asks
YouTube what it really set. If YouTube kept the video private anyway (YouTube Studio may say
"Locked as private": a channel restriction, or a project that still needs the audit), the publish
job says so and you press *Public* in YouTube Studio.

**Daily limit:** uploads have their own free allowance of 100 a day (1 unit each), separate from
the other API calls. A video plus its Shorts a day fits easily.

---

## Part B: Instagram (Meta, free)

Your Instagram account must be **Professional** (Creator or Business). In the Instagram app:
**Settings → Account type and tools → Switch to professional account**. A Facebook Page is not needed.

1. Go to **developers.facebook.com**, log in, and accept the developer terms if asked.
2. **My Apps → Create app**:
   - App name: `by Nuria` → **Next**
   - Use case: **Manage messaging & content on Instagram** → **Next**
   - Business: *I don't want to connect a business portfolio yet* → **Next** → **Create app**
3. In the app dashboard: **Use cases → Customize** (next to the Instagram use case) → **API setup with Instagram login**.
4. **Generate access tokens → Add account**: log in with your Instagram account.
   If it asks, accept the tester invite in Instagram: **Settings → Website permissions → Apps and websites → Tester invites → Accept**.
5. **Set up Instagram business login → Business login settings**:
   - **OAuth redirect URIs**: paste the **Instagram** redirect URI from Nuria → **Save**
6. On the same *API setup* page, copy the **Instagram app ID** and **Instagram app secret**
   (they are *not* the Meta App ID at the top of the dashboard).
7. In Nuria: **Settings → Publishing** → paste them into *Instagram app ID* and *Instagram app secret* → **Save**.
8. **Channels → your channel → Instagram → Connect** → log in → **Allow**.

Your app can stay in **Development** mode: that is enough to post to your own account.
(Selling Nuria to others later needs Meta's App Review; that is phase 6.)

Instagram stays connected for 60 days at a time, and Nuria renews that automatically
when you publish. If it ever says "permission expired", press **Connect** again.

---

## Publishing a video

1. Open the video in **Review**, watch it, press **Approve**.
2. Press **Publish** (or open the **Publish** tab).
3. Tick where each item goes: the long video to YouTube, each Short to YouTube Shorts and/or Instagram Reels.
4. **When**: *Now*, or a date and time (your timezone from Settings).
   *Release the Shorts one per day* spaces them out after the video, which keeps the channel active.
5. **Publish**. The **Posts** list shows progress, links, and later **views and likes** (*Refresh numbers*).

What Nuria sets for you on YouTube: title, description with chapters, tags, category
*Education*, "not made for kids", thumbnail, and **"altered or synthetic content: yes"** (YouTube
requires disclosing realistic AI content; it does not hurt monetization).

## If something goes wrong

| Message | Fix |
|---|---|
| `redirect_uri_mismatch` (Google) or "Invalid redirect" (Instagram) | The redirect URI in Google/Meta is not exactly the one in Nuria Settings. Copy it again. |
| "Access blocked: by Nuria has not completed the Google verification process" | Step A6: the app must be **published** (In production), and you clicked *Advanced → Go to by Nuria*. |
| Disconnected every 7 days | Step A6 was skipped. Publish the app, then Connect again. |
| "This is a personal Instagram account" | Switch it to Professional (top of Part B). |
| "Instagram needs your https:// address" | Open Nuria through `https://your-name.duckdns.org`, not the IP address. |
| "quotaExceeded" | YouTube's daily upload limit; press *Try again* tomorrow. |
| Thumbnail not set | Verify the channel at youtube.com/verify. |
