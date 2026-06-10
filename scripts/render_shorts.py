#!/usr/bin/env python3
"""
AIDonatePage - YouTube Shorts Render Pipeline v2
Animated tech-grid background, Day N hook with fade-in, Kokoro voice (CPU).
Run: python scripts/render_shorts.py --day 1   (test one)
     python scripts/render_shorts.py            (render all)
     python scripts/render_shorts.py --force    (re-render existing)
"""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
ASSETS_DIR = ROOT / "assets"
OUTPUT_DIR = ROOT / "output"
DATA_FILE = ROOT / "data" / "day_lines.json"
QR_IMAGE = ASSETS_DIR / "qr.png"
KOKORO_DIR = ASSETS_DIR / "kokoro"

WIDTH, HEIGHT = 1080, 1920
FONT_PATH = os.environ.get(
    "FONT_PATH", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
)
TTS_FALLBACK_VOICE = "en-US-ChristopherNeural"
KOKORO_VOICE = "am_adam"
BG_COLOR_RGB = (13, 13, 43)
HOOK_DURATION = 2.8
HOLD_AFTER_AUDIO = 2.5
QR_PANEL_SIZE = 820
QR_INNER_SIZE = 700


def ensure_kokoro_models() -> bool:
    """Download Kokoro ONNX models if not already present. Returns True if ready."""
    onnx = KOKORO_DIR / "kokoro-v1.0.onnx"
    voices = KOKORO_DIR / "voices-v1.0.bin"
    if onnx.exists() and voices.exists():
        return True
    try:
        import urllib.request
        KOKORO_DIR.mkdir(parents=True, exist_ok=True)
        base = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
        for fname, path in [("kokoro-v1.0.onnx", onnx), ("voices-v1.0.bin", voices)]:
            if not path.exists():
                print(f"  Downloading Kokoro model: {fname} (~300MB for onnx)...")
                urllib.request.urlretrieve(f"{base}/{fname}", str(path))
                print(f"  Downloaded {fname}")
        return True
    except Exception as e:
        print(f"  Kokoro model download failed: {e}")
        return False


def generate_tts_kokoro(text: str, out: Path) -> bool:
    """Try Kokoro TTS (warm CPU-friendly model). Returns True on success."""
    try:
        from kokoro_onnx import Kokoro
        import soundfile as sf
        import numpy as np

        if not ensure_kokoro_models():
            return False

        onnx = KOKORO_DIR / "kokoro-v1.0.onnx"
        voices = KOKORO_DIR / "voices-v1.0.bin"
        kokoro = Kokoro(str(onnx), str(voices))
        samples, sample_rate = kokoro.create(
            text, voice=KOKORO_VOICE, speed=0.92, lang="en-us"
        )
        sf.write(str(out), samples, sample_rate)
        return True
    except Exception as e:
        print(f"  Kokoro unavailable ({type(e).__name__}), using edge-tts")
        return False


async def _tts(text: str, out: Path) -> None:
    """Generate TTS. Tries Kokoro first, falls back to ChristopherNeural edge-tts."""
    # Kokoro runs synchronously — call from asyncio context via executor
    loop = asyncio.get_event_loop()
    success = await loop.run_in_executor(None, generate_tts_kokoro, text, out)
    if not success:
        import edge_tts
        await edge_tts.Communicate(text, TTS_FALLBACK_VOICE, rate="-5%").save(str(out))


def get_duration(path: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(r.stdout.strip())


def create_background(tmp: Path) -> Path:
    """Render a dark navy circuit-grid background PNG."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR_RGB)
    draw = ImageDraw.Draw(img)

    grid_color = (22, 32, 72)
    dot_color = (30, 52, 115)

    for x in range(0, WIDTH + 1, 60):
        draw.line([(x, 0), (x, HEIGHT)], fill=grid_color, width=1)
    for y in range(0, HEIGHT + 1, 60):
        draw.line([(0, y), (WIDTH, y)], fill=grid_color, width=1)
    for x in range(0, WIDTH + 1, 60):
        for y in range(0, HEIGHT + 1, 60):
            draw.ellipse([(x - 2, y - 2), (x + 2, y + 2)], fill=dot_color)

    out = tmp / "bg.png"
    img.save(str(out), "PNG")
    return out


def create_day_overlay(day: int, tmp: Path) -> Path:
    """Render large 'Day N' as a transparent PNG (used with fade-in animation)."""
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    try:
        font = ImageFont.truetype(FONT_PATH, 165)
    except Exception:
        font = ImageFont.load_default()

    label = f"Day {day}"
    bbox = draw.textbbox((0, 0), label, font=font)
    tw = bbox[2] - bbox[0]
    x = (WIDTH - tw) // 2
    y = 100

    draw.text((x + 5, y + 5), label, font=font, fill=(0, 0, 0, 140))
    draw.text((x, y), label, font=font, fill=(205, 228, 255, 255))

    out = tmp / "day_num.png"
    img.save(str(out), "PNG")
    return out


def create_text_overlay(text: str, tmp: Path) -> Path:
    """Render the hook sentence as a transparent PNG."""
    import textwrap
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    try:
        font = ImageFont.truetype(FONT_PATH, 54)
    except Exception:
        font = ImageFont.load_default()

    display = text.split(".")[0].strip()
    lines = textwrap.wrap(display, width=24)

    line_h = 74
    y = 400

    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        tw = bbox[2] - bbox[0]
        x = (WIDTH - tw) // 2
        draw.text((x + 3, y + 3), line, font=font, fill=(0, 0, 0, 150))
        draw.text((x, y), line, font=font, fill=(255, 255, 255, 255))
        y += line_h

    out = tmp / "text_overlay.png"
    img.save(str(out), "PNG")
    return out


def render_short(day: int, line: str, output: Path) -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)

        audio = tmp / "voice.mp3"
        print(f"  [day {day:03d}] generating TTS...")
        asyncio.run(_tts(line, audio))
        total_dur = get_duration(audio) + HOLD_AFTER_AUDIO

        bg_png = create_background(tmp)
        day_png = create_day_overlay(day, tmp)
        text_png = create_text_overlay(line, tmp)

        # Inputs:
        #  0: bg.png       (looped)  — dark grid background
        #  1: day_num.png  (looped)  — "Day N" for fade-in
        #  2: text.png     (looped)  — hook sentence
        #  3: qr.png       (looped)  — QR code
        #  4: audio

        # Animated blue-wave pulse blended over the grid background.
        # color=black source + geq creates a slow horizontal energy ripple.
        pulse_src = (
            f"color=c=black:s={WIDTH}x{HEIGHT}:r=30:d={total_dur:.3f},"
            f"geq="
            f"r='4*abs(sin(2*PI*(Y/1920+T*0.18)))':"
            f"g='6*abs(sin(2*PI*(Y/1920+T*0.18)))':"
            f"b='24*abs(sin(2*PI*(Y/1920+T*0.18)))'[pulse]"
        )

        fcomplex = (
            # Animated bg
            f"{pulse_src};"
            f"[0:v][pulse]blend=all_mode=addition[bg];"
            # Day number: fade in 0→1 over 0.65s
            f"[1:v]fade=t=in:st=0:d=0.65:alpha=1[day_f];"
            # Hook text: appear at 0.4s, fade in over 0.5s
            f"[2:v]fade=t=in:st=0.4:d=0.5:alpha=1[txt_f];"
            # QR: scale + white panel + fade in at HOOK_DURATION
            f"[3:v]scale={QR_INNER_SIZE}:{QR_INNER_SIZE},"
            f"pad={QR_PANEL_SIZE}:{QR_PANEL_SIZE}:(ow-iw)/2:(oh-ih)/2:white,"
            f"setsar=1[qr];"
            f"[qr]fade=t=in:st={HOOK_DURATION}:d=0.5:alpha=1[qr_f];"
            # Composite stack
            f"[bg][day_f]overlay=0:0[v1];"
            f"[v1][txt_f]overlay=0:0[v2];"
            f"[v2][qr_f]overlay=x=(W-w)/2:y=(H-h)/2+120[v_out]"
        )

        cmd = [
            "ffmpeg", "-y",
            "-loop", "1", "-i", str(bg_png),
            "-loop", "1", "-i", str(day_png),
            "-loop", "1", "-i", str(text_png),
            "-loop", "1", "-i", str(QR_IMAGE),
            "-i", str(audio),
            "-filter_complex", fcomplex,
            "-map", "[v_out]",
            "-map", "4:a",
            "-t", str(total_dur),
            "-c:v", "libx264", "-preset", "fast", "-crf", "22",
            "-c:a", "aac", "-b:a", "128k",
            "-pix_fmt", "yuv420p",
            str(output),
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            sys.stderr.write(result.stderr[-3000:] + "\n")
            raise RuntimeError(f"FFmpeg failed for day {day}")

    print(f"  [day {day:03d}] done → {output.name}  ({total_dur:.1f}s)")


def main():
    import argparse
    p = argparse.ArgumentParser(description="Render AIDonatePage Shorts v2")
    p.add_argument("--day", type=int, help="Render only this day")
    p.add_argument("--force", action="store_true", help="Re-render even if output exists")
    args = p.parse_args()

    if not QR_IMAGE.exists():
        sys.exit(f"ERROR: {QR_IMAGE} not found — put your QR code at assets/qr.png")

    OUTPUT_DIR.mkdir(exist_ok=True)

    items = json.loads(DATA_FILE.read_text())
    if args.day:
        items = [x for x in items if x["day"] == args.day]
        if not items:
            sys.exit(f"Day {args.day} not found in day_lines.json")

    for item in items:
        out = OUTPUT_DIR / f"day_{item['day']:03d}.mp4"
        if out.exists() and not args.force:
            print(f"  day {item['day']:03d} already rendered, skipping")
            continue
        render_short(item["day"], item["line"], out)

    total = len(list(OUTPUT_DIR.glob("day_*.mp4")))
    print(f"\n{total} short(s) ready in output/")


if __name__ == "__main__":
    main()
