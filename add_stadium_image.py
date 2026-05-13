#!/usr/bin/env python3
"""Download one stadium image and append it to the local catalog."""

from __future__ import annotations

import argparse
import csv
import mimetypes
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


BITMAP_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}
CATALOG_FIELDS = [
    "league",
    "team",
    "stadium",
    "location",
    "capacity",
    "commons_source_strategy",
    "commons_category",
    "wikidata_item",
    "file_title",
    "image_url",
    "description_url",
    "local_path",
    "mime",
    "size_bytes",
    "width",
    "height",
    "license_short_name",
    "license_url",
    "artist",
    "credit",
    "image_description",
]
USER_AGENT = "stadium-quiz/1.0 manual image importer"


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_rows(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CATALOG_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def filename_extension_from_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    ext = Path(parsed.path).suffix.lower()
    if ext in BITMAP_EXTENSIONS:
        return ext
    return ""


def next_index(stadium_dir: Path) -> int:
    max_index = 0
    for file_path in stadium_dir.iterdir() if stadium_dir.exists() else []:
        if not file_path.is_file():
            continue
        if file_path.suffix.lower() not in BITMAP_EXTENSIONS:
            continue
        prefix = file_path.stem.split("-", 1)[0]
        if prefix.isdigit():
            max_index = max(max_index, int(prefix))
    return max_index + 1


def normalize(value: str) -> str:
    return " ".join(value.strip().split()).casefold()


def find_catalog_match(
    rows: list[dict[str, str]],
    league: str,
    team: str,
    location: str,
) -> dict[str, str]:
    matches = [
        row
        for row in rows
        if normalize(row.get("league", "")) == normalize(league)
        and normalize(row.get("team", "")) == normalize(team)
        and normalize(row.get("location", "")) == normalize(location)
    ]
    if not matches:
        raise ValueError(
            f"No catalog row found for league={league!r}, team={team!r}, location={location!r}."
        )
    return matches[0]


def download_image(url: str, destination: Path) -> tuple[str, int]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        content_type = response.headers.get_content_type() or "application/octet-stream"
        payload = response.read()
    destination.write_bytes(payload)
    return content_type, len(payload)


def detect_extension(url: str, content_type: str) -> str:
    ext = filename_extension_from_url(url)
    if ext:
        return ext
    guessed = mimetypes.guess_extension(content_type, strict=False) or ""
    if guessed == ".jpe":
        guessed = ".jpg"
    if guessed.lower() in BITMAP_EXTENSIONS:
        return guessed.lower()
    raise ValueError(f"Could not determine a supported image extension for content type {content_type!r}.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download one stadium image and append it to the image catalog."
    )
    parser.add_argument("--league", required=True, help="League name, e.g. 'La Liga'")
    parser.add_argument("--team", required=True, help="Team name, e.g. 'Barcelona'")
    parser.add_argument("--location", required=True, help="Location name, e.g. 'Barcelona'")
    parser.add_argument("--url", required=True, help="Direct image URL to download")
    parser.add_argument(
        "--catalog",
        default="data/stadium_images_catalog.csv",
        help="Catalog CSV path.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    catalog_path = Path(args.catalog)
    rows = read_rows(catalog_path)
    match = find_catalog_match(rows, args.league, args.team, args.location)

    stadium_dir = Path(match["local_path"]).parent
    stadium_dir.mkdir(parents=True, exist_ok=True)

    try:
        content_type, size_bytes = download_image(args.url, stadium_dir / "__tmp__")
    except urllib.error.URLError as exc:
        print(f"Download failed: {exc}", file=sys.stderr)
        return 2

    try:
        ext = detect_extension(args.url, content_type)
        image_index = next_index(stadium_dir)
        destination = stadium_dir / f"{image_index:02d}{ext}"
        tmp_path = stadium_dir / "__tmp__"
        tmp_path.rename(destination)
    except Exception as exc:  # noqa: BLE001
        tmp_path = stadium_dir / "__tmp__"
        if tmp_path.exists():
            tmp_path.unlink()
        print(f"Import failed: {exc}", file=sys.stderr)
        return 2

    new_row = {field: "" for field in CATALOG_FIELDS}
    new_row.update(
        {
            "league": match.get("league", ""),
            "team": match.get("team", ""),
            "stadium": match.get("stadium", ""),
            "location": match.get("location", ""),
            "capacity": match.get("capacity", ""),
            "commons_source_strategy": "manual-url",
            "file_title": Path(urllib.parse.urlparse(args.url).path).name,
            "image_url": args.url,
            "local_path": str(destination),
            "mime": content_type,
            "size_bytes": str(size_bytes),
        }
    )
    rows.append(new_row)
    write_rows(catalog_path, rows)
    print(f"Added {destination} and appended catalog row to {catalog_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
