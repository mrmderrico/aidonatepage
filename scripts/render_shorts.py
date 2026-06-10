#!/usr/bin/env python3
"""
AIDonatePage - YouTube Shorts Render Pipeline
Generates daily shorts: hook text + QR code overlay + TTS voice.
Run: python scripts/render_shorts.py --day 1   (test one)
     python scripts/render_shorts.py            (render all)
"""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

ROOT = Path(__file__).parent.parent
ASSETS_DIR = ROOT / "assets"
OUTPUT_DIR = ROOT / "output"
DATA_FILE = ROOT / "data" / "day_lines.json"
QR_IMAGE = ASSETS_DIR / "qr.png"

WIDTH, HEIGHT = 1080, 1920
FONT_PATH = os.environ.get(
    "FONT_PATH", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
)
TTS_VOICE = os.environ.get("TTS_VOICE", "en-US-GuyNeural")
BG_COLOR = "0x0D0D2B"       # deep dark blue
HOOK_DURATION = 2.5          # seconds before QR fades in
HOLD_AFTER_AUDIO = 2.5       # seconds to hold after TTS ends
QR_PANEL_SIZE = 820          # white padding panel size
QR_INNER_SIZE = 700          # QR image size inside panel


async def _tts(text: str, out: Path) -> None:
    import edge_tts
    await edge_tts.Communicate(text, TTS_VOICE).save(str(out))


def get_duration(path: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(r.stdout.strip())


def create_text_overlay(text: str, tmp: Path) -> Path:
    """Render hook text to a transparent PNG with Pillow."""
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    try:
        font = ImageFont.truetype(FONT_PATH, 58)
    except Exception:
        font = ImageFont.load_default()

    # Show only the first sentence as large on-screen hook text
    display = text.split(".")[0].strip()
    lines = textwrap.wrap(display, width=22)

    line_h = 78
    y = max(150, HEIGHT // 4 - (len(lines) * line_h) // 2)

    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        tw = bbox[2] - bbox[0]
        x = (WIDTH - tw) // 2
        draw.text((x + 3, y + 3), line, font=font, fill=(0, 0, 0, 160))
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

        text_png = create_text_overlay(line, tmp)

        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i",
            f"color=c={BG_COLOR}:s={WIDTH}x{HEIGHT}:r=30:d={total_dur}",
            "-loop", "1", "-i", str(text_png),
            "-loop", "1", "-i", str(QR_IMAGE),
            "-i", str(audio),
            "-filter_complex",
            # QR: scale + white panel + fade in
            f"[2:v]scale={QR_INNER_SIZE}:{QR_INNER_SIZE},"
            f"pad={QR_PANEL_SIZE}:{QR_PANEL_SIZE}:(ow-iw)/2:(oh-ih)/2:white,"
            f"setsar=1[qr];"
            f"[qr]fade=t=in:st={HOOK_DURATION}:d=0.5:alpha=1[qr_f];"
            # Overlay text on background
            f"[0:v][1:v]overlay=0:0[v_txt];"
            # Overlay QR (centered, pushed slightly below center)
            f"[v_txt][qr_f]overlay=x=(W-w)/2:y=(H-h)/2+120[v_out]",
            "-map", "[v_out]",
            "-map", "3:a",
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
    p = argparse.ArgumentParser(description="Render AIDonatePage Shorts")
    p.add_argument("--day", type=int, help="Render only this day (for testing)")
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
