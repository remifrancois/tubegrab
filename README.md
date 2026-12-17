# Tubegrab

A local web UI for downloading YouTube videos and audio, built on [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [ffmpeg](https://ffmpeg.org/). Everything runs on your machine.

Built with [Amazon Ergo](https://www.aboutamazon.com/amazon-ergo) and [Kiro CLI](https://kiro.dev) v3.

- Formats: MP4, MKV (video + audio), MP3, M4A (audio only)
- Quality: Best, 4K, 1440p, 1080p, 720p, 480p, 360p (audio: Best, 320, 192, 128 kbps)
- Live streams and live replays (record now, or wait for a scheduled stream)
- Live time window: set a Start and End in Paris time (CET/CEST) to record only that slice, or a "stop after" duration (default 1 hour); see [Live recordings](#live-recordings)
- Paste cleaner: tracking and time parameters are stripped from pasted links
- Review step with size estimate, then **Confirm & download** or **Add to queue** (adds the video on hold, start it later)
- Live progress, history, library of downloaded files with an in-browser player, and live logs
- Queue control: **Add to queue** (on hold), **Start all**, **Pause / Resume**, automatic retries with an "attempt n/5" badge
- Optional embedded metadata, cover art, chapters and subtitles (needs an extra ffmpeg pass)
- Duplicate warning when a video is already in the library or the download list
- Library: sort (date, size, name), search, bulk delete, rename, total size, and an **Open in Finder** button that reveals the `videos` folder (macOS)
- Desktop notifications when a download finishes (browser permission, tab must be open), dark mode, remembered format and quality
- Keyboard: Ctrl/Cmd + Enter in the links box fetches the info
- Built for long downloads (see [Long downloads](#long-downloads))
- An **About** tab explaining MP4 vs MKV and estimated sizes per hour of video

## Requirements

- Python 3.9+ (standard library only, no pip packages)
- `yt-dlp` and `ffmpeg` (includes `ffprobe`) on your PATH
- Node.js 20.19+ or 22.12+ to build the frontend (required by Vite 8)

macOS (Homebrew):

```bash
brew install yt-dlp ffmpeg node
```

## Run

```bash
cd frontend && npm install && npm run build && cd ..
python3 app.py
```

Open http://127.0.0.1:8765

Files are saved in `./videos`, logs in `./logs/app.log` (entries older than 48 h are deleted automatically), and job and library state in `./data`.

### Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `PORT` | `8765` | HTTP port |
| `MAX_PARALLEL` | `2` | Simultaneous downloads |
| `MAX_AUTO_RETRIES` | `5` | Automatic retries per job on transient errors |
| `COOKIES_BROWSER` | (empty) | Browser whose cookies yt-dlp uses (`chrome`, `safari`, `firefox`, ...). Needed when YouTube answers "Sign in to confirm you're not a bot". macOS may ask for Keychain access |

```bash
PORT=9000 MAX_PARALLEL=1 COOKIES_BROWSER=chrome python3 app.py
```

### Frontend development

```bash
python3 app.py            # backend on :8765
cd frontend && npm run dev   # Vite on :5173, proxies /api to the backend
```

## Tests

```bash
python3 -m unittest -v        # backend tests (standard library only)
cd frontend && npm test       # URL cleaner and formatting tests
cd frontend && npm run build  # production build
```

## Live recordings

When a pasted link is live, the form shows a time window (Paris time, CET/CEST):

- **Start** (optional): a later time schedules the job ("Scheduled: starts at 09:00"); it waits, then records. Empty or already passed means record from now. Past parts of a live cannot be fetched
- **End** (optional): the recording stops and is saved automatically. An end earlier than the start means the next day
- **Stop after**: used when no End is set (15 min to 4 h, or no limit)
- **Stop & save** ends a recording at any time and keeps what was captured

Scheduled starts are kept in memory: if the server restarts before the start time, the job stays on hold and must be started manually.

## Long downloads

Downloads of several hours (for example 2h30, around 27 GB) are designed to survive problems:

- yt-dlp resumes from `.part` files, with many retries, a socket timeout and ranged requests
- A failed job is retried automatically (up to `MAX_AUTO_RETRIES`, with growing waits) unless the error is permanent (private video, unavailable, and so on)
- Interrupted downloads resume automatically when the server restarts. Live recordings cannot be resumed
- Stopping the server (Ctrl+C or SIGTERM) stops downloads cleanly; a leftover process from a crash is killed on the next start so two processes never write the same file
- Disk space is checked before starting (about twice the file size is needed while video and audio are merged) and during the download; a job is aborted when less than 1 GiB is free
- The finished file's duration is compared with the video's. If yt-dlp reused a truncated resumed download, the bad output and its source are deleted and the job is downloaded again (within `MAX_AUTO_RETRIES`), so a short file is never reported as done
- On macOS, `caffeinate` keeps the Mac from sleeping while a download runs

Press **Resume** on a failed or cancelled job to continue it, or **Pause** a running download and resume it later.

Note: embedding metadata, cover art or subtitles rewrites the finished file once with ffmpeg. For very large files this takes a few minutes and needs the same free space again; untick the option to skip it.

## Running as a macOS background service

A launchd agent (`local.youtube-downloader`) can keep the server running and restart it after a crash. Run only one instance: a second `python3 app.py` on the same port fails to bind, and the agent's restart then interrupts active downloads. To restart the server, use:

```bash
launchctl kickstart -k gui/$(id -u)/local.youtube-downloader
```

Do not start `app.py` by hand while the agent is loaded.

## Project layout

```
app.py              backend: HTTP + SSE API, job queue, yt-dlp/ffmpeg wrapper
frontend/           Vue 3 + Vue Router + Tailwind CSS 4, built with Vite into frontend/dist
  src/views/        Downloads, History, Library, Logs, About
  src/components/   download form, job card, player, modals (delete, rename)
  src/composables/  shared store (jobs, files, notifications, saved preferences), theme
  public/theme.js   applies dark mode before the app renders
docs/               audit.md (improvement audit and status)
data/               jobs.json and library.json (created at runtime)
videos/             downloaded files (created at runtime)
logs/               app.log (created at runtime)
```

## Security

The server binds to `127.0.0.1` only and has **no authentication**. It rejects requests whose `Host` or `Origin` is not local. Do not expose it to a network or the internet.

## Legal

Download only content you have the right to download. Respect YouTube's Terms of Service and copyright law.
