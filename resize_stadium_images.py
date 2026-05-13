#!/usr/bin/env python3
"""Resize stadium images in-place to a maximum bounding box."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    from PIL import Image
except ImportError as exc:  # pragma: no cover - import guard
    raise SystemExit(
        "Pillow is required. Install it with: python3 -m pip install Pillow"
    ) from exc


BITMAP_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}
DEFAULT_MAX_WIDTH = 1200
DEFAULT_MAX_HEIGHT = 1200


def iter_images(root: Path) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*")
        if path.is_file() and path.suffix.lower() in BITMAP_EXTENSIONS
    )


def resize_image(path: Path, max_width: int, max_height: int) -> tuple[bool, tuple[int, int], tuple[int, int]]:
    with Image.open(path) as image:
        original_size = image.size
        if image.width <= max_width and image.height <= max_height:
            return False, original_size, original_size

        resized = image.copy()
        resized.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
        resized.save(path)
        return True, original_size, resized.size


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Resize all stadium images in-place while keeping aspect ratio."
    )
    parser.add_argument(
        "--root",
        default="data/stadium_images",
        help="Directory containing the images to resize.",
    )
    parser.add_argument(
        "--max-width",
        type=int,
        default=DEFAULT_MAX_WIDTH,
        help=f"Maximum output width. Default: {DEFAULT_MAX_WIDTH}",
    )
    parser.add_argument(
        "--max-height",
        type=int,
        default=DEFAULT_MAX_HEIGHT,
        help=f"Maximum output height. Default: {DEFAULT_MAX_HEIGHT}",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report what would change without writing files.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = Path(args.root)

    if args.max_width < 1 or args.max_height < 1:
        print("max-width and max-height must be positive integers.", file=sys.stderr)
        return 2

    if not root.exists():
        print(f"Image root does not exist: {root}", file=sys.stderr)
        return 2

    images = iter_images(root)
    if not images:
        print(f"No images found under {root}", file=sys.stderr)
        return 2

    resized_count = 0
    skipped_count = 0

    for path in images:
        try:
            with Image.open(path) as image:
                original_size = image.size
                needs_resize = image.width > args.max_width or image.height > args.max_height
        except OSError as exc:
            print(f"SKIP unreadable {path}: {exc}", file=sys.stderr)
            skipped_count += 1
            continue

        if not needs_resize:
            skipped_count += 1
            continue

        if args.dry_run:
            with Image.open(path) as preview:
                preview.thumbnail((args.max_width, args.max_height), Image.Resampling.LANCZOS)
                print(
                    f"WOULD RESIZE {path}: {original_size[0]}x{original_size[1]} -> {preview.size[0]}x{preview.size[1]}"
                )
            resized_count += 1
            continue

        try:
            _, _, new_size = resize_image(path, args.max_width, args.max_height)
        except OSError as exc:
            print(f"SKIP failed {path}: {exc}", file=sys.stderr)
            skipped_count += 1
            continue

        print(f"RESIZED {path}: {original_size[0]}x{original_size[1]} -> {new_size[0]}x{new_size[1]}")
        resized_count += 1

    print(
        f"Processed {len(images)} images. Resized: {resized_count}. Unchanged or skipped: {skipped_count}.",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
