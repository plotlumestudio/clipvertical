#!/usr/bin/env python3
"""clipvertical - turn a horizontal video into a 9:16 vertical clip.

One command, in and out:

    clipvertical talk.mp4

Writes talk-vertical.mp4 beside the input: the whole frame kept and centred,
the empty space above and below filled with a blurred, zoomed copy of the same
frame instead of black bars, and the original audio untouched.

Two modes:

    fit   (default) the whole frame is kept. Nothing is cut off the sides.
    crop  the frame is filled edge to edge. The sides are cut away, and
          --focus chooses which part of the picture stays in frame.

Needs ffmpeg and ffprobe on PATH. Nothing else, no network, no keys.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

__version__ = "0.1.0"

FOCUS_WORDS = {
    "left": 0.0,
    "centre": 0.5,
    "center": 0.5,
    "middle": 0.5,
    "right": 1.0,
}


def die(message: str, code: int = 2) -> "None":
    print("clipvertical: " + message, file=sys.stderr)
    raise SystemExit(code)


def find_tool(name: str) -> str:
    override = os.environ.get("CLIPVERTICAL_" + name.upper())
    if override:
        return override
    path = shutil.which(name)
    if not path:
        die(
            name
            + " was not found on PATH. Install ffmpeg first: "
            "https://ffmpeg.org/download.html"
        )
    return path


def parse_size(text: str) -> "tuple[int, int]":
    try:
        width, height = text.lower().split("x")
        width_i, height_i = int(width), int(height)
    except Exception:
        die('--size must look like 1080x1920, got "%s"' % text)
    if width_i < 16 or height_i < 16:
        die("--size is too small")
    if width_i % 2 or height_i % 2:
        die("--size width and height must both be even numbers")
    return width_i, height_i


def parse_focus(text: str) -> float:
    key = str(text).strip().lower()
    if key in FOCUS_WORDS:
        return FOCUS_WORDS[key]
    try:
        value = float(key)
    except ValueError:
        die('--focus must be a number from 0 to 1, or left/centre/right, got "%s"' % text)
    if not 0.0 <= value <= 1.0:
        die("--focus must be between 0 and 1 (0 is the left edge, 1 the right)")
    return value


def parse_time(text: str) -> float:
    text = str(text).strip()
    if not text:
        die("empty time value")
    if ":" in text:
        parts = text.split(":")
        try:
            numbers = [float(p) for p in parts]
        except ValueError:
            die('cannot read the time "%s", use seconds or hh:mm:ss' % text)
        total = 0.0
        for number in numbers:
            total = total * 60 + number
        return total
    try:
        return float(text)
    except ValueError:
        die('cannot read the time "%s", use seconds or hh:mm:ss' % text)


def probe(ffprobe: str, path: str) -> dict:
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            "-show_format",
            path,
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        detail = (result.stderr or "").strip().splitlines()
        die("cannot read %s: %s" % (path, detail[-1] if detail else "ffprobe failed"))
    try:
        data = json.loads(result.stdout or "{}")
    except json.JSONDecodeError:
        die("cannot read %s: ffprobe returned no usable data" % path)

    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        die("%s has no video stream" % path)

    width = int(video.get("width") or 0)
    height = int(video.get("height") or 0)
    if width <= 0 or height <= 0:
        die("%s has no usable picture size" % path)

    rotation = 0
    for item in video.get("side_data_list") or []:
        if "rotation" in item:
            try:
                rotation = int(float(item["rotation"]))
            except (TypeError, ValueError):
                pass
    if rotation % 180 != 0:
        # ffmpeg rotates phone footage while decoding, so the frames the
        # filter sees are already the other way round.
        width, height = height, width

    duration = 0.0
    for source in (data.get("format") or {}, video):
        try:
            value = float(source.get("duration"))
        except (TypeError, ValueError):
            continue
        if value > 0:
            duration = value
            break

    fps = 0.0
    rate = video.get("avg_frame_rate") or "0/1"
    try:
        num, den = rate.split("/")
        if float(den):
            fps = float(num) / float(den)
    except (ValueError, ZeroDivisionError):
        fps = 0.0

    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    return {
        "width": width,
        "height": height,
        "duration": duration,
        "fps": fps,
        "has_audio": has_audio,
        "rotation": rotation,
    }


def build_filter(mode: str, width: int, height: int, focus: float, blur: float) -> str:
    cover = "scale=%d:%d:force_original_aspect_ratio=increase:force_divisible_by=2" % (
        width,
        height,
    )
    crop = "crop=%d:%d:(in_w-out_w)*%.4f:(in_h-out_h)/2" % (width, height, focus)
    if mode == "crop":
        return "[0:v]%s,%s,setsar=1[v]" % (cover, crop)
    # fit: blurred copy of the same frame fills the space the picture cannot.
    # The fill is blurred at quarter size and scaled back up: same look, a
    # fraction of the work, since every pixel of it is out of focus anyway.
    small_w = max(2, int(width / 4) // 2 * 2)
    small_h = max(2, int(height / 4) // 2 * 2)
    small_blur = max(0.0, blur / 4.0)
    return (
        "[0:v]split=2[bg][fg];"
        "[bg]%s,%s,scale=%d:%d:flags=bilinear,gblur=sigma=%.2f,scale=%d:%d:flags=bicubic,"
        "eq=brightness=-0.06[bgv];"
        "[fg]scale=%d:%d:force_original_aspect_ratio=decrease:force_divisible_by=2[fgs];"
        "[bgv][fgs]overlay=(W-w)/2:(H-h)/2:shortest=1,setsar=1[v]"
        % (
            cover,
            crop,
            small_w,
            small_h,
            small_blur,
            width,
            height,
            width,
            height,
        )
    )


def default_output(source: str) -> str:
    folder, name = os.path.split(os.path.abspath(source))
    stem, _ = os.path.splitext(name)
    return os.path.join(folder, stem + "-vertical.mp4")


def human_size(num_bytes: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num_bytes < 1024 or unit == "GB":
            return ("%.0f %s" % (num_bytes, unit)) if unit == "B" else ("%.1f %s" % (num_bytes, unit))
        num_bytes /= 1024.0
    return "%.1f GB" % num_bytes


def main(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(
        prog="clipvertical",
        description="Turn a horizontal video into a 9:16 vertical clip for Reels, TikTok and Shorts.",
        epilog=(
            "examples:\n"
            "  clipvertical talk.mp4\n"
            "  clipvertical talk.mp4 --focus right\n"
            "  clipvertical talk.mp4 --mode crop --focus 0.35 -o short.mp4\n"
            "  clipvertical talk.mp4 --start 1:30 --duration 45\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("input", help="video file to convert")
    parser.add_argument("-o", "--output", help="output file (default: <name>-vertical.mp4 beside the input)")
    parser.add_argument(
        "--mode",
        choices=("fit", "crop"),
        default="fit",
        help="fit keeps the whole frame over a blurred fill (default); crop fills the frame and cuts the sides",
    )
    parser.add_argument(
        "--focus",
        default="0.5",
        metavar="F",
        help="where the picture should sit: 0 to 1, or left/centre/right (default 0.5)",
    )
    parser.add_argument("--size", default="1080x1920", metavar="WxH", help="output size (default 1080x1920)")
    parser.add_argument("--blur", type=float, default=20.0, metavar="N", help="blur strength of the fill in fit mode (default 20)")
    parser.add_argument("--crf", type=int, default=20, metavar="N", help="x264 quality, lower is better (default 20)")
    parser.add_argument(
        "--preset",
        default="medium",
        choices=("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower"),
        help="x264 speed preset (default medium)",
    )
    parser.add_argument("--start", metavar="T", help="start time, seconds or hh:mm:ss")
    parser.add_argument("--duration", metavar="T", help="length to keep, seconds or hh:mm:ss")
    parser.add_argument("--end", metavar="T", help="stop time, seconds or hh:mm:ss")
    parser.add_argument("--audio-bitrate", default="192k", metavar="R", help="audio bitrate (default 192k)")
    parser.add_argument("--no-audio", action="store_true", help="drop the audio track")
    parser.add_argument("--json", action="store_true", help="print a JSON summary instead of the report")
    parser.add_argument("--version", action="version", version="clipvertical " + __version__)
    args = parser.parse_args(argv)

    if not os.path.isfile(args.input):
        die("no such file: %s" % args.input)
    if args.blur < 0:
        die("--blur cannot be negative")
    if not 0 <= args.crf <= 51:
        die("--crf must be between 0 and 51")
    if args.end is not None and args.duration is not None:
        die("use either --end or --duration, not both")

    width, height = parse_size(args.size)
    focus = parse_focus(args.focus)

    ffmpeg = find_tool("ffmpeg")
    ffprobe = find_tool("ffprobe")
    info = probe(ffprobe, args.input)

    start = parse_time(args.start) if args.start else 0.0
    if start < 0:
        die("--start cannot be negative")
    if args.end is not None:
        end = parse_time(args.end)
        if end <= start:
            die("--end must be after --start")
        duration = end - start
    elif args.duration is not None:
        duration = parse_time(args.duration)
        if duration <= 0:
            die("--duration must be more than zero")
    else:
        duration = max(info["duration"] - start, 0.0)
    if info["duration"] and start >= info["duration"]:
        die("--start is past the end of a %.1fs video" % info["duration"])

    output = args.output or default_output(args.input)
    if os.path.abspath(output) == os.path.abspath(args.input):
        die("the output would overwrite the input, pick another -o")
    parent = os.path.dirname(os.path.abspath(output))
    if parent and not os.path.isdir(parent):
        die("the output folder does not exist: %s" % parent)

    graph = build_filter(args.mode, width, height, focus, args.blur)

    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    if start > 0:
        command += ["-ss", "%.3f" % start]
    command += ["-i", args.input, "-filter_complex", graph, "-map", "[v]"]
    if not args.no_audio and info["has_audio"]:
        command += ["-map", "0:a", "-c:a", "aac", "-b:a", args.audio_bitrate]
    else:
        command += ["-an"]
    command += [
        "-c:v",
        "libx264",
        "-preset",
        args.preset,
        "-crf",
        str(args.crf),
        "-pix_fmt",
        "yuv420p",
        "-map_metadata",
        "-1",
        "-movflags",
        "+faststart",
    ]
    if duration > 0:
        command += ["-t", "%.3f" % duration]
    command.append(output)

    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        detail = (result.stderr or "").strip().splitlines()
        die("ffmpeg failed: %s" % (detail[-1] if detail else "unknown error"), code=1)
    if not os.path.isfile(output) or os.path.getsize(output) == 0:
        die("ffmpeg reported success but wrote no file at %s" % output, code=1)

    written = probe(ffprobe, output)
    if (written["width"], written["height"]) != (width, height):
        die(
            "the output came out %dx%d instead of %dx%d"
            % (written["width"], written["height"], width, height),
            code=1,
        )

    report = {
        "input": os.path.abspath(args.input),
        "input_size": "%dx%d" % (info["width"], info["height"]),
        "output": os.path.abspath(output),
        "output_size": "%dx%d" % (written["width"], written["height"]),
        "mode": args.mode,
        "focus": round(focus, 3),
        "duration": round(written["duration"], 2),
        "audio": bool(written["has_audio"]),
        "bytes": os.path.getsize(output),
    }

    if args.json:
        print(json.dumps(report, indent=2))
        return 0

    mode_note = "whole frame kept, blurred fill" if args.mode == "fit" else "frame filled, sides cut"
    print("clipvertical " + __version__)
    print(
        "in    %s  %dx%d  %.1fs  audio %s"
        % (
            os.path.abspath(args.input),
            info["width"],
            info["height"],
            info["duration"],
            "yes" if info["has_audio"] else "no",
        )
    )
    print("mode  %s (%s)  focus %.2f  size %dx%d" % (args.mode, mode_note, focus, width, height))
    print(
        "out   %s  %dx%d  %.1fs  %s"
        % (
            os.path.abspath(output),
            written["width"],
            written["height"],
            written["duration"],
            human_size(os.path.getsize(output)),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
