#!/usr/bin/env python3
"""Tests for clipvertical. They build their own tiny videos with ffmpeg.

Run:  python -m unittest discover -s tests -v
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, "clipvertical.py")

HAVE_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def run(args, expect=0):
    result = subprocess.run(
        [sys.executable, SCRIPT] + args, capture_output=True, text=True
    )
    if expect is not None and result.returncode != expect:
        raise AssertionError(
            "exit %d (wanted %d)\nstdout:\n%s\nstderr:\n%s"
            % (result.returncode, expect, result.stdout, result.stderr)
        )
    return result


def probe_size(path):
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "json",
            path,
        ],
        capture_output=True,
        text=True,
    )
    stream = json.loads(out.stdout)["streams"][0]
    return stream["width"], stream["height"]


def has_audio(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", path],
        capture_output=True,
        text=True,
    )
    return "audio" in out.stdout


def frame_md5(path, at=1.0):
    out = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            str(at),
            "-i",
            path,
            "-frames:v",
            "1",
            "-f",
            "md5",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    return out.stdout.strip()


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg and ffprobe are needed for these tests")
class ClipVerticalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="clipvertical-test-")
        cls.landscape = os.path.join(cls.tmp, "landscape.mp4")
        subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc=size=320x180:rate=25:duration=4",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=4",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                cls.landscape,
            ],
            check=True,
        )

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def path(self, name):
        return os.path.join(self.tmp, name)

    def test_fit_keeps_audio_and_writes_vertical(self):
        out = self.path("fit.mp4")
        run([self.landscape, "--size", "270x480", "-o", out])
        self.assertEqual(probe_size(out), (270, 480))
        self.assertTrue(has_audio(out), "the original audio should survive")

    def test_crop_focus_moves_the_picture(self):
        left = self.path("left.mp4")
        right = self.path("right.mp4")
        run([self.landscape, "--mode", "crop", "--focus", "left", "--size", "270x480", "-o", left])
        run([self.landscape, "--mode", "crop", "--focus", "right", "--size", "270x480", "-o", right])
        self.assertEqual(probe_size(left), (270, 480))
        self.assertNotEqual(frame_md5(left), frame_md5(right), "focus left and right should frame different parts")

    def test_portrait_source_still_lands_on_1080x1920(self):
        tall = self.path("tall.mp4")
        subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc=size=180x320:rate=25:duration=2",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                tall,
            ],
            check=True,
        )
        out = self.path("tall-out.mp4")
        run([tall, "--size", "270x480", "-o", out])
        self.assertEqual(probe_size(out), (270, 480))

    def test_start_and_duration_trim(self):
        out = self.path("trim.mp4")
        result = run(
            [self.landscape, "--start", "1", "--duration", "2", "--size", "270x480", "-o", out, "--json"]
        )
        report = json.loads(result.stdout)
        self.assertAlmostEqual(report["duration"], 2.0, delta=0.3)

    def test_no_audio(self):
        out = self.path("silent.mp4")
        run([self.landscape, "--no-audio", "--size", "270x480", "-o", out])
        self.assertFalse(has_audio(out))

    def test_missing_input_is_a_clean_error(self):
        result = run([self.path("nope.mp4")], expect=2)
        self.assertIn("no such file", result.stderr)

    def test_odd_size_is_refused(self):
        result = run([self.landscape, "--size", "271x481"], expect=2)
        self.assertIn("even", result.stderr)

    def test_bad_focus_is_refused(self):
        result = run([self.landscape, "--focus", "1.5"], expect=2)
        self.assertIn("between 0 and 1", result.stderr)

    def test_output_would_overwrite_input(self):
        result = run([self.landscape, "-o", self.landscape], expect=2)
        self.assertIn("overwrite the input", result.stderr)


if __name__ == "__main__":
    unittest.main()
