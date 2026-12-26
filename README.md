# Automated YouTube Shorts Channel (Tech & AI)

End-to-end, daily scheduled automation that generates vertical **1080×1920 YouTube Shorts** about Tech & AI facts and tips and publishes them directly to your YouTube channel using **GitHub Actions**.

## Pipeline Overview

1. **Script & SEO Metadata (`src/script_generator.py`)** — Uses **Google Gemini** (`google-genai` SDK, default `gemini-3.5-flash-lite`) with structured JSON output to write a punchy 35–50s script, eyebrow badge, title, description, tags, hashtags (`#Shorts`), accent color, and B-roll search queries. Checks `state/history.json` so it never repeats past topics.
2. **Voiceover & Captions (`src/voiceover.py`)** — Synthesizes natural neural speech with free **Edge-TTS** (`WordBoundary` timestamps) and builds bold, high-contrast **ASS subtitles** with active-word highlighting in the Shorts safe zone.
3. **Vertical Visuals (`src/visuals.py`)** — Optionally downloads portrait stock clips from **Pexels** (`PEXELS_API_KEY`). If omitted or unavailable, generates a sleek dark animated tech background purely with **FFmpeg** (zero external assets required).
4. **Assembly & Validation (`src/video_builder.py`)** — Renders a `1080×1920`, `30fps`, `H.264/AAC` MP4 with an animated progress bar, loudness-normalized voiceover, optional subtle ambient chord bed, and `ffprobe` validation.
5. **YouTube Upload (`src/youtube_uploader.py`)** — Uploads via **YouTube Data API v3** using a resumable uploader with retry handling and OAuth2 refresh token credentials. Defaults to **Public** immediately (configurable to `unlisted`, `private`, or delayed `publishAt` scheduling).
6. **Cloud Schedule (`.github/workflows/daily-short.yml`)** — Runs daily at `13:00 UTC` (6:30 PM IST / 8:00 AM EST), saves the rendered Short as a 7-day workflow artifact, and commits updated `state/history.json` back to the repo.

---

## One-Time Setup Guide (~10 minutes)

### 1. Create a GitHub Repository & Push This Code
```bash
cd youtube-shorts-automation
git init
git add .
git commit -m "Initial YouTube Shorts automation pipeline"
git branch -M main
git remote add origin https://github.com/<your-username>/<your-repo>.git
git push -u origin main
```

### 2. Get a Free Gemini API Key
1. Open [Google AI Studio](https://aistudio.google.com/).
2. Click **Get API key** → **Create API key**.
3. Save it for the `GEMINI_API_KEY` GitHub Secret.

### 3. Enable YouTube Data API v3 & Get an OAuth Refresh Token
1. Open [Google Cloud Console](https://console.cloud.google.com/) and create a project.
2. Go to **APIs & Services → Library**, search for **YouTube Data API v3**, and click **Enable**.
3. Go to **APIs & Services → OAuth consent screen**:
   - Choose **External** (for personal Google accounts).
   - Add your Google account email under **Test users** (or publish the app if you want refresh tokens that don't expire every 7 days — see note below!).
   - Add the scope: `https://www.googleapis.com/auth/youtube.upload`.
4. Go to **APIs & Services → Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Desktop app**.
   - Download the JSON file as `client_secret.json` (never commit this file!).
5. Run the included helper **once on your local computer** (requires a browser):
   ```bash
   pip install -r requirements.txt
   python scripts/get_youtube_token.py client_secret.json
   ```
   It will open Google sign-in, ask you to pick your YouTube channel, and print:
   - `YOUTUBE_CLIENT_ID`
   - `YOUTUBE_CLIENT_SECRET`
   - `YOUTUBE_REFRESH_TOKEN`

> **Important YouTube Notes**
> - **Testing vs. Production OAuth:** While your Google Cloud OAuth consent screen is in **Testing** mode, refresh tokens expire after **7 days**. Move it to **In production** (you don't need verification for your own personal account/channel, just click *Advanced → Go to app*) so your refresh token stays valid long-term.
> - **API Quota & Public Uploads:** The default YouTube Data API quota is 10,000 units/day, and `videos.insert` costs 1,600 units (plenty for 1–6 daily Shorts). Unaudited API projects created after July 2020 may have uploads locked to **Private** until you pass YouTube's free [API Compliance Audit](https://support.google.com/youtube/contact/yt_api_form).

### 4. Add GitHub Secrets (Required)
Go to your GitHub repo → **Settings → Secrets and variables → Actions → Secrets → New repository secret**:

| Secret | Required | Description |
| --- | --- | --- |
| `GEMINI_API_KEY` | Yes | Google AI Studio API key |
| `YOUTUBE_CLIENT_ID` | Yes | From `scripts/get_youtube_token.py` |
| `YOUTUBE_CLIENT_SECRET` | Yes | From `scripts/get_youtube_token.py` |
| `YOUTUBE_REFRESH_TOKEN` | Yes | From `scripts/get_youtube_token.py` |
| `PEXELS_API_KEY` | No | Free key from [pexels.com/api](https://www.pexels.com/api/) for portrait stock B-roll |

### 5. Optional Channel Variables
Under **Settings → Secrets and variables → Actions → Variables**, you can customize without touching code:
- `CHANNEL_NAME` — Optional small handle/watermark below the top badge (e.g., `@YourChannel`)
- `CHANNEL_NICHE` — Customize topics (default: Tech & AI facts/tips)
- `GEMINI_MODEL` — Default `gemini-3.5-flash-lite` (can set `gemini-3.8-flash`)
- `TTS_VOICE` — Default `en-US-GuyNeural` (run `edge-tts --list-voices` for more)
- `TTS_RATE` — Default `+8%`
- `YOUTUBE_PRIVACY_STATUS` — Default `public` (`unlisted` or `private` also supported)
- `PUBLISH_DELAY_HOURS` — Default `0`; set e.g. `2` to upload private and schedule public 2h later
- `ENABLE_BACKGROUND_BED` — Default `true` (subtle ambient synth pad)

### 6. Test Before Going Live
In GitHub → **Actions → Daily YouTube Short → Run workflow**:
- Set **`dry_run: true`** first to render a full Short and download `youtube-short-<run>` artifact to review video, audio, and captions!
- Once happy, run with `dry_run: false` (or let the daily cron trigger automatically).

---

## Local Testing

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Offline test (no Gemini or YouTube keys needed)
python main.py --dry-run --mock-script

# Run with real Gemini key (still skips YouTube upload)
cp .env.example .env  # fill in GEMINI_API_KEY
python main.py --dry-run

# Run unit tests
pytest -v
```

Output lands in `build/latest_short.mp4` and `build/latest_metadata.json`.

---

## Changing the Daily Schedule
Edit the `cron` expression in `.github/workflows/daily-short.yml`:
```yaml
schedule:
  - cron: '0 13 * * *'  # UTC (13:00 UTC = 6:30 PM IST)
```
