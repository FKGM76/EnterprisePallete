# Phonics Alphabet Video (A to Z)

A 16:9, 1920x1080, 3 minute 56 second kids' phonics video built from AI-generated stills, ffmpeg motion and text-to-speech narration.

## Contents

| Path | What it is |
| --- | --- |
| `scenes.json` | Source of truth: letter, word, start time, visual prompt, motion prompt, and the master style prompt |
| `scenes.csv` | The same prompts with the master style appended, ready to paste into Midjourney, Leonardo, Kling, Runway or Luma |
| `images/A.jpg` to `images/Z.jpg` | One AI-generated still per letter |
| `build_video.py` | Renders narration and video into `output/phonics_alphabet.mp4` |

## Build

Requirements: Python 3, `ffmpeg`, and either `pip install edge-tts` (neural voice, needs internet) or `espeak-ng` (offline fallback).

```bash
python3 build_video.py              # TTS narration
python3 build_video.py --audio song.mp3   # use your own soundtrack instead
python3 build_video.py --clean      # discard cached TTS and clips first
```

Each scene starts at its `start` time in `scenes.json` and lasts until the next scene starts. The video adds slow zoom/pan, a gentle bob, a pop-in letter card and a word caption, with 0.5 second crossfades. Narration says "A, a, Apple. A, a, Apple." per scene, and drops to a single "M, m, Monkey!" when a scene is too short for the repeat.

## Swapping in real animation

To replace a still with an AI-animated clip (for example, from Kling, Runway or Luma using the motion prompt in `scenes.csv`), feed that clip into `scene_clip()` in place of the `-loop 1 -i image` input. Trim the clip to the scene length, and keep the text overlays.
