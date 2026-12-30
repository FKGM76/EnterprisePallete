#!/usr/bin/env python3
"""Build the Phonics Alphabet video from scenes.json, images/ and TTS narration.

Usage:
    python3 build_video.py                 # TTS narration (edge-tts, falls back to espeak-ng)
    python3 build_video.py --audio song.mp3  # use your own soundtrack instead of TTS
"""
import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
OUTPUT = ROOT / "output"
IMAGES = ROOT / "images"

W, H, FPS = 1920, 1080, 30
XFADE = 0.5
NARRATION_DELAY = 0.4
VOICE = "en-US-AnaNeural"
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
LETTER_COLORS = ["#FF4D6D", "#FF9F1C", "#2EC4B6", "#3A86FF", "#8338EC", "#06D6A0"]

MAX_TEMPO = 1.15
INTRO_TEXT = "Hello friends! Let's learn the alphabet sounds, from A to Z!"


def run(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout
    return float(out.strip())


def font():
    for f in FONT_CANDIDATES:
        if os.path.exists(f):
            return f
    sys.exit("No usable bold font found; install fonts-noto or fonts-dejavu.")


def esc(text):
    return text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\u2019").replace(",", "\\,")


def load_scenes():
    data = json.loads((ROOT / "scenes.json").read_text())
    scenes = data["scenes"]
    for i, s in enumerate(scenes):
        nxt = scenes[i + 1]["start"] if i + 1 < len(scenes) else data["end_time"]
        s["slot"] = nxt - s["start"]
        sound = f"{s['letter']}, {s['letter'].lower()}, {s['word']}"
        s["line"] = f"{sound}. {sound}."
        s["short_line"] = f"{sound}!"
    return data, scenes


# ---------- narration ----------

async def _edge_tts(text, path):
    import edge_tts
    await edge_tts.Communicate(text, VOICE, rate="-15%", pitch="+10Hz").save(str(path))


def tts(text, path):
    if path.exists():
        return
    try:
        asyncio.run(_edge_tts(text, path))
    except Exception as exc:  # offline or edge-tts missing
        print(f"edge-tts unavailable ({exc}); using espeak-ng", file=sys.stderr)
        wav = path.with_suffix(".wav")
        run(["espeak-ng", "-v", "en-us+f3", "-s", "130", "-w", str(wav), text])
        run(["ffmpeg", "-y", "-i", str(wav), str(path)])


def fit(src, dst, max_len):
    """Speed a clip up (never slow down) so it fits inside its scene slot."""
    tempo = max(1.0, duration(src) / max_len)
    run(["ffmpeg", "-y", "-i", str(src), "-af", f"atempo={tempo:.3f}", "-ar", "44100", "-ac", "2", str(dst)])


def build_narration(data, scenes):
    tts_dir = BUILD / "tts"
    tts_dir.mkdir(parents=True, exist_ok=True)
    cues = [(0.5, [INTRO_TEXT], "intro", scenes[0]["start"] - 1.0)]
    for s in scenes:
        cues.append((s["start"] + NARRATION_DELAY, [s["line"], s["short_line"]], s["letter"],
                     s["slot"] - NARRATION_DELAY - 0.3))

    inputs, filters = [], []
    for i, (at, variants, name, max_len) in enumerate(cues):
        # Use the longest variant that fits without sounding rushed.
        for v, text in enumerate(variants):
            raw = tts_dir / f"{name}_{v}.mp3"
            tts(text, raw)
            if duration(raw) <= max_len * MAX_TEMPO:
                break
        fitted = tts_dir / f"{name}.wav"
        fit(raw, fitted, max_len)
        inputs += ["-i", str(fitted)]
        ms = int(at * 1000)
        filters.append(f"[{i}]adelay={ms}|{ms}[a{i}]")
    mix = "".join(f"[a{i}]" for i in range(len(cues)))
    filters.append(f"{mix}amix=inputs={len(cues)}:normalize=0,apad,atrim=0:{data['end_time']}[out]")
    out = BUILD / "narration.wav"
    run(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(filters), "-map", "[out]", str(out)])
    return out


# ---------- video ----------

def scene_clip(s, idx, length, fnt):
    out = BUILD / "clips" / f"{idx:02d}_{s['letter']}.mp4"
    frames = int(round(length * FPS))
    color = LETTER_COLORS[idx % len(LETTER_COLORS)]
    # Alternate zoom-in / zoom-out and pan direction so consecutive scenes feel different.
    zoom_in = idx % 2 == 0
    z = f"1.0+0.12*on/{frames}" if zoom_in else f"1.12-0.12*on/{frames}"
    pan = "-1" if idx % 4 in (1, 2) else "1"
    bob = "12*sin(2*PI*on/30)"
    letter_pair = f"{s['letter']} {s['letter'].lower()}"
    pop = "min(1,t/0.35)"
    vf = (
        f"scale={W * 2}:{H * 2},"
        f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)+{pan}*40*on/{frames}':"
        f"y='ih/2-(ih/zoom/2)+{bob}':d={frames}:s={W}x{H}:fps={FPS},"
        f"drawbox=x=60:y=50:w=460:h=250:color=white@0.85:t=fill,"
        f"drawtext=fontfile={fnt}:text='{esc(letter_pair)}':fontsize=190:fontcolor={color}:"
        f"borderw=8:bordercolor=white:x=290-text_w/2:y=175-text_h/2:alpha='{pop}',"
        f"drawtext=fontfile={fnt}:text='{esc(s['word'])}':fontsize=120:fontcolor=white:"
        f"borderw=10:bordercolor={color}:x=(w-text_w)/2:y=h-text_h-70:"
        f"alpha='if(lt(t,1.2),0,min(1,(t-1.2)/0.4))',"
        f"format=yuv420p"
    )
    run(["ffmpeg", "-y", "-loop", "1", "-i", str(IMAGES / f"{s['letter']}.jpg"), "-vf", vf,
         "-frames:v", str(frames), "-c:v", "libx264", "-preset", "medium", "-crf", "20", str(out)])
    return out


def title_clip(path, length, lines, fnt):
    frames = int(round(length * FPS))
    draws = []
    for i, (text, size, color) in enumerate(lines):
        y = f"h/2-{(len(lines) - 1) * 80}+{i * 160}-text_h/2"
        draws.append(
            f"drawtext=fontfile={fnt}:text='{esc(text)}':fontsize={size}:fontcolor={color}:"
            f"borderw=10:bordercolor=white:x=(w-text_w)/2:y={y}:alpha='min(1,t/0.6)'"
        )
    letters = "".join(chr(c) for c in range(ord("A"), ord("Z") + 1))
    for i, ch in enumerate(letters):
        x = 60 + i * 70
        draws.append(
            f"drawtext=fontfile={fnt}:text='{ch}':fontsize=64:fontcolor={LETTER_COLORS[i % 6]}:"
            f"x={x}:y=h-140+18*sin(2*PI*(t*1.2+{i}/6))"
        )
    vf = ",".join(draws) + ",format=yuv420p"
    run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"gradients=s={W}x{H}:c0=#FFE5F1:c1=#D6F0FF:speed=0.02:r={FPS}",
         "-vf", vf, "-frames:v", str(frames), "-c:v", "libx264", "-preset", "medium", "-crf", "20", str(path)])
    return path


def build_video(data, scenes, audio):
    fnt = font()
    (BUILD / "clips").mkdir(parents=True, exist_ok=True)
    intro_len = scenes[0]["start"] + XFADE
    intro = title_clip(BUILD / "clips" / "00_intro.mp4", intro_len,
                       [("Phonics Alphabet Song", 120, "#FF4D6D"), ("Learn A to Z!", 90, "#3A86FF")], fnt)

    # Every clip except the last runs XFADE seconds long so each crossfade starts exactly on the scene's start time.
    jobs = []
    for i, s in enumerate(scenes):
        length = s["slot"] + (XFADE if i + 1 < len(scenes) else 0)
        jobs.append((s, i + 1, length))
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as pool:
        clips = list(pool.map(lambda j: scene_clip(j[0], j[1], j[2], fnt), jobs))

    all_clips = [intro, *clips]
    inputs = []
    for c in all_clips:
        inputs += ["-i", str(c)]
    inputs += ["-i", str(audio)]
    filters, prev, offset = [], "[0:v]", 0.0
    lengths = [intro_len] + [j[2] for j in jobs]
    for i in range(1, len(all_clips)):
        offset += lengths[i - 1] - XFADE
        label = f"[v{i}]"
        filters.append(f"{prev}[{i}:v]xfade=transition=fade:duration={XFADE}:offset={offset:.3f}{label}")
        prev = label
    OUTPUT.mkdir(exist_ok=True)
    out = OUTPUT / "phonics_alphabet.mp4"
    run(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(filters),
         "-map", prev, "-map", f"{len(all_clips)}:a", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-t", str(data["end_time"]),
         "-movflags", "+faststart", str(out)])
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--audio", type=Path, help="Use this soundtrack instead of generated TTS narration")
    parser.add_argument("--clean", action="store_true", help="Delete cached TTS and clips before building")
    args = parser.parse_args()
    if args.clean and BUILD.exists():
        shutil.rmtree(BUILD)
    BUILD.mkdir(exist_ok=True)
    data, scenes = load_scenes()
    audio = args.audio or build_narration(data, scenes)
    out = build_video(data, scenes, audio)
    print(f"Wrote {out} ({duration(out):.1f}s)")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(f"Command failed: {' '.join(map(str, exc.cmd))}\n{exc.stderr.decode(errors='ignore')[-2000:]}")
