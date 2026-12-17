# Tubegrab audit

Date: 2026-10-05

Scope: `app.py` (backend) and `frontend/src` (Vue 3 UI), reviewed by reading the code. Items marked *tested* were exercised by hand; everything else comes from code review only. `npm audit` has not been run.

Priority: **P1** high value or quick win, **P2** worthwhile, **P3** nice to have.

## Status (2026-10-05)

Implemented since this audit: F2 (Start all), F3 pause/resume, F5 (embed metadata, thumbnail, chapters, optional subtitles), F6 (desktop notification), F7 (duplicate detection), U1 (nav labels), U3 (remembered choices), U4 (format-aware size estimate), U5 ("Best" hint), U6 (retry attempt badge), U7 (library sort, bulk delete, total size, plus rename), U8 (Ctrl/Cmd+Enter), U9 (dark mode). Still open: R1-R7, S1-S6, F1, F4, F8, F9, U2.

### Later changes (2026-11-30)

- Truncated download guard: a finished file shorter than the video is deleted (with its source) and re-downloaded. Fixes a 2 h video that was reported done after 11 min.
- Library: **Open in Finder** button (`POST /api/open-folder`, fixed to `videos/`).
- Found while debugging: a launchd agent with `KeepAlive` restarts `app.py`, so a hand-started second server caused repeated restarts that killed active downloads. Documented in README.
- Open: yt-dlp prints `a.addOnDisposeCallback is not a function` from its deno JS-challenge solver on every run. Related to R1 (yt-dlp version).

### Later changes (2026-12-17, Amazon Ergo review)

- S2: malformed/oversized `Content-Length` now returns 400 and closes the connection instead of raising.
- S3: `X-Frame-Options`, `Referrer-Policy` and `Cross-Origin-Resource-Policy` are sent on every response; API JSON is `no-store`.
- S6: `npm audit` is clean after upgrading Vite 8.3.2 → 8.4.4.
- R1 (partial): `/api/info` reports the yt-dlp version and disk space, shown in About. An in-app updater remains open.
- R2: Python `unittest` and Node `node:test` suites added, with a GitHub Actions workflow.
- R4: `/videos/` downloads now support Range, so interrupted browser downloads can resume.
- F4: the review step shows free disk space and warns when the estimated download plus working space does not fit.
- U2: all modals trap focus, close on Escape, and restore focus to their trigger.
- Cleanup now uses a per-job artifact manifest, so a truncated MP4 retry cannot delete another
  completed MKV with the same video ID. Successful jobs with missing/unreadable outputs fail closed.
- Cancel/retry race fixed: yt-dlp is registered under the jobs lock, and retry waits until the
  previous run has fully finished. Scheduled jobs are excluded from "Start all"; late manual
  starts rebase stale live end times. Job-state writes are atomic and serialized.
- File deletion is limited to direct media files and rejects files used by active downloads.
- Live M4A uses the selected bitrate; Vite dev proxies `/media` and `/videos`; FLAC/AAC are
  classified as audio consistently.
- Still open: R3, R5-R7, S4, S5 and a local-process authentication token (S1). The server remains loopback-only.


## Summary

The baseline is solid: localhost-only binding, Host and Origin checks, URLs passed to yt-dlp after `--`, symlink-safe path guard, pinned frontend dependencies, strict CSP, resumable downloads, auto-retry and disk guards. The main gaps are: no authentication, yt-dlp going stale, growing SSE payloads, and no automated tests.

## Reliability and performance

| # | Pri | Finding | Suggested fix |
| --- | --- | --- | --- |
| R1 | P1 | yt-dlp breaks when YouTube changes. The app never checks its version. | Show the version in the UI, warn when it is old, add an "Update yt-dlp" button. |
| R2 | P1 | No automated tests. Resume, disk abort and auto-retry were only tested by hand (*tested*). | pytest for `build_cmd`, ID and URL parsing, retry logic and the path guard. Vitest for `cleanUrl`. Run in CI. |
| R3 | P2 | `/api/events` pushes the full job list about 4 times per second per open tab while downloading. Finished jobs stay in the list forever, so the payload grows. | Send only active jobs or diffs, and page the History view. Small today (3 jobs, 2.4 KB). |
| R4 | P2 | `/videos/<name>` (download link) has no Range support, so a 27 GB download cannot resume in the browser. | Add Range support, as `/media/` already has. |
| R5 | P3 | One thread per SSE client. The log stream polls the file every 0.5 s. | File watcher or a shared broadcaster. |
| R6 | P3 | `lib_list()` scans and stats every file in `videos/` on each `/api/files` call. | Cache it, refresh when a job finishes. |
| R7 | P3 | Static files are read fully into memory. | Harmless for the built frontend. |

## Security

| # | Pri | Finding | Suggested fix |
| --- | --- | --- | --- |
| S1 | P1 | No authentication. Any local process or user can read and delete the library through the API. | Random token printed at startup and required in a header or cookie. |
| S2 | P2 | A bad `Content-Length` header raises an uncaught `ValueError` in `_body()` (500). | Wrap in `try/except`, return 400. |
| S3 | P2 | CSP and `frame-ancestors` are set only on `index.html`. | Add `X-Frame-Options`, `Referrer-Policy` and `Cross-Origin-Resource-Policy` to all responses. |
| S4 | P2 | The disk preflight trusts yt-dlp's size estimate. When YouTube gives no size, only 2 GiB free is required. The 1 GiB mid-download guard then catches it late. | Fall back to a duration-based estimate. |
| S5 | P3 | `kill_orphan` matches on "yt-dlp" in the command line of a saved PID. A reused PID is very unlikely. | Store the process start time as well. |
| S6 | P3 | Dependency audit not done. | Run `npm audit` and add it to CI. |

Already good: Host and Origin checks (DNS rebinding and CSRF), `--` before URLs, `--restrict-filenames`, body size cap, `resolve()`-based path guard, exact dependency versions.

## Features

| # | Pri | Idea |
| --- | --- | --- |
| F1 | P1 | Cookies for age-restricted, members-only and "confirm you're not a bot" videos (`--cookies-from-browser`). The most common real-world failure. |
| F2 | P1 | "Start all" for held jobs, and queue reordering. |
| F3 | P2 | Pause and resume, and a bandwidth limit (`--limit-rate`). |
| F4 | P2 | Free disk space in the UI, with a warning in the review step when the estimate will not fit. |
| F5 | P2 | Embed metadata, thumbnail and chapters; optional subtitles. |
| F6 | P2 | Desktop notification when a long download finishes. |
| F7 | P2 | Duplicate detection: warn when a video ID is already in the library. |
| F8 | P3 | Playlists and channels; clip range via `--download-sections` (the URL cleaner drops `t=`). |
| F9 | P3 | Packaging: Makefile or launchd plist to start on login; optional Docker image. |

## UX and UI

| # | Pri | Finding | Suggested fix |
| --- | --- | --- | --- |
| U1 | P1 | Nav links have no accessible name below the `sm` breakpoint (`hidden sm:inline` text, `aria-hidden` icons). | Add `aria-label` to each nav link. |
| U2 | P2 | `PlayerModal` and `DeleteModal` close on Escape and have dialog roles, but do not trap focus or return it to the trigger. | Focus trap and focus restore. |
| U3 | P2 | Format and quality choice is not remembered. | Store in `localStorage`. |
| U4 | P2 | Size estimate for "Best" is the same for MP4 and MKV, although MKV is often smaller. | Make the estimate codec-aware. |
| U5 | P2 | "Best" is unclear to users. | Tooltip or hint: "highest resolution available". |
| U6 | P3 | Retry attempt (e.g. 2/5) is only in the stage text. | Dedicated indicator on the card. |
| U7 | P3 | Library has no sort, bulk delete or total size. | Add sort options, bulk delete and a total-size summary. |
| U8 | P3 | Enter in the links textarea inserts a new line. | Ctrl/Cmd+Enter to fetch. |
| U9 | P3 | Light body under a dark navy header. | Dark mode. |

## Suggested first batch

U1 (nav labels), S1 (token), R1 (yt-dlp version check), F1 (cookies), F2 (Start all).

## Housekeeping

- Restart the server on :8765 after the current download finishes to pick up the new backend code. Restarting during a download with the old code can leave an orphaned yt-dlp process.
