"""Tests for 45-degree halftone WebP screening and illustration storage."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image

from unbubble_core.config import Settings
from unbubble_pipeline.illustrations import screen_newspaper_webp, upload_illustration


def _png_bytes(color: int, size: tuple[int, int] = (128, 72)) -> bytes:
    buf = io.BytesIO()
    Image.new("L", size, color=color).save(buf, format="PNG")
    return buf.getvalue()


def test_pure_white_background_has_zero_ink_dots() -> None:
    webp = screen_newspaper_webp(_png_bytes(255), seed="white-test")
    assert webp[:4] == b"RIFF" and webp[8:12] == b"WEBP"
    out = Image.open(io.BytesIO(webp)).convert("RGBA")
    alpha = out.getchannel("A")
    assert alpha.getextrema() == (0, 0)


def test_midtone_and_dark_ink_produce_transparent_halftone_webp() -> None:
    img = Image.new("L", (160, 90), color=255)
    for y in range(25, 65):
        for x in range(40, 120):
            img.putpixel((x, y), 120 if x < 80 else 10)
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    webp = screen_newspaper_webp(buf.getvalue(), seed="halftone-test")
    out = Image.open(io.BytesIO(webp)).convert("RGBA")
    # Pure white corner must remain 100% transparent.
    assert out.getpixel((0, 0))[3] == 0
    # Dark interior must have visible ink pixels.
    assert out.getpixel((100, 45))[3] > 180


def test_upload_illustration_writes_to_local_dir_when_s3_unset(tmp_path: Path) -> None:
    cfg = Settings(illustrations_s3_bucket="", illustrations_local_dir=str(tmp_path))
    data = b"RIFF....WEBP"
    upload_illustration("test-story.webp", data, cfg)
    assert (tmp_path / "test-story.webp").read_bytes() == data
