#!/usr/bin/env python3
"""Tubegrab - local YouTube downloader backend (yt-dlp + ffmpeg).

Standard library only. Serves the built Vue app from ./frontend/dist and a
JSON/SSE API under /api. Files are saved in ./videos, logs in ./logs/app.log.

Run:  python3 app.py            ->  http://127.0.0.1:8765
"""
import json
import mimetypes
import os
import queue
import re
import shutil
import signal
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import unquote, urlparse

HOST = "127.0.0.1"  # local only - the app has NO authentication
PORT = int(os.environ.get("PORT", "8765"))
BASE = Path(__file__).resolve().parent
VIDEO_DIR = BASE / "videos"
LOG_DIR = BASE / "logs"
LOG_FILE = LOG_DIR / "app.log"
DIST = BASE / "frontend" / "dist"
VIDEO_DIR.mkdir(exist_ok=True)
LOG_DIR.mkdir(exist_ok=True)

os.environ["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + os.environ.get("PATH", "")
YTDLP = shutil.which("yt-dlp")

URL_RE = re.compile(r"^https?://(www\.|m\.|music\.)?(youtube\.com|youtu\.be)/\S+$")
ID_RE = re.compile(r"(?:v=|youtu\.be/|/shorts/|/live/|/embed/)([\w-]{11})")
VIDEO_QUALITIES = {"best": None, "2160": 2160, "1440": 1440, "1080": 1080,
                   "720": 720, "480": 480, "360": 360}
AUDIO_QUALITIES = {"best": "0", "320": "320K", "192": "192K", "128": "128K"}
FORMATS = ("mp4", "mkv", "mp3", "m4a")
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
LIVE_MODES = ("record", "wait")   # record = capture a live stream now; wait = wait for a scheduled one
LOG_RETENTION_HOURS = 48
FFMPEG = shutil.which("ffmpeg")
MAX_PARALLEL = int(os.environ.get("MAX_PARALLEL", "2"))   # simultaneous downloads
STATE_DIR = BASE / "data"
STATE_FILE = STATE_DIR / "jobs.json"                        # jobs survive restarts
LIB_FILE = STATE_DIR / "library.json"                       # local database of downloaded files
FFPROBE = shutil.which("ffprobe")
ACTIVE_STATES = ("queued", "fetching", "downloading", "processing")

# --- robustness for very long / very large downloads (e.g. 2h30 ≈ 27 GB) ---
MIN_FREE_BYTES = 2 * 1024 ** 3     # refuse to start (or abort) when the disk gets this low
MAX_AUTO_RETRIES = int(os.environ.get("MAX_AUTO_RETRIES", "5"))   # job-level retries on transient errors
RETRY_BACKOFF_S = 30               # wait 30 s, 60 s, 90 s ... between automatic retries
CAFFEINATE = shutil.which("caffeinate")   # macOS: keep the Mac awake while a download runs
PERMANENT_ERR_RE = re.compile(
    r"video unavailable|private video|sign in|members[- ]only|copyright|has been removed|"
    r"not available in your country|requested format is not available|age[- ]restricted|"
    r"unsupported url|no space left|disk full|not enough disk", re.I)
shutting_down = False
SUBS_RE = re.compile(r"[A-Za-z0-9*.,_-]{1,60}")   # yt-dlp --sub-langs value: en,fr.* ...
MEDIA_EXTS = {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".mp3", ".m4a", ".opus", ".ogg", ".wav", ".flac", ".aac"}

jobs = {}        # id -> public job dict
procs = {}       # id -> Popen (internal)
jobs_lock = threading.Lock()
state_lock = threading.Lock()   # serializes job-state snapshots and atomic writes
version = 0      # bumped on every job change; SSE clients wait on `changed`
changed = threading.Condition()
log_lock = threading.Lock()
work_q = queue.Queue()
_next_id = 1
library = {}      # filename -> metadata entry (persisted in data/library.json)
lib_lock = threading.Lock()
probing = set()

PROGRESS_RE = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")
SIZE_RE = re.compile(r"of\s+~?\s*(\S+)")
SPEED_RE = re.compile(r"at\s+(\S+/s)")
ETA_RE = re.compile(r"ETA\s+(\S+)")
FFMPEG_STAT_RE = re.compile(r"size=\s*(\d+)\s*(\w+)\s+time=(\d+):(\d+):(\d+(?:\.\d+)?)\s+bitrate=\s*(\S+)")
FFMPEG_SPEEDX_RE = re.compile(r"speed=\s*([\d.]+)x")


def human_bytes(n):
    for u in ("B", "KiB", "MiB", "GiB"):
        if n < 1024 or u == "GiB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg.rstrip()}\n"
    with log_lock, LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line)


def notify():
    global version
    with changed:
        version += 1
        changed.notify_all()


def update(job, **kw):
    with jobs_lock:
        job.update(kw)
    notify()


def free_bytes():
    return shutil.disk_usage(VIDEO_DIR).free


@lru_cache(maxsize=1)
def ytdlp_version():
    if not YTDLP:
        return ""
    try:
        r = subprocess.run([YTDLP, "--version"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip()[:40] if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def kill_group(pid, sig=signal.SIGTERM):
    """Signal a download and its children (ffmpeg). Jobs run in their own session, pgid == pid."""
    try:
        os.killpg(pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def kill_orphan(pid):
    """A download left over from a previous server run (crash / kill -9) must not keep writing."""
    try:
        cmd = subprocess.run(["ps", "-p", str(int(pid)), "-o", "command="],
                             capture_output=True, text=True).stdout
    except (OSError, ValueError):
        return False
    if "yt-dlp" not in cmd:
        return False
    kill_group(int(pid))
    return True


def keep_awake(pid):
    """Prevent idle sleep until the download process exits (a 2h30 video takes a while)."""
    if CAFFEINATE:
        try:
            subprocess.Popen([CAFFEINATE, "-i", "-s", "-w", str(pid)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass


PARIS = ZoneInfo("Europe/Paris")   # CET in winter, CEST in summer
TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def resolve_window(start_s, end_s):
    """Turn 'HH:MM' strings (Paris time, either optional) into epoch seconds (start_at, end_at); 0 = unset.
    A start that has already passed means 'start now'; an end at or before the start is the next day."""
    now = datetime.now(PARIS)

    def at(s):
        h, m = map(int, s.split(":"))
        return now.replace(hour=h, minute=m, second=0, microsecond=0)

    start = at(start_s) if start_s else None
    end = at(end_s) if end_s else None
    if start and start <= now:
        start = None   # already passed: record from now
    if end:
        floor = start or now
        if end <= floor:
            if start_s and not start and end <= now and at(start_s) < end:
                raise ValueError("That time window has already ended")
            end += timedelta(days=1)
    return (start.timestamp() if start else 0), (end.timestamp() if end else 0)


COOKIES_BROWSER = os.environ.get("COOKIES_BROWSER", "").strip()   # e.g. chrome, safari, firefox
COOKIE_ARGS = ["--cookies-from-browser", COOKIES_BROWSER] if COOKIES_BROWSER else []


def build_cmd(url, fmt, quality, live_mode=None, embed=False, subs=""):
    cmd = [YTDLP, *COOKIE_ARGS, "--newline", "--no-playlist", "--restrict-filenames", "--no-simulate", "--no-quiet",
           "--print", "before_dl:META\t%(title)s\t%(uploader)s\t%(duration_string)s\t%(duration)s"
                      "\t%(filesize,filesize_approx)s",
           "--print", "after_move:FILE\t%(filepath)s",
           "-P", str(VIDEO_DIR), "-o", "%(title).150B [%(id)s].%(ext)s",
           # resume from the .part file and ride out network drops instead of failing
           "--continue", "--retries", "50", "--fragment-retries", "50", "--file-access-retries", "10",
           "--socket-timeout", "30",
           "--retry-sleep", "http:exp=1:60", "--retry-sleep", "fragment:exp=1:60"]
    if not live_mode:
        cmd += ["--http-chunk-size", "10M"]   # small ranged requests: no YouTube throttling, cheap resume
        if embed:   # tags, chapters and cover art written into the file (one extra ffmpeg pass)
            cmd += ["--embed-metadata", "--embed-chapters", "--embed-thumbnail"]
        if subs and fmt in ("mp4", "mkv"):
            cmd += ["--sub-langs", subs, "--embed-subs"]   # implies writing them; temp files are removed
    if live_mode:
        # Live recording: use ffmpeg so that "Stop & save" can finalize cleanly.
        cmd += ["--downloader", "ffmpeg", "--hls-use-mpegts"]
        if live_mode == "wait":
            cmd += ["--wait-for-video", "30"]
    if fmt in ("mp3", "m4a"):
        if live_mode:
            cmd += ["-f", "ba/b"]
        else:
            cmd += ["-f", "ba/b", "-x", "--audio-format", fmt,
                    "--audio-quality", AUDIO_QUALITIES[quality]]
    else:
        res = VIDEO_QUALITIES[quality]
        sort = (f"res:{res}," if res else "res,") + "fps"
        sort += ",ext:mp4:m4a" if fmt == "mp4" else ",vcodec,acodec"
        if live_mode:  # live HLS formats are muxed (video+audio in one stream)
            cmd += ["-f", "b/bv*+ba", "-S", sort]
        else:
            cmd += ["-f", "bv*+ba/b", "-S", sort, "--merge-output-format", fmt]
    return cmd + ["--", url]


def finalize_recording(job):
    """After 'Stop & save': make sure a playable final file exists in /videos."""
    dest = Path(job.get("_dest") or "")
    if not dest.name:
        return False
    part = dest.with_name(dest.name + ".part")
    src = dest if (dest.exists() and dest.stat().st_size > 0 and not part.exists()) else (
        part if part.exists() and part.stat().st_size > 0 else None)
    if src is None:
        return False
    fmt = job["format"]
    out = dest.with_suffix("." + fmt)
    if not FFMPEG:
        return False
    tmp = out.with_name("tmp_" + out.name)
    if fmt == "mp3":
        args = ["-vn", "-c:a", "libmp3lame", "-q:a", "0"] if job["quality"] == "best" \
            else ["-vn", "-c:a", "libmp3lame", "-b:a", AUDIO_QUALITIES[job["quality"]]]
    elif fmt == "m4a":
        bitrate = "256k" if job["quality"] == "best" else AUDIO_QUALITIES[job["quality"]].lower()
        args = ["-vn", "-c:a", "aac", "-b:a", bitrate]
    else:
        args = ["-c", "copy"]
    muxer = {"mp4": "mp4", "mkv": "matroska", "mp3": "mp3", "m4a": "ipod"}[fmt]
    # The recording is raw MPEG-TS even when named .mp4: remux into the real container.
    r = subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(src), *args,
                        "-f", muxer, str(tmp)], capture_output=True, text=True)
    if r.returncode != 0 or not tmp.exists():
        log(f"[job {job['id']}] finalize failed: {r.stderr.strip()[-200:]}")
        tmp.unlink(missing_ok=True)
        return False
    tmp.replace(out)
    job["_file"] = out.name
    if src != out:
        src.unlink(missing_ok=True)
    log(f"[job {job['id']}] saved recording as {out.name}")
    return True


def run_job(job):
    jid = job["id"]
    live_mode = job.get("live_mode")
    cmd = build_cmd(job["url"], job["format"], job["quality"], live_mode,
                    job.get("embed", False), job.get("subs", ""))
    log(f"[job {jid}] START {' '.join(cmd[1:])}")
    streams, stream_idx = 1, 0
    audio_only = job["format"] in ("mp3", "m4a")
    timer = None
    with jobs_lock:
        # cancel_job() may have run while the worker was claiming this job. Do not let a cancelled
        # job spawn yt-dlp, and keep the lock until the process is registered so cancel sees it.
        if job["status"] not in ("queued", "fetching") or jid in procs:
            return
        job.update(status="fetching", stage="Waiting for the stream" if live_mode == "wait"
                   else "Fetching video info", started=time.time())
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, bufsize=1, start_new_session=True,
                             # a server launched in the background inherits SIGINT=ignored, which would
                             # make "Stop & save" a no-op
                             preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
                             env={**os.environ, "PYTHONUNBUFFERED": "1"})
        procs[jid] = p
        job["_pid"] = p.pid
        job.pop("_abort", None)
    notify()
    keep_awake(p.pid)
    last_push = 0.0
    last_disk = 0.0
    err_lines = []
    for raw in p.stdout:
        line = raw.strip()
        if not line:
            continue
        if job.get("_pausing"):   # pause requested before/while the process started
            kill_group(p.pid)
        if time.time() - last_disk > 15:   # guard the disk during multi-hour downloads
            last_disk = time.time()
            if free_bytes() < MIN_FREE_BYTES // 2:
                job["_abort"] = "Disk full: less than 1 GiB free. Free up space, then press Resume."
                kill_group(p.pid)
        if line.startswith("META\t"):
            parts = line.split("\t")
            parts += [""] * (6 - len(parts))
            try:
                job["_duration_s"] = float(parts[4])
            except ValueError:
                job["_duration_s"] = 0.0
            update(job, title=parts[1], uploader=parts[2],
                   duration="" if parts[3] == "NA" else parts[3])
            try:
                expected = int(float(parts[5]))
            except ValueError:
                expected = 0
            if expected:
                job["_expected_size"] = expected
            # Merging video+audio needs room for the finished file next to the two streams.
            already = sum(f.stat().st_size for f in partial_files(job) if f.exists())
            need = max(expected - already, 0) * (2 if job["format"] in ("mp4", "mkv") else 1) \
                + MIN_FREE_BYTES
            if free_bytes() < need:
                job["_abort"] = (f"Not enough disk space: about {human_bytes(need)} needed, "
                                 f"{human_bytes(free_bytes())} free.")
                log(f"[job {jid}] {job['_abort']}")
                kill_group(p.pid)
            continue
        if line.startswith("FILE\t"):
            job["_file"] = os.path.basename(line.split("\t", 1)[1].strip())
            remember_artifact(job, job["_file"])
            continue
        m = re.search(r"Downloading \d+ format\(s\): (\S+)", line)
        if m:
            streams = len(m.group(1).split("+"))
        if line.startswith("[download] Destination:"):
            stream_idx += 1
            job["_dest"] = line.split("Destination:", 1)[1].strip()
            remember_artifact(job, job["_dest"])
            if live_mode:
                label = "Recording live"
                limit = (job["end_at"] - time.time()) if job.get("end_at") else job.get("max_minutes", 0) * 60
                if limit and timer is None:
                    timer = threading.Timer(max(limit, 1), stop_job, [jid])
                    timer.daemon = True
                    timer.start()
            elif audio_only or (streams == 2 and stream_idx == 2):
                label = "Downloading audio"
            else:
                label = "Downloading video"
            update(job, status="downloading", stage=label, percent=job["percent"])
        elif line.startswith("[download]") and (pm := PROGRESS_RE.search(line)):
            pct = float(pm.group(1))
            if streams == 2:
                overall = (pct * 0.92 if stream_idx <= 1 else 92 + pct * 0.08)
            else:
                overall = pct
            sz, sp, eta = SIZE_RE.search(line), SPEED_RE.search(line), ETA_RE.search(line)
            now = time.time()
            if now - last_push > 0.25 or pct >= 100:  # throttle UI pushes
                last_push = now
                update(job, status="downloading", percent=round(min(overall, 99.9), 1),
                       stream_percent=pct, size=sz.group(1) if sz else job["size"],
                       speed=sp.group(1) if sp else "", eta=eta.group(1) if eta else "")
            continue  # don't flood the log with progress lines
        elif (lm := FFMPEG_STAT_RE.search(line)):
            # ffmpeg-based download (live streams and live replays): no "%" from yt-dlp
            now = time.time()
            if now - last_push > 0.5:
                last_push = now
                size_b = int(lm.group(1)) * {"KiB": 1024, "MiB": 1024 ** 2, "GiB": 1024 ** 3}.get(lm.group(2), 1)
                media_s = int(lm.group(3)) * 3600 + int(lm.group(4)) * 60 + float(lm.group(5))
                total_s = job.get("_duration_s") or 0
                sx = FFMPEG_SPEEDX_RE.search(line)
                kw = dict(status="downloading", size=human_bytes(size_b), speed=lm.group(6),
                          elapsed=f"{int(media_s // 3600)}:{int(media_s % 3600 // 60):02d}:{int(media_s % 60):02d}")
                if live_mode or not total_s:
                    kw.update(stage="Recording live" if live_mode else "Downloading stream",
                              indeterminate=True)
                else:
                    kw.update(stage="Downloading", indeterminate=False,
                              percent=round(min(media_s / total_s * 100, 99.9), 1))
                    if sx and float(sx.group(1)) > 0:
                        rem = max(total_s - media_s, 0) / float(sx.group(1))
                        kw["eta"] = f"{int(rem // 60):02d}:{int(rem % 60):02d}"
                update(job, **kw)
            continue
        elif line.startswith(("frame=", "size=", "Press [q]")) or "] Opening '" in line \
                or line.startswith("Last message repeated"):
            continue  # ffmpeg chatter
        elif line.startswith(("[Merger]", "[ExtractAudio]", "[VideoConvertor]", "[Metadata]",
                              "[EmbedThumbnail]", "[EmbedSubtitle]", "[ThumbnailsConvertor]",
                              "[ModifyChapters]", "[FixupM4a]", "[FixupM3u8]")):
            update(job, status="processing", stage="Processing with ffmpeg (merge, tags, cover)",
                   percent=99.9, speed="", eta="")
        if line.startswith("ERROR"):
            err_lines.append(line)
        log(f"[job {jid}] {line}")
    rc = p.wait()
    if timer:
        timer.cancel()
    with jobs_lock:
        procs.pop(jid, None)
    if shutting_down:
        return  # server is stopping: keep the job's state, it is resumed automatically on next start
    job.pop("_pid", None)
    if job.pop("_pausing", None) and job["status"] != "cancelled":
        # Paused: the process was stopped, the .part files stay; "Resume" continues from them.
        update(job, status="paused", stage="Paused", speed="", eta="")
        log(f"[job {jid}] PAUSED")
    elif job["status"] == "cancelled":
        log(f"[job {jid}] CANCELLED")
    elif job.get("_abort"):
        update(job, status="error", stage="Failed", speed="", eta="", finished=time.time(),
               error=job["_abort"])
        log(f"[job {jid}] FAILED ({job['_abort']})")
    elif live_mode and (job.get("_stopping") or rc == 0):
        update(job, status="processing", stage="Finalizing recording", speed="")
        ok = finalize_recording(job)
        if ok:
            lib_add_from_job(job)
            update(job, status="done", stage="Recording saved", percent=100.0, speed="", eta="",
                   finished=time.time())
            log(f"[job {jid}] FINISHED (live recording saved)")
        else:
            update(job, status="error", stage="Failed", speed="", finished=time.time(),
                   error="Could not finalize the recording")
            log(f"[job {jid}] FAILED (finalize)")
    elif rc == 0 and not live_mode and (problem := output_too_short(job)):
        # yt-dlp reported success, but the output is missing, unreadable, or shorter than the video
        # (a resumed download was truncated and reused). Remove only this job's artifacts and retry.
        removed = remove_job_artifacts(job)
        job.pop("_file", None)
        job.pop("_dest", None)
        attempts = job.get("_attempts", 0) + 1
        job["_attempts"] = attempts
        log(f"[job {jid}] INVALID output ({problem}), deleted {removed} file(s)")
        if attempts <= MAX_AUTO_RETRIES:
            update(job, status="queued", speed="", eta="", error="", retry=attempts,
                   max_retries=MAX_AUTO_RETRIES, percent=0.0,
                   stage=f"Output problem ({problem}), re-downloading (attempt {attempts}/{MAX_AUTO_RETRIES})")
            t = threading.Timer(RETRY_BACKOFF_S * attempts, work_q.put, args=(jid,))
            t.daemon = True
            t.start()
        else:
            update(job, status="error", stage="Failed", speed="", eta="", finished=time.time(),
                   error=f"Downloaded output failed validation: {problem}")
            log(f"[job {jid}] FAILED (invalid output: {problem})")
    elif rc == 0:
        update(job, status="done", stage="Completed", percent=100.0, speed="", eta="",
               finished=time.time())
        lib_add_from_job(job)
        log(f"[job {jid}] FINISHED")
    else:
        msg = (err_lines[-1] if err_lines else f"yt-dlp exited with code {rc}")[:300]
        attempts = job.get("_attempts", 0)
        if time.time() - (job.get("started") or time.time()) > 600:
            attempts = 0  # the run made real progress for 10+ min: don't burn the retry budget
        if not live_mode and attempts < MAX_AUTO_RETRIES and not PERMANENT_ERR_RE.search(msg):
            # transient problem (network drop, expired stream URL, 5xx...): resume from the .part file
            attempts += 1
            delay = RETRY_BACKOFF_S * attempts
            job["_attempts"] = attempts
            update(job, status="queued", speed="", eta="", error="", retry=attempts,
                   max_retries=MAX_AUTO_RETRIES,
                   stage=f"Problem, retrying in {delay}s (attempt {attempts}/{MAX_AUTO_RETRIES})")
            log(f"[job {jid}] RETRY {attempts}/{MAX_AUTO_RETRIES} in {delay}s after: {msg}")
            t = threading.Timer(delay, work_q.put, args=(jid,))
            t.daemon = True
            t.start()
        else:
            update(job, status="error", stage="Failed", speed="", eta="", finished=time.time(),
                   error=msg)
            log(f"[job {jid}] FAILED (exit {rc})")


def worker():
    while True:
        jid = work_q.get()
        job = None
        try:
            with jobs_lock:  # atomic claim so two workers never run the same job
                job = jobs.get(jid)
                if job and job["status"] == "queued":
                    busy = job["video_id"] and any(
                        o is not job and o["video_id"] == job["video_id"]
                        and o["status"] in ("fetching", "downloading", "processing")
                        for o in jobs.values())
                    if busy:
                        # Same video already downloading (another format / duplicate): wait, so the
                        # two jobs never share .part, thumbnail or subtitle files.
                        t = threading.Timer(5, work_q.put, args=(jid,))
                        t.daemon = True
                        t.start()
                        job = None
                    else:
                        job["status"] = "fetching"
                        job["_run_active"] = True
                else:
                    job = None
            if job:
                run_job(job)
        except Exception as e:  # noqa: BLE001
            if job:
                update(job, status="error", stage="Failed", error=repr(e)[:300])
            log(f"[job {jid}] EXCEPTION {e!r}")
        finally:
            if job:
                with jobs_lock:
                    job["_run_active"] = False
            work_q.task_done()


def output_too_short(job):
    """Return a problem with a successful job's output, or None when it is usable.

    yt-dlp can report success after reusing a truncated resumed download. Comparing the output
    duration with the expected one catches that case. Missing and unreadable outputs also fail
    closed instead of being recorded as completed.
    """
    name = job.get("_file")
    if not name:
        return "no output file was recorded"
    path = VIDEO_DIR / name
    if not path.is_file():
        return "the output file is missing"
    expected = job.get("_duration_s") or 0
    if not expected or not FFPROBE:
        return None   # nothing to compare against / no validator available
    info = probe_file(path)
    if not info:
        return "ffprobe could not read the output"
    got = info.get("duration_s") or 0
    if not got:
        return "the output duration is unavailable"
    if got < expected * 0.95 - 5:
        return f"{human_duration(got)} of {human_duration(expected)}"
    return None


def human_duration(s):
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def partial_files(job):
    """Unfinished leftovers of a job (.part / .ytdl / per-stream intermediates)."""
    vid = job.get("video_id")
    if not vid:
        return []
    out = []
    for f in VIDEO_DIR.iterdir():
        if f"[{vid}]" in f.name and f.is_file() and (
                f.name.endswith((".part", ".ytdl", ".vtt", ".srt", ".webp", ".jpg", ".png"))
                or ".part-Frag" in f.name
                or re.search(r"\.f\d+\.\w+$", f.name) or f.name.startswith("tmp_")):
            out.append(f)
    return out


def remember_artifact(job, path):
    """Record an output path reported by yt-dlp so cleanup never guesses by video ID."""
    name = os.path.basename(path or "")
    if not name:
        return
    artifacts = job.setdefault("_artifacts", [])
    if name not in artifacts:
        artifacts.append(name)


def job_artifact_files(job):
    """Files belonging to this job: yt-dlp destinations plus their temporary sidecars.

    Never glob every media file with the same [video_id]: another completed download of the
    same video may use a different container and must survive this job's cleanup.
    """
    names = list(job.get("_artifacts") or [])
    if job.get("_file"):
        names.append(job["_file"])
    if not names:
        return set(partial_files(job))   # jobs created before per-job manifests existed
    out = set()
    meta_exts = {".jpg", ".jpeg", ".png", ".webp", ".vtt", ".srt", ".ytdl", ".part"}
    for name in names:
        p = VIDEO_DIR / os.path.basename(name)
        base = p.with_suffix("").name + "."
        out.add(p)
        out.add(Path(str(p) + ".part"))
        out.add(Path(str(p) + ".ytdl"))
        out.add(VIDEO_DIR / ("tmp_" + p.name))
        for f in VIDEO_DIR.iterdir():
            if not f.is_file() or not f.name.startswith(base):
                continue
            if f.suffix.lower() in meta_exts or re.search(r"\.f\d+\.[^.]+$", f.name) \
                    or ".part-Frag" in f.name or f.name.startswith("tmp_"):
                out.add(f)
    return out


def remove_job_artifacts(job):
    """Delete only this job's outputs, never another library entry with the same video ID."""
    current = job.get("_file")
    removed = 0
    for f in job_artifact_files(job):
        if not f.is_file():
            continue
        with lib_lock:
            protected = f.name in library and f.name != current
        if protected:
            continue
        f.unlink(missing_ok=True)
        removed += 1
    return removed


def retry_job(jid):
    """Re-queue an unfinished job in place; yt-dlp resumes partial downloads."""
    with jobs_lock:
        job = jobs.get(jid)
        if not job or job["status"] not in ("error", "cancelled"):
            return None
        if job.get("_run_active") or jid in procs:
            return None   # the old yt-dlp process is still being reaped; retry in a moment
        job.update(status="queued", stage="Waiting in queue", error="", speed="", eta="",
                   elapsed="", finished=None, started=None, indeterminate=False)
        job.pop("_stopping", None)
        job.pop("_abort", None)
        job["_attempts"] = 0
        job["retry"] = 0
    log(f"[job {jid}] RESTARTED")
    work_q.put(jid)
    notify()
    return job


def delete_job(jid, remove_files=True):
    with jobs_lock:
        job = jobs.get(jid)
        if not job or job["status"] in ACTIVE_STATES:
            return False
        del jobs[jid]
    removed = 0
    if remove_files and job["status"] != "done":
        removed = remove_job_artifacts(job)
    log(f"[job {jid}] DELETED (removed {removed} partial file(s))")
    notify()
    return True


def save_state():
    # Serialize one consistent snapshot under the lock; concurrent writers are ordered so an
    # older snapshot can never replace a newer one.
    with state_lock:
        with jobs_lock:
            payload = json.dumps({"next_id": _next_id, "jobs": list(jobs.values())})
        STATE_DIR.mkdir(exist_ok=True)
        tmp = STATE_FILE.with_name(f".{STATE_FILE.name}.{os.getpid()}.tmp")
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(STATE_FILE)


def load_state():
    """Restore jobs. Downloads that were running when the server stopped are resumed
    automatically (yt-dlp continues from the .part files). Live recordings cannot be resumed."""
    global _next_id
    resume = []
    if not STATE_FILE.exists():
        return resume
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except ValueError:
        return resume
    _next_id = max(int(data.get("next_id", 1)), 1)
    killed = False
    for j in data.get("jobs", []):
        pid = j.pop("_pid", None)
        for key in ("_run_active", "_pausing", "_stopping", "_abort"):
            j.pop(key, None)
        if pid and j["status"] in ACTIVE_STATES:
            killed = kill_orphan(pid) or killed   # never let two processes write the same .part
        if j["status"] in ACTIVE_STATES:
            if j.get("live"):
                j.update(status="error", stage="Interrupted", speed="", eta="", finished=time.time(),
                         error="Interrupted (the server was restarted). Live recordings cannot be resumed.")
            else:
                j.update(status="queued", stage="Resuming after restart", speed="", eta="", error="")
                resume.append(j["id"])
        jobs[j["id"]] = j
        _next_id = max(_next_id, j["id"] + 1)
    if killed:
        time.sleep(2)  # let the old process release its files
    return sorted(resume)


def shutdown():
    """Stop cleanly: terminate downloads (they are resumed on next start) and persist state."""
    global shutting_down
    shutting_down = True
    with jobs_lock:
        running = list(procs.values())
    for p in running:
        kill_group(p.pid)
    for p in running:
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            kill_group(p.pid, signal.SIGKILL)
    try:
        save_state()
    except Exception as e:  # noqa: BLE001
        print("save failed:", e, flush=True)


def state_saver():
    last = -1
    while True:
        with changed:
            changed.wait(timeout=5)
            cur = version
        if cur != last:
            last = cur
            try:
                save_state()
            except Exception as e:  # noqa: BLE001
                print("save failed:", e, flush=True)
        time.sleep(2)


def add_job(url, fmt, quality, live_mode=None, hold=False, meta=None, embed=False, subs="", max_minutes=0,
            start_at=0, end_at=0):
    """Create a job. With hold=True it is only added to the list ("On hold") until start_job()."""
    global _next_id
    m = ID_RE.search(url)
    meta = meta or {}
    with jobs_lock:
        jid = _next_id
        _next_id += 1
        jobs[jid] = {"id": jid, "url": url, "video_id": m.group(1) if m else "",
                     "format": fmt, "quality": quality,
                     "status": "held" if hold else "queued",
                     "stage": "On hold: press Start when you are ready" if hold else "Waiting in queue",
                     "title": meta.get("title", ""), "uploader": meta.get("uploader", ""),
                     "duration": meta.get("duration", ""), "percent": 0.0, "stream_percent": 0.0,
                     "size": "", "speed": "", "eta": "", "error": "",
                     "live": bool(live_mode), "live_mode": live_mode or "", "elapsed": "",
                     "indeterminate": False, "embed": bool(embed), "subs": subs or "",
                     "max_minutes": int(max_minutes) if live_mode else 0,
                     "start_at": start_at if live_mode else 0, "end_at": end_at if live_mode else 0,
                     "retry": 0, "max_retries": MAX_AUTO_RETRIES,
                     "created": time.time(), "started": None, "finished": None}
        job = jobs[jid]
    log(f"[job {jid}] {'HELD' if hold else 'QUEUED'} {url} fmt={fmt} quality={quality} "
        f"live={live_mode or '-'} embed={bool(embed)} subs={subs or '-'}")
    if live_mode and start_at and start_at > time.time():
        with jobs_lock:
            job.update(status="held", stage="Scheduled: starts at "
                       + datetime.fromtimestamp(start_at, PARIS).strftime("%H:%M (Paris time)"))
        t = threading.Timer(start_at - time.time(), lambda: start_job(jid) if jobs.get(jid, {}).get("status") == "held" else None)
        t.daemon = True
        t.start()
    elif not hold:
        work_q.put(jid)
    notify()
    return job


def start_job(jid):
    """Release a held job into the queue, or resume a paused one."""
    with jobs_lock:
        job = jobs.get(jid)
        if not job or job["status"] not in ("held", "paused"):
            return False
        was = job["status"]
        job.update(status="queued", stage="Waiting in queue", retry=0)
        job["_attempts"] = 0
        if job.get("live_mode"):
            # A manual start means "record now". Rebase a stale schedule so a restart or a late
            # click never produces a one-second recording against an end time already in the past.
            now = time.time()
            start_at = job.get("start_at") or 0
            end_at = job.get("end_at") or 0
            if end_at and end_at <= now:
                window = end_at - start_at if start_at and end_at > start_at else 0
                job["end_at"] = now + window if window else 0
            job["start_at"] = 0
    log(f"[job {jid}] QUEUED ({'resumed from pause' if was == 'paused' else 'released from hold'})")
    work_q.put(jid)
    notify()
    return True


def start_all():
    now = time.time()
    with jobs_lock:
        ids = sorted(j["id"] for j in jobs.values() if j["status"] == "held"
                     and not (j.get("start_at") and j["start_at"] > now))
    return [i for i in ids if start_job(i)]


def pause_job(jid):
    """Stop a running (non-live) download but keep its partial files so it can be resumed."""
    with jobs_lock:
        job, p = jobs.get(jid), procs.get(jid)
        if not job or job.get("live") or job["status"] not in ("fetching", "downloading"):
            return False
        job["_pausing"] = True
        job.update(stage="Pausing…", speed="", eta="")
    if p:
        kill_group(p.pid)
    notify()
    return True


def cancel_job(jid):
    with jobs_lock:
        job, p = jobs.get(jid), procs.get(jid)
        if not job or job["status"] in ("done", "error", "cancelled"):
            return False
        job.update(status="cancelled", stage="Cancelled", speed="", eta="", finished=time.time())
    if p:
        kill_group(p.pid)   # yt-dlp and its ffmpeg children
    notify()
    return True


def stop_job(jid):
    """Stop a live recording gracefully and keep what was captured."""
    with jobs_lock:
        job, p = jobs.get(jid), procs.get(jid)
        if not job or not job.get("live") or not p or job["status"] not in ("downloading", "fetching"):
            return False
        job["_stopping"] = True
        job.update(stage="Stopping…")
    p.send_signal(signal.SIGINT)
    notify()
    return True


def snapshot():
    with jobs_lock:
        return sorted(({k: v for k, v in j.items() if not k.startswith("_")} for j in jobs.values()),
                      key=lambda j: -j["id"])



# ---------------------------------------------------------------- library database
def _lib_save_locked():
    STATE_DIR.mkdir(exist_ok=True)
    tmp = LIB_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": 1, "files": library}, indent=1, ensure_ascii=False),
                   encoding="utf-8")
    tmp.replace(LIB_FILE)


def lib_load():
    if not LIB_FILE.exists():
        return
    try:
        data = json.loads(LIB_FILE.read_text(encoding="utf-8"))
        library.update(data.get("files", {}))
    except ValueError:
        LIB_FILE.replace(LIB_FILE.with_suffix(".corrupt"))  # keep it, start fresh


def probe_file(path):
    if not FFPROBE:
        return {}
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format",
                            "-show_streams", str(path)], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            return {}
        info = json.loads(r.stdout or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {}
    out = {}
    try:
        out["duration_s"] = round(float(info["format"]["duration"]), 1)
    except (KeyError, ValueError):
        pass
    for st in info.get("streams", []):
        if st.get("codec_type") == "video" and "height" not in out:
            out.update(width=st.get("width"), height=st.get("height"), vcodec=st.get("codec_name"))
        elif st.get("codec_type") == "audio" and "acodec" not in out:
            out["acodec"] = st.get("codec_name")
    return out


def _probe_async(name):
    with lib_lock:
        if name in probing or name not in library or library[name].get("probed"):
            return
        probing.add(name)

    def run():
        meta = probe_file(VIDEO_DIR / name)
        with lib_lock:
            if name in library:
                library[name].update(meta, probed=True)
                _lib_save_locked()
            probing.discard(name)
    threading.Thread(target=run, daemon=True).start()


def lib_add_from_job(job):
    name = job.get("_file")
    if not name or not (VIDEO_DIR / name).is_file():
        return
    st = (VIDEO_DIR / name).stat()
    entry = {"name": name, "video_id": job.get("video_id", ""), "url": job["url"],
             "title": job.get("title") or Path(name).stem, "uploader": job.get("uploader", ""),
             "format": job["format"], "quality": job["quality"], "live": bool(job.get("live")),
             "duration_s": job.get("_duration_s") or 0, "size": st.st_size,
             "added": time.time(), "source": "download", "probed": False}
    with lib_lock:
        library[name] = entry
        _lib_save_locked()
    _probe_async(name)


def _is_media(p):
    return (p.is_file() and not p.name.startswith((".", "tmp_"))
            and p.suffix.lower() in MEDIA_EXTS and ".part-Frag" not in p.name)


def lib_reconcile():
    """Sync the database with /videos: import unknown files, drop entries whose file is gone."""
    on_disk = {p.name: p for p in VIDEO_DIR.iterdir() if _is_media(p)}
    dirty = False
    with lib_lock:
        for name in [n for n in library if n not in on_disk]:
            del library[name]
            dirty = True
        for name, p in on_disk.items():
            st = p.stat()
            e = library.get(name)
            if e is None:
                m = re.search(r"\[([\w-]{11})\]", name)
                stem = re.sub(r"\s*\[[\w-]{11}\]", "", p.stem).replace("_", " ").strip()
                library[name] = {"name": name, "video_id": m.group(1) if m else "",
                                 "url": f"https://www.youtube.com/watch?v={m.group(1)}" if m else "",
                                 "title": stem or p.stem, "uploader": "", "format": p.suffix.lstrip(".").lower(),
                                 "quality": "", "live": False, "duration_s": 0, "size": st.st_size,
                                 "added": st.st_mtime, "source": "imported", "probed": False}
                dirty = True
            elif e.get("size") != st.st_size:
                e["size"] = st.st_size
                dirty = True
        if dirty:
            _lib_save_locked()
        todo = [n for n, e in library.items() if not e.get("probed")]
    for n in todo:
        _probe_async(n)


def lib_remove(name):
    with lib_lock:
        if library.pop(name, None) is not None:
            _lib_save_locked()


def lib_rename(old, new_base):
    """Rename a library file (the extension is kept). Returns (new_name, error)."""
    src = (VIDEO_DIR / old).resolve()
    if VIDEO_DIR.resolve() not in src.parents or not _is_media(src):
        return None, "File not found"
    ext = src.suffix
    base = (new_base or "").strip()
    if base.lower().endswith(ext.lower()):
        base = base[:-len(ext)].rstrip()
    if (not base or len(base) > 180 or base.startswith(".") or base in (".", "..")
            or re.search(r"[/\\\x00-\x1f]", base)):
        return None, "Invalid name (no slashes, cannot start with a dot, max 180 characters)"
    dst = VIDEO_DIR / (base + ext)
    if dst.exists() and not dst.samefile(src):
        return None, "A file with this name already exists"
    with lib_lock:
        if old not in library:
            return None, "File not found in the library"
        os.rename(src, dst)
        entry = library.pop(old)
        entry["name"] = dst.name
        library[dst.name] = entry
        _lib_save_locked()
    log(f"[files] RENAMED {old} -> {dst.name}")
    return dst.name, None


def lib_list():
    lib_reconcile()
    with lib_lock:
        items = [dict(e, mtime=(VIDEO_DIR / n).stat().st_mtime) for n, e in library.items()
                 if (VIDEO_DIR / n).exists()]
    return sorted(items, key=lambda e: -e.get("added", 0))


def list_files():
    out = []
    for p in VIDEO_DIR.iterdir():
        if p.is_file() and not p.name.startswith(".") and p.suffix not in (".part", ".ytdl"):
            st = p.stat()
            out.append({"name": p.name, "size": st.st_size, "mtime": st.st_mtime})
    return sorted(out, key=lambda f: -f["mtime"])


def tail_lines(n=500):
    if not LOG_FILE.exists():
        return [], 0
    with log_lock:
        data = LOG_FILE.read_bytes()
    lines = data.decode("utf-8", "replace").splitlines()
    return lines[-n:], len(data)


VCODEC_ORDER = ("av01", "vp09.02", "vp09", "vp9", "hev1", "hvc1", "hevc", "avc1", "vp8")   # yt-dlp default


def _vrank(vcodec):
    for i, prefix in enumerate(VCODEC_ORDER):
        if vcodec.startswith(prefix):
            return i
    return len(VCODEC_ORDER)


def _size(f, duration):
    sz = f.get("filesize") or f.get("filesize_approx")
    if not sz and f.get("tbr") and duration:
        sz = f["tbr"] * 1000 / 8 * duration
    return int(sz) if sz else 0


def fetch_preview(url):
    """Run `yt-dlp -J` for one URL and return a compact description for the confirm step."""
    if not URL_RE.match(url):
        return {"url": url, "ok": False, "error": "Not a valid YouTube URL"}
    try:
        r = subprocess.run([YTDLP, *COOKIE_ARGS, "-J", "--no-playlist", "--no-warnings", "--skip-download", "--", url],
                           capture_output=True, text=True, timeout=90)
    except subprocess.TimeoutExpired:
        return {"url": url, "ok": False, "error": "Timed out while fetching video info"}
    if r.returncode != 0:
        msg = (r.stderr.strip().splitlines() or ["Could not fetch video info"])[-1]
        return {"url": url, "ok": False, "error": msg.replace("ERROR: ", "")[:300]}
    try:
        info = json.loads(r.stdout)
    except ValueError:
        return {"url": url, "ok": False, "error": "Unexpected response from yt-dlp"}
    dur = info.get("duration") or 0
    # Per resolution, track the formats yt-dlp would pick for each container:
    #  - MP4 sorts "ext:mp4:m4a": mp4-compatible video (H.264 / AV1) + m4a audio
    #  - MKV sorts "vcodec,acodec": best codec (AV1 > VP9 > H.265 > H.264) + best audio (Opus)
    by_height, audio_all = {}, []
    for f in info.get("formats") or []:
        h, sz = f.get("height"), _size(f, dur)
        vc, ac = f.get("vcodec") or "none", f.get("acodec") or "none"
        if vc != "none" and h:
            by_height.setdefault(h, []).append((sz, vc, f.get("ext") or ""))
        elif ac != "none" and vc == "none":
            audio_all.append((sz, ac, f.get("ext") or ""))

    def pick_video(cands, fmt):
        if fmt == "mp4":
            pool = [c for c in cands if c[2] == "mp4"] or cands
        else:
            best = min(_vrank(c[1]) for c in cands)
            pool = [c for c in cands if _vrank(c[1]) == best]
        return max(c[0] for c in pool)

    def pick_audio(fmt):
        if not audio_all:
            return 0
        pool = [c for c in audio_all if c[2] == "m4a"] if fmt == "mp4" else \
            [c for c in audio_all if c[1].startswith("opus")]
        return max(c[0] for c in (pool or audio_all))

    vid = info.get("id") or ""
    return {
        "url": url, "ok": True, "id": vid, "title": info.get("title") or "",
        "uploader": info.get("uploader") or info.get("channel") or "",
        "duration": dur, "duration_string": info.get("duration_string") or "",
        "upload_date": info.get("upload_date") or "", "view_count": info.get("view_count"),
        "live_status": info.get("live_status") or "not_live",   # not_live|is_live|was_live|is_upcoming|post_live
        "release_timestamp": info.get("release_timestamp"),
        "heights": [{"height": h, "size": max(c[0] for c in by_height[h]),
                     "size_mp4": pick_video(by_height[h], "mp4"),
                     "size_mkv": pick_video(by_height[h], "mkv")}
                    for h in sorted(by_height, reverse=True)],
        "audio_size": max((c[0] for c in audio_all), default=0),
        "audio_size_mp4": pick_audio("mp4"), "audio_size_mkv": pick_audio("mkv"),
    }


def prune_logs():
    """Delete log entries older than LOG_RETENTION_HOURS (app.log) and stale server.out."""
    cutoff = time.time() - LOG_RETENTION_HOURS * 3600
    removed = 0
    with log_lock:
        if LOG_FILE.exists():
            keep, keeping = [], True
            for line in LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines(True):
                try:
                    keeping = time.mktime(time.strptime(line[:19], "%Y-%m-%d %H:%M:%S")) >= cutoff
                except ValueError:
                    pass  # continuation line: follow previous decision
                if keeping:
                    keep.append(line)
                else:
                    removed += 1
            if removed:
                tmp = LOG_FILE.with_suffix(".tmp")
                tmp.write_text("".join(keep), encoding="utf-8")
                tmp.replace(LOG_FILE)
        out = LOG_DIR / "server.out"
        if out.exists() and out.stat().st_mtime < cutoff:
            os.truncate(out, 0)
    if removed:
        log(f"[logs] pruned {removed} entries older than {LOG_RETENTION_HOURS}h")


def log_janitor():
    while True:
        try:
            prune_logs()
        except Exception as e:  # noqa: BLE001
            print("log prune failed:", e, flush=True)
        time.sleep(3600)


class Handler(BaseHTTPRequestHandler):
    server_version = "Tubegrab/2.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # silence default stderr logging
        pass

    def send_response(self, code, message=None):
        # Applied to every response, including streams and direct file downloads.
        super().send_response(code, message)
        for key, value in (
            ("X-Content-Type-Options", "nosniff"),
            ("X-Frame-Options", "DENY"),
            ("Referrer-Policy", "no-referrer"),
            ("Cross-Origin-Resource-Policy", "same-origin"),
        ):
            self.send_header(key, value)

    # ---- helpers ----
    def _host_ok(self):
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        return host in LOCAL_HOSTS

    def _origin_ok(self):
        origin = self.headers.get("Origin")
        return not origin or urlparse(origin).hostname in LOCAL_HOSTS

    def _send(self, code, body=b"", ctype="application/json", extra=None):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj), "application/json", {"Cache-Control": "no-store"})

    def _err(self, code, msg):
        self._json({"error": msg}, code)

    def _body(self):
        raw = self.headers.get("Content-Length")
        try:
            length = int(raw or 0)
            if length < 0:
                raise ValueError
        except ValueError:
            self.close_connection = True
            return None
        if length > 100_000:
            self.close_connection = True   # do not leave an unread body on a keep-alive connection
            return None
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return None

    def _sse_start(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def _sse(self, data, event=None):
        msg = (f"event: {event}\n" if event else "") + f"data: {json.dumps(data)}\n\n"
        self.wfile.write(msg.encode())
        self.wfile.flush()

    # ---- routing ----
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self._host_ok():
            return self._err(403, "Forbidden")
        path = urlparse(self.path).path
        try:
            if path == "/api/jobs":
                return self._json({"jobs": snapshot()})
            if path == "/api/files":
                return self._json({"files": lib_list()})
            if path == "/api/library/export":
                lib_reconcile()
                return self._send(200, LIB_FILE.read_bytes() if LIB_FILE.exists() else b"{}",
                                  "application/json",
                                  {"Content-Disposition": 'attachment; filename="library.json"'})
            if path == "/api/info":
                usage = shutil.disk_usage(VIDEO_DIR)
                return self._json({
                    "ytdlp": bool(YTDLP),
                    "ytdlp_version": ytdlp_version(),
                    "dir": str(VIDEO_DIR),
                    "free_bytes": usage.free,
                    "total_bytes": usage.total,
                })
            if path == "/api/events":
                return self._events()
            if path == "/api/log/stream":
                return self._log_stream()
            if path == "/api/log/download":
                data = LOG_FILE.read_bytes() if LOG_FILE.exists() else b""
                return self._send(200, data, "text/plain; charset=utf-8",
                                  {"Content-Disposition": 'attachment; filename="app.log"'})
            if path.startswith("/videos/"):
                return self._serve_video(unquote(path[len("/videos/"):]))
            if path.startswith("/media/"):
                return self._serve_media(unquote(path[len("/media/"):]))
            if path.startswith("/api/"):
                return self._err(404, "Not found")
            return self._static(path)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def do_POST(self):
        if not (self._host_ok() and self._origin_ok()):
            return self._err(403, "Forbidden")
        path = urlparse(self.path).path
        if path == "/api/jobs":
            return self._create_jobs()
        if path == "/api/open-folder":
            # Reveal the downloads folder in Finder. Fixed path: the client cannot choose a target.
            subprocess.Popen(["open", str(VIDEO_DIR)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return self._json({"ok": True})
        m = re.fullmatch(r"/api/jobs/(\d+)/(cancel|retry|stop|start|pause)", path)
        if m:
            jid, action = int(m.group(1)), m.group(2)
            if action == "cancel":
                return self._json({"ok": cancel_job(jid)})
            if action == "stop":
                return self._json({"ok": stop_job(jid)})
            if action == "pause":
                if not pause_job(jid):
                    return self._err(400, "Only a running download (not a live recording) can be paused")
                return self._json({"ok": True})
            if action == "start":
                if not start_job(jid):
                    return self._err(400, "Only jobs on hold or paused can be started")
                return self._json({"ok": True})
            job = retry_job(jid)
            if not job:
                return self._err(400, "Only failed or cancelled jobs can be restarted")
            return self._json({"ok": True})
        if path == "/api/preview":
            return self._preview()
        if path == "/api/files/rename":
            body = self._body()
            if not isinstance(body, dict) or not isinstance(body.get("name"), str) \
                    or not isinstance(body.get("new_name"), str):
                return self._err(400, "Provide name and new_name")
            lib_reconcile()
            new, err = lib_rename(body["name"], body["new_name"])
            if err:
                return self._err(400 if err != "File not found" else 404, err)
            return self._json({"ok": True, "name": new})
        if path == "/api/jobs/start-all":
            return self._json({"ok": True, "started": start_all()})
        if path == "/api/jobs/clear":
            with jobs_lock:
                for k in [k for k, j in jobs.items() if j["status"] == "done"]:
                    del jobs[k]
            notify()
            return self._json({"ok": True})
        self._err(404, "Not found")

    def do_DELETE(self):
        if not (self._host_ok() and self._origin_ok()):
            return self._err(403, "Forbidden")
        path = urlparse(self.path).path
        m = re.fullmatch(r"/api/jobs/(\d+)", path)
        if m:
            if not delete_job(int(m.group(1))):
                return self._err(400, "Job not found or still running (cancel it first)")
            return self._json({"ok": True})
        if path.startswith("/api/files/"):
            target = self._safe_video(unquote(path[len("/api/files/"):]))
            if not target or target.parent != VIDEO_DIR.resolve() or not _is_media(target):
                return self._err(404, "Not found")
            with jobs_lock:
                in_use = any(j["status"] in ACTIVE_STATES and
                             (j.get("_file") == target.name or target.name in (j.get("_artifacts") or []))
                             for j in jobs.values())
            if in_use:
                return self._err(409, "This file is being used by an active download")
            target.unlink()
            lib_remove(target.name)
            log(f"[files] DELETED {target.name}")
            return self._json({"ok": True})
        self._err(404, "Not found")

    # ---- handlers ----
    def _preview(self):
        body = self._body()
        urls = body.get("urls") if isinstance(body, dict) else None
        if not YTDLP:
            return self._err(500, "yt-dlp is not installed")
        if not isinstance(urls, list) or not urls or len(urls) > 10 \
                or not all(isinstance(u, str) for u in urls):
            return self._err(400, "Provide 1 to 10 URLs")
        with ThreadPoolExecutor(max_workers=4) as pool:
            items = list(pool.map(lambda u: fetch_preview(u.strip()), urls))
        self._json({"items": items})

    def _create_jobs(self):
        body = self._body()
        if not isinstance(body, dict):
            return self._err(400, "Invalid JSON")
        fmt, quality = body.get("format"), body.get("quality")
        items = body.get("items")
        if items is None:  # legacy: plain URL list
            items = [{"url": u} for u in body.get("urls", [])]
        qualities = AUDIO_QUALITIES if fmt in ("mp3", "m4a") else VIDEO_QUALITIES
        if fmt not in FORMATS or quality not in qualities:
            return self._err(400, "Invalid format or quality")
        if not YTDLP:
            return self._err(500, "yt-dlp is not installed")
        clean = []
        for it in items if isinstance(items, list) else []:
            url = (it.get("url") or "").strip() if isinstance(it, dict) else ""
            mode = it.get("live_mode") or None
            if not URL_RE.match(url):
                return self._err(400, f"Invalid YouTube URL: {url or '(none)'}")
            if mode not in (None, *LIVE_MODES):
                return self._err(400, "Invalid live mode")
            meta = {k: str(it.get(k) or "")[:300] for k in ("title", "uploader", "duration")}
            clean.append((url, mode, meta))
        if not clean:
            return self._err(400, "No URLs provided")
        hold = body.get("hold") is True   # "Add to queue": listed as "On hold", started manually
        embed = body.get("embed") is True   # tags + chapters + cover art inside the file
        subs = body.get("subs") or ""       # subtitle languages to embed (video only), e.g. "en.*,fr.*"
        if not isinstance(subs, str) or (subs and not SUBS_RE.fullmatch(subs)):
            return self._err(400, "Invalid subtitle languages")
        st, et = (body.get("start_time") or ""), (body.get("end_time") or "")
        if not all(isinstance(x, str) and (not x or TIME_RE.match(x)) for x in (st, et)):
            return self._err(400, "Invalid time (use HH:MM)")
        try:
            start_at, end_at = resolve_window(st, et)
        except ValueError as e:
            return self._err(400, str(e))
        mm = body.get("max_minutes", 0)
        if isinstance(mm, bool) or not isinstance(mm, int) or not 0 <= mm <= 1440:
            return self._err(400, "Invalid max duration")
        max_minutes = mm
        self._json({"jobs": [add_job(u, fmt, quality, m, hold, meta, embed, subs, max_minutes,
                             start_at, end_at)
                             for u, m, meta in clean]}, 201)

    def _events(self):
        self._sse_start()
        last = -1
        while True:
            with changed:
                if version == last:
                    changed.wait(timeout=10)
                cur = version
            if cur == last:
                self.wfile.write(b": keepalive\n\n")
                self.wfile.flush()
                continue
            last = cur
            self._sse({"jobs": snapshot()}, "jobs")

    def _log_stream(self):
        self._sse_start()
        lines, offset = tail_lines(500)
        self._sse({"lines": lines, "reset": True})
        idle = 0
        while True:
            time.sleep(0.5)
            size = LOG_FILE.stat().st_size if LOG_FILE.exists() else 0
            if size < offset:
                offset = 0
            if size > offset:
                with LOG_FILE.open("rb") as f:
                    f.seek(offset)
                    chunk = f.read(size - offset)
                offset += len(chunk)
                self._sse({"lines": chunk.decode("utf-8", "replace").splitlines()})
                idle = 0
            else:
                idle += 1
                if idle % 30 == 0:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()

    def _safe_video(self, name):
        target = (VIDEO_DIR / name).resolve()
        if VIDEO_DIR.resolve() in target.parents and target.is_file():
            return target
        return None

    def _range_bounds(self, size):
        """Return (start, end) for a satisfiable single Range, False for 416, None for no/ignored Range."""
        rng = self.headers.get("Range")
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip()) if rng else None
        if not m or not (m.group(1) or m.group(2)):
            return None
        if m.group(1):
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) else size - 1
        else:  # suffix range: last N bytes
            start = max(0, size - int(m.group(2)))
            end = size - 1
        end = min(end, size - 1)
        if start > end or start >= size:
            return False
        return start, end

    def _serve_file(self, name, download):
        target = self._safe_video(name)
        if not target:
            return self._err(404, "Not found")
        size = target.stat().st_size
        bounds = self._range_bounds(size)
        if bounds is False:
            return self._send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
        start, end = bounds or (0, size - 1)
        if download:
            ctype = "application/octet-stream"
        else:
            ctype = {".mkv": "video/x-matroska", ".m4a": "audio/mp4"}.get(
                target.suffix.lower()) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self.send_response(206 if bounds else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if bounds:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download:
            self.send_header("Content-Disposition", "attachment")
        self.end_headers()
        if self.command == "HEAD":
            return
        with target.open("rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 20, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def _serve_video(self, name):
        """Download link. Range support lets browsers resume interrupted downloads."""
        self._serve_file(name, download=True)

    def _serve_media(self, name):
        """Inline streaming with HTTP Range support (needed for seeking in <video>/<audio>)."""
        self._serve_file(name, download=False)

    def _static(self, path):
        if not DIST.exists():
            return self._send(503, "Frontend not built. Run: cd frontend && npm run build",
                              "text/plain")
        rel = path.lstrip("/") or "index.html"
        target = (DIST / rel).resolve()
        if DIST.resolve() not in target.parents or not target.is_file():
            target = DIST / "index.html"  # SPA fallback (e.g. /log)
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
            ctype += "; charset=utf-8"
        extra = {"Cache-Control": "public, max-age=31536000, immutable"} \
            if rel.startswith("assets/") else {"Cache-Control": "no-cache"}
        if target.name == "index.html":
            extra["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data: https://i.ytimg.com; "
                "style-src 'self' 'unsafe-inline'; connect-src 'self'; media-src 'self'; frame-ancestors 'none'")
        self._send(200, target.read_bytes(), ctype, extra)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _on_sigterm(*_):
    raise KeyboardInterrupt


if __name__ == "__main__":
    resume_ids = load_state()
    lib_load()
    lib_reconcile()
    for _ in range(max(1, MAX_PARALLEL)):
        threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=log_janitor, daemon=True).start()
    threading.Thread(target=state_saver, daemon=True).start()
    log(f"Server starting on http://{HOST}:{PORT} (yt-dlp: {YTDLP})")
    for jid in resume_ids:
        log(f"[job {jid}] RESUMING after restart")
        work_q.put(jid)
    print(f"Open http://{HOST}:{PORT}", flush=True)
    signal.signal(signal.SIGTERM, _on_sigterm)
    try:
        Server((HOST, PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        shutdown()
