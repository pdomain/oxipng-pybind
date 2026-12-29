"""Behavior tests using real PNG files generated with Pillow."""

from __future__ import annotations

from io import BytesIO
from typing import TYPE_CHECKING

import pytest
from PIL import Image, PngImagePlugin

from oxipng import BitDepth, ColorType, RawImage, optimize, optimize_from_memory
from tests.helpers.png import assert_same_pixels, decoded_rgba

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def _fill(image: Image.Image, pixel: Callable[[int, int], int | tuple[int, ...]]) -> None:
    for y in range(image.height):
        for x in range(image.width):
            image.putpixel((x, y), pixel(x, y))


def _palette_image() -> Image.Image:
    image = Image.new("P", (8, 8))
    palette: list[int] = []
    for index in range(256):
        palette.extend((index, 255 - index, (index * 17) % 256))
    image.putpalette(palette)
    _fill(image, lambda x, y: (x + y * 8) % 16)
    return image


def _gradient_image(mode: str, pixel: Callable[[int, int], int | tuple[int, ...]]) -> Image.Image:
    image = Image.new(mode, (8, 8))
    _fill(image, pixel)
    return image


IMAGE_BUILDERS: dict[str, Callable[[], Image.Image]] = {
    "RGB": lambda: _gradient_image("RGB", lambda x, y: (x * 31, y * 29, (x + y) * 13)),
    "RGBA": lambda: _gradient_image("RGBA", lambda x, y: (x * 31, y * 29, 128, x * y * 4)),
    "L": lambda: _gradient_image("L", lambda x, y: x * 16 + y * 8),
    "LA": lambda: Image.new("LA", (4, 4), (128, 192)),
    "P": _palette_image,
}


def make_real_png(mode: str) -> bytes:
    """Create a PNG with real encoder output and non-trivial pixels."""
    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", f"real png corpus {mode}")

    if mode not in IMAGE_BUILDERS:
        raise ValueError(f"unsupported mode {mode}")
    image = IMAGE_BUILDERS[mode]()

    buffer = BytesIO()
    image.save(buffer, format="PNG", pnginfo=info)
    return buffer.getvalue()


@pytest.mark.parametrize("mode", ["RGB", "RGBA", "L", "P"])
def test_optimize_real_png_file_preserves_pixels(tmp_path: Path, mode: str) -> None:
    original = make_real_png(mode)
    input_path = tmp_path / f"{mode.lower()}.png"
    output_path = tmp_path / f"{mode.lower()}.optimized.png"
    input_path.write_bytes(original)

    optimize(input_path, output_path, level=4, strip="safe")

    assert_same_pixels(original, output_path.read_bytes())


@pytest.mark.parametrize("mode", ["RGB", "RGBA", "L", "P"])
def test_optimize_real_png_memory_preserves_pixels(mode: str) -> None:
    original = make_real_png(mode)

    optimized = optimize_from_memory(original, level=4, strip="safe")

    assert_same_pixels(original, optimized)


def test_optimize_real_png_memory_preserves_grayscale_alpha_pixels() -> None:
    original = make_real_png("LA")

    optimized = optimize_from_memory(original, level=1)

    assert_same_pixels(original, optimized)


def test_raw_image_rgba_preserves_pixels() -> None:
    raw_pixels = bytes(
        [
            255,
            0,
            0,
            255,
            0,
            255,
            0,
            128,
            0,
            0,
            255,
            64,
            255,
            255,
            255,
            0,
        ]
    )
    raw = RawImage(2, 2, ColorType.rgba, BitDepth.eight, raw_pixels)

    optimized = raw.create_optimized_png(level=3)

    assert decoded_rgba(optimized) == (
        (2, 2),
        raw_pixels,
    )


def test_raw_image_grayscale_transparency_preserves_pixels() -> None:
    raw = RawImage(2, 1, ColorType.grayscale, BitDepth.eight, bytes([0, 255]), transparent=0)

    optimized = raw.create_optimized_png(level=3)

    assert decoded_rgba(optimized) == (
        (2, 1),
        bytes([0, 0, 0, 0, 255, 255, 255, 255]),
    )


def test_raw_image_rgb_transparency_preserves_pixels() -> None:
    raw = RawImage(
        2,
        1,
        ColorType.rgb,
        BitDepth.eight,
        bytes([255, 0, 0, 0, 0, 255]),
        transparent=(255, 0, 0),
    )

    optimized = raw.create_optimized_png(level=3)

    assert decoded_rgba(optimized) == (
        (2, 1),
        bytes([255, 0, 0, 0, 0, 0, 255, 255]),
    )
