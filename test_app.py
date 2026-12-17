"""Regression tests for Tubegrab. Run: python3 -m unittest -v"""
import http.client
import json
import tempfile
import threading
import time
import unittest
from datetime import datetime as real_datetime
from pathlib import Path
from unittest import mock

import app


class BuildCommandTests(unittest.TestCase):
    def test_url_is_passed_after_option_separator(self):
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        with mock.patch.object(app, "COOKIE_ARGS", []):
            cmd = app.build_cmd(url, "mp4", "1080")
        self.assertEqual(cmd[-2:], ["--", url])
        self.assertIn("res:1080", cmd[cmd.index("-S") + 1])
        self.assertIn("mp4", cmd[cmd.index("--merge-output-format") + 1:])

    def test_audio_format_uses_requested_bitrate(self):
        with mock.patch.object(app, "COOKIE_ARGS", []):
            cmd = app.build_cmd("https://youtu.be/dQw4w9WgXcQ", "mp3", "128")
        self.assertEqual(cmd[cmd.index("--audio-quality") + 1], "128K")
        self.assertNotIn("--merge-output-format", cmd)


class ResolveWindowTests(unittest.TestCase):
    class FrozenDateTime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            value = cls(2026, 6, 1, 12, 0)
            return value.replace(tzinfo=tz) if tz else value

    def test_future_window(self):
        with mock.patch.object(app, "datetime", self.FrozenDateTime):
            start, end = app.resolve_window("13:00", "14:30")
        self.assertEqual(end - start, 90 * 60)

    def test_past_window_is_rejected(self):
        with mock.patch.object(app, "datetime", self.FrozenDateTime):
            with self.assertRaisesRegex(ValueError, "already ended"):
                app.resolve_window("10:00", "11:00")


class HandlerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = app.Server(("127.0.0.1", 0), app.Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_video_dir = app.VIDEO_DIR
        self.old_jobs = app.jobs
        self.old_library = app.library
        self.old_procs = app.procs
        app.VIDEO_DIR = Path(self.tmp.name)
        app.jobs = {}
        app.library = {}
        app.procs = {}
        patcher = mock.patch.object(app, "ytdlp_version", return_value="2026.01.01")
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        app.VIDEO_DIR = self.old_video_dir
        app.jobs = self.old_jobs
        app.library = self.old_library
        app.procs = self.old_procs
        self.tmp.cleanup()

    def request(self, method, path, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        conn.request(method, path, headers=headers or {})
        response = conn.getresponse()
        body = response.read()
        result = response.status, {k.lower(): v for k, v in response.getheaders()}, body
        conn.close()
        return result

    def raw_post(self, path, content_length):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        conn.putrequest("POST", path)
        conn.putheader("Content-Length", content_length)
        conn.endheaders()
        response = conn.getresponse()
        result = response.status, response.read()
        conn.close()
        return result

    def test_info_and_security_headers(self):
        status, headers, body = self.request("GET", "/api/info")
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(payload["ytdlp_version"], "2026.01.01")
        self.assertGreater(payload["free_bytes"], 0)
        for name in ("x-content-type-options", "x-frame-options", "referrer-policy",
                     "cross-origin-resource-policy"):
            self.assertIn(name, headers)
        self.assertEqual(headers["cache-control"], "no-store")

    def test_malformed_content_length_is_a_400_not_a_crash(self):
        status, body = self.raw_post("/api/jobs", "not-a-number")
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"], "Invalid JSON")

    def test_oversized_body_is_rejected_without_reading_it(self):
        status, _ = self.raw_post("/api/jobs", "100001")
        self.assertEqual(status, 400)

    def test_download_supports_full_partial_suffix_and_invalid_ranges(self):
        (app.VIDEO_DIR / "clip.mp4").write_bytes(b"0123456789")
        status, headers, body = self.request("GET", "/videos/clip.mp4")
        self.assertEqual((status, body), (200, b"0123456789"))
        self.assertEqual(headers["accept-ranges"], "bytes")
        self.assertEqual(headers["content-disposition"], "attachment")

        status, headers, body = self.request("GET", "/videos/clip.mp4", {"Range": "bytes=2-5"})
        self.assertEqual((status, body), (206, b"2345"))
        self.assertEqual(headers["content-range"], "bytes 2-5/10")
        self.assertEqual(headers["content-length"], "4")

        status, _, body = self.request("GET", "/media/clip.mp4", {"Range": "bytes=-3"})
        self.assertEqual((status, body), (206, b"789"))

        status, headers, _ = self.request("GET", "/videos/clip.mp4", {"Range": "bytes=99-"})
        self.assertEqual(status, 416)
        self.assertEqual(headers["content-range"], "bytes */10")

    def test_head_download_sends_headers_without_body(self):
        (app.VIDEO_DIR / "clip.mp4").write_bytes(b"0123456789")
        status, headers, body = self.request("HEAD", "/videos/clip.mp4")
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-length"], "10")
        self.assertEqual(body, b"")

    def test_path_traversal_is_not_served(self):
        status, _, _ = self.request("GET", "/videos/%2E%2E%2Foutside.txt")
        self.assertEqual(status, 404)

    def test_cleanup_preserves_other_completed_formats(self):
        vid = "dQw4w9WgXcQ"
        keep = app.VIDEO_DIR / f"Example [{vid}].mkv"
        keep.write_bytes(b"good")
        (app.VIDEO_DIR / f"Example [{vid}].mp4").write_bytes(b"bad")
        (app.VIDEO_DIR / f"Example [{vid}].f137.mp4").write_bytes(b"source")
        (app.VIDEO_DIR / f"Example [{vid}].mp4.part").write_bytes(b"partial")
        app.library[keep.name] = {"name": keep.name, "video_id": vid}
        job = {"video_id": vid, "_file": f"Example [{vid}].mp4",
               "_artifacts": [f"Example [{vid}].mp4", f"Example [{vid}].f137.mp4"]}
        self.assertEqual(app.remove_job_artifacts(job), 3)
        self.assertTrue(keep.exists())
        self.assertFalse((app.VIDEO_DIR / f"Example [{vid}].mp4").exists())
        self.assertFalse((app.VIDEO_DIR / f"Example [{vid}].f137.mp4").exists())
        self.assertFalse((app.VIDEO_DIR / f"Example [{vid}].mp4.part").exists())

    def test_successful_run_without_usable_output_fails_closed(self):
        self.assertEqual(app.output_too_short({"_duration_s": 100}), "no output file was recorded")
        job = {"_file": "missing.mp4", "_duration_s": 100}
        self.assertEqual(app.output_too_short(job), "the output file is missing")
        (app.VIDEO_DIR / "bad.mp4").write_bytes(b"not media")
        job["_file"] = "bad.mp4"
        with mock.patch.object(app, "probe_file", return_value={}):
            self.assertEqual(app.output_too_short(job), "ffprobe could not read the output")

    def test_retry_waits_for_old_run_to_finish(self):
        app.jobs[1] = {"id": 1, "status": "cancelled", "_run_active": True}
        with mock.patch.object(app, "log"), mock.patch.object(app.work_q, "put"):
            self.assertIsNone(app.retry_job(1))
            app.jobs[1].pop("_run_active")
            self.assertIsNotNone(app.retry_job(1))
        self.assertEqual(app.jobs[1]["status"], "queued")

    def test_cancelled_job_does_not_spawn_ytdlp(self):
        job = {"id": 2, "status": "cancelled", "url": "https://youtu.be/dQw4w9WgXcQ",
               "format": "mp4", "quality": "best"}
        with mock.patch.object(app, "log"), \
                mock.patch.object(app.subprocess, "Popen") as popen:
            app.run_job(job)
        popen.assert_not_called()

    def test_start_all_skips_future_scheduled_jobs(self):
        now = time.time()
        app.jobs = {
            1: {"id": 1, "status": "held", "start_at": now + 3600},
            2: {"id": 2, "status": "held", "start_at": 0},
        }
        with mock.patch.object(app, "log"), mock.patch.object(app.work_q, "put"):
            self.assertEqual(app.start_all(), [2])
        self.assertEqual(app.jobs[1]["status"], "held")
        self.assertEqual(app.jobs[2]["status"], "queued")

    def test_manual_live_start_rebases_a_past_end_time(self):
        now = time.time()
        app.jobs[1] = {"id": 1, "status": "held", "live_mode": "record",
                       "start_at": now - 2000, "end_at": now - 1000}
        with mock.patch.object(app, "log"), mock.patch.object(app.work_q, "put"):
            self.assertTrue(app.start_job(1))
        self.assertEqual(app.jobs[1]["start_at"], 0)
        self.assertAlmostEqual(app.jobs[1]["end_at"] - now, 1000, delta=5)

    def test_file_delete_rejects_non_media_nested_and_active_files(self):
        (app.VIDEO_DIR / "notes.txt").write_text("keep")
        (app.VIDEO_DIR / "clip.mp4.part").write_bytes(b"partial")
        (app.VIDEO_DIR / "sub").mkdir()
        (app.VIDEO_DIR / "sub" / "clip.mp4").write_bytes(b"video")
        (app.VIDEO_DIR / "clip.mp4").write_bytes(b"video")
        for path in ("/api/files/notes.txt", "/api/files/clip.mp4.part", "/api/files/sub/clip.mp4"):
            status, _, _ = self.request("DELETE", path)
            self.assertEqual(status, 404)
        app.jobs[1] = {"id": 1, "status": "downloading", "_artifacts": ["clip.mp4"]}
        status, _, _ = self.request("DELETE", "/api/files/clip.mp4")
        self.assertEqual(status, 409)
        self.assertTrue((app.VIDEO_DIR / "notes.txt").exists())
        self.assertTrue((app.VIDEO_DIR / "clip.mp4").exists())


if __name__ == "__main__":
    unittest.main()