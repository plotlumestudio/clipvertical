# clipvertical

Reels, TikTok and Shorts want 9:16. Your video is 16:9. Most tools answer that
with black bars top and bottom, which makes the clip look like a mistake, or by
cropping to the middle, which cuts off whoever is talking.

`clipvertical` does neither. It keeps the whole frame, centres it, and fills the
empty space with a blurred, zoomed copy of the same frame. Original audio is
kept. One command, in and out.

```
$ clipvertical talk.mp4
clipvertical 0.1.0
in    /videos/talk.mp4  1920x1080  10.0s  audio yes
mode  fit (whole frame kept, blurred fill)  focus 0.50  size 1080x1920
out   /videos/talk-vertical.mp4  1080x1920  10.0s  6.9 MB
```

## Install

Needs Python 3.8+ and ffmpeg with libx264 (macOS: `brew install ffmpeg`,
Windows: `winget install Gyan.FFmpeg`, Debian/Ubuntu: `sudo apt install ffmpeg`).

```
git clone https://github.com/Plotlumestudio/clipvertical.git
cd clipvertical
pip install .
```

No install wanted? The script runs on its own:

```
python3 clipvertical.py talk.mp4
```

## Two ways to fill the frame

`--mode fit` (the default) keeps every pixel of the picture. Nothing is cut off
the sides. This is the right choice for screen recordings, streams and anything
where the edges matter.

`--mode crop` fills the frame edge to edge and cuts the sides away. Use it when
the subject is in one part of the picture and you want them bigger.

## Putting the subject where you want it

`--focus` decides which part of the picture the frame follows: `0` is the left
edge, `1` is the right, `0.5` is the middle. It also accepts `left`, `centre`
and `right`.

```
clipvertical interview.mp4 --mode crop --focus right
```

In `fit` mode the whole frame stays visible, so `--focus` only moves which slice
of the picture the blurred background is taken from. In `crop` mode it moves the
crop itself.

## Cutting a section out

```
clipvertical stream.mp4 --start 1:12:30 --duration 45
clipvertical stream.mp4 --start 90 --end 135
```

`--start`, `--duration` and `--end` take seconds or `hh:mm:ss`. The trim happens
before encoding, so a long recording is not decoded twice.

## Options

| Option | Default | What it does |
| --- | --- | --- |
| `-o, --output` | `<name>-vertical.mp4` beside the input | where to write the clip |
| `--mode` | `fit` | `fit` keeps the whole frame, `crop` fills it |
| `--focus` | `0.5` | 0 to 1, or `left` / `centre` / `right` |
| `--size` | `1080x1920` | output size, both numbers even |
| `--blur` | `20` | how soft the blurred fill is |
| `--crf` | `20` | x264 quality, lower is better and bigger |
| `--preset` | `medium` | x264 speed preset |
| `--start` | start of the video | where to begin |
| `--duration` / `--end` | to the end | how much to keep |
| `--audio-bitrate` | `192k` | AAC bitrate |
| `--no-audio` | off | drop the audio track |
| `--json` | off | print a JSON summary instead of the report |

Every run prints what it read, what it wrote and the output size, and it checks
the finished file's real dimensions before saying it worked.

## What it does not do

- No automatic subject tracking. You pick `--focus`; there is no face detection.
- No captions, no music, no cuts between scenes. It is one continuous clip.
- It re-encodes the video (H.264, CRF 20 by default). That is what makes the
  blurred fill possible, and it means a small quality loss.
- Speed depends on your CPU: on the single-core machine this was tested on, ten
  seconds of 1080p60 took about 50 seconds. A normal multi-core laptop is
  several times faster.

## Tested

- Unit tests: `python -m unittest discover -s tests -v` (9 tests, builds its own
  test videos with ffmpeg). Covers fit and crop output sizes, focus moving the
  picture, portrait input, trimming, audio kept and dropped, and the error
  paths.
- End to end on real 1920x1080 and 640x360 footage: both modes, `--focus left`
  and `--focus right` frames pulled out and compared by eye (different framing,
  no stretching, blurred fill clean), audio present in the output. Also a copy
  carrying a 90-degree rotation flag, to check the output comes out the same way
  round as ffmpeg's own autorotation.
- Installed into a fresh virtualenv with `pip install .`; the `clipvertical`
  command ran from that environment.

## Licence

MIT. See `LICENSE`.
