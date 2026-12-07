#!/usr/bin/env python3
"""Create the BootLab social-preview candidate from the retained header poster."""

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "assets" / "animations" / "header-dark.png"
OUTPUT = ROOT / "assets" / "social-preview.png"
WIDTH, HEIGHT = 1280, 640
BACKGROUND = (9, 20, 28)


def main() -> None:
    with Image.open(SOURCE).convert("RGB") as source:
        fitted_height = HEIGHT
        fitted_width = round(source.width * fitted_height / source.height)
        poster = source.resize((fitted_width, fitted_height), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
        canvas.paste(poster, ((WIDTH - fitted_width) // 2, 0))
        canvas.save(OUTPUT, format="PNG", optimize=True)


if __name__ == "__main__":
    main()
