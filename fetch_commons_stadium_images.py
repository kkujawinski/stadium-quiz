#!/usr/bin/env python3
"""Download stadium images from Wikimedia Commons and catalog them in CSV."""

from __future__ import annotations

import argparse
import csv
import concurrent.futures
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import unicodedata
from pathlib import Path
from typing import Any


WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
COMMONS_FILE_BASE = "https://commons.wikimedia.org/wiki/"
USER_AGENT = "stadium-quiz/1.0 (educational script)"
REQUEST_DELAY_SECONDS = 1.5
MAX_RETRIES = 5
BITMAP_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}


def open_url(request: urllib.request.Request, timeout: int, request_delay: float) -> bytes:
    last_error: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code != 429 or attempt == MAX_RETRIES:
                raise
            retry_after = exc.headers.get("Retry-After")
            if retry_after and retry_after.isdigit():
                time.sleep(float(retry_after))
        except urllib.error.URLError as exc:
            last_error = exc
            if attempt == MAX_RETRIES:
                raise
        time.sleep(request_delay * (2**attempt))
    if last_error:
        raise last_error
    raise RuntimeError("Failed to open URL")


def api_get(url: str, params: dict[str, str], request_delay: float) -> dict[str, Any]:
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(
        f"{url}?{query}",
        headers={"User-Agent": USER_AGENT},
    )
    return json.loads(open_url(request, timeout=60, request_delay=request_delay).decode("utf-8"))


def read_input_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    text = html.unescape(value)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def slugify(value: str) -> str:
    value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    )
    value = value.lower()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return value.strip("-") or "stadium"


def filename_extension(filename: str) -> str:
    lower = filename.lower()
    for ext in sorted(BITMAP_EXTENSIONS, key=len, reverse=True):
        if lower.endswith(ext):
            return ext
    return Path(filename).suffix.lower()


def is_bitmap_file(title: str) -> bool:
    return filename_extension(title) in BITMAP_EXTENSIONS


def stadium_output_dir(output_dir: Path, row: dict[str, str]) -> Path:
    return output_dir / slugify(row["league"]) / slugify(row["team"]) / slugify(row["stadium"])


def existing_bitmap_files(path: Path) -> list[Path]:
    if not path.exists():
        return []
    return sorted(
        child
        for child in path.iterdir()
        if child.is_file() and child.suffix.lower() in BITMAP_EXTENSIONS
    )


def next_index_for_existing_files(files: list[Path]) -> int:
    max_index = 0
    for file_path in files:
        match = re.match(r"^(\d+)", file_path.stem)
        if match:
            max_index = max(max_index, int(match.group(1)))
    return max_index + 1


def wikipedia_page_title(row: dict[str, str]) -> str:
    return row["stadium"]


def fetch_wikidata_item(title: str, request_delay: float) -> str | None:
    payload = api_get(
        WIKIPEDIA_API,
        {
            "action": "query",
            "prop": "pageprops",
            "titles": title,
            "format": "json",
        },
        request_delay,
    )
    pages = payload.get("query", {}).get("pages", {})
    for page in pages.values():
        pageprops = page.get("pageprops", {})
        wikibase_item = pageprops.get("wikibase_item")
        if wikibase_item:
            return wikibase_item
    return None


def fetch_commons_category_from_wikidata(qid: str, request_delay: float) -> str | None:
    payload = api_get(
        "https://www.wikidata.org/w/api.php",
        {
            "action": "wbgetentities",
            "ids": qid,
            "props": "claims|sitelinks",
            "format": "json",
        },
        request_delay,
    )
    entity = payload.get("entities", {}).get(qid, {})
    sitelinks = entity.get("sitelinks", {})
    commonswiki = sitelinks.get("commonswiki")
    if commonswiki and commonswiki.get("title", "").startswith("Category:"):
        return commonswiki["title"]

    claims = entity.get("claims", {})
    for statement in claims.get("P373", []):
        mainsnak = statement.get("mainsnak", {})
        datavalue = mainsnak.get("datavalue", {})
        value = datavalue.get("value")
        if isinstance(value, str) and value:
            return f"Category:{value}"
    return None


def fetch_category_files(category_title: str, limit: int, request_delay: float) -> list[str]:
    results: list[str] = []
    cont: str | None = None

    while len(results) < limit:
        params = {
            "action": "query",
            "list": "categorymembers",
            "cmtitle": category_title,
            "cmtype": "file",
            "cmlimit": str(min(50, limit * 3)),
            "format": "json",
        }
        if cont:
            params["cmcontinue"] = cont
        payload = api_get(COMMONS_API, params, request_delay)
        for member in payload.get("query", {}).get("categorymembers", []):
            title = member.get("title", "")
            if is_bitmap_file(title):
                results.append(title)
                if len(results) >= limit:
                    break
        cont = payload.get("continue", {}).get("cmcontinue")
        if not cont:
            break
        time.sleep(request_delay)

    return results


def search_commons_files(search_term: str, limit: int, request_delay: float) -> list[str]:
    payload = api_get(
        COMMONS_API,
        {
            "action": "query",
            "generator": "search",
            "gsrsearch": f'intitle:"{search_term}" filetype:bitmap',
            "gsrnamespace": "6",
            "gsrlimit": str(limit * 3),
            "prop": "info",
            "format": "json",
        },
        request_delay,
    )
    pages = payload.get("query", {}).get("pages", {})
    titles = [page.get("title", "") for page in pages.values()]
    return [title for title in titles if is_bitmap_file(title)][:limit]


def fetch_file_metadata(file_titles: list[str], request_delay: float) -> list[dict[str, str]]:
    if not file_titles:
        return []

    payload = api_get(
        COMMONS_API,
        {
            "action": "query",
            "titles": "|".join(file_titles),
            "prop": "imageinfo|info",
            "iiprop": "url|size|mime|extmetadata",
            "format": "json",
        },
        request_delay,
    )
    pages = payload.get("query", {}).get("pages", {})
    output: list[dict[str, str]] = []
    for page in pages.values():
        title = page.get("title", "")
        imageinfo = page.get("imageinfo", [])
        if not imageinfo:
            continue
        info = imageinfo[0]
        extmetadata = info.get("extmetadata", {})
        output.append(
            {
                "file_title": title,
                "image_url": info.get("url", ""),
                "description_url": f"{COMMONS_FILE_BASE}{urllib.parse.quote(title.replace(' ', '_'))}",
                "mime": info.get("mime", ""),
                "size_bytes": str(info.get("size", "")),
                "width": str(info.get("width", "")),
                "height": str(info.get("height", "")),
                "license_short_name": clean_text(extmetadata.get("LicenseShortName", {}).get("value")),
                "license_url": clean_text(extmetadata.get("LicenseUrl", {}).get("value")),
                "artist": clean_text(extmetadata.get("Artist", {}).get("value")),
                "credit": clean_text(extmetadata.get("Credit", {}).get("value")),
                "image_description": clean_text(extmetadata.get("ImageDescription", {}).get("value")),
            }
        )
    return output


def download_file(url: str, destination: Path, request_delay: float) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    destination.write_bytes(open_url(request, timeout=120, request_delay=request_delay))


def unique_destination(path: Path) -> Path:
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    counter = 2
    while True:
        candidate = path.with_name(f"{stem}-{counter}{suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def fetch_images_for_row(
    row: dict[str, str], limit: int, output_dir: Path, request_delay: float
) -> tuple[list[dict[str, str]], bool]:
    stadium = row["stadium"]
    team = row["team"]
    league = row["league"]
    stadium_dir = stadium_output_dir(output_dir, row)
    existing_files = existing_bitmap_files(stadium_dir)
    if len(existing_files) >= limit:
        return [], True

    qid = fetch_wikidata_item(wikipedia_page_title(row), request_delay)
    category = fetch_commons_category_from_wikidata(qid, request_delay) if qid else None

    file_titles: list[str] = []
    source_strategy = ""

    if category:
        file_titles = fetch_category_files(category, limit, request_delay)
        source_strategy = f"commons-category:{category}"

    if not file_titles:
        file_titles = search_commons_files(stadium, limit, request_delay)
        source_strategy = f"commons-search:{stadium}"

    if not file_titles and team and team.lower() not in stadium.lower():
        search_term = f"{stadium} {team}"
        file_titles = search_commons_files(search_term, limit, request_delay)
        source_strategy = f"commons-search:{search_term}"

    metadata_rows = fetch_file_metadata(file_titles[:limit], request_delay)

    stadium_dir.mkdir(parents=True, exist_ok=True)
    next_index = next_index_for_existing_files(existing_files)

    catalog_rows: list[dict[str, str]] = []
    for item in metadata_rows:
        ext = filename_extension(item["file_title"]) or ".jpg"
        destination = unique_destination(stadium_dir / f"{next_index:02d}{ext}")
        download_file(item["image_url"], destination, request_delay)
        catalog_rows.append(
            {
                "league": league,
                "team": team,
                "stadium": stadium,
                "location": row.get("location", ""),
                "capacity": row.get("capacity", ""),
                "commons_source_strategy": source_strategy,
                "commons_category": category or "",
                "wikidata_item": qid or "",
                "file_title": item["file_title"],
                "image_url": item["image_url"],
                "description_url": item["description_url"],
                "local_path": str(destination),
                "mime": item["mime"],
                "size_bytes": item["size_bytes"],
                "width": item["width"],
                "height": item["height"],
                "license_short_name": item["license_short_name"],
                "license_url": item["license_url"],
                "artist": item["artist"],
                "credit": item["credit"],
                "image_description": item["image_description"],
            }
        )
        next_index += 1
        time.sleep(request_delay)

    return catalog_rows, False


def write_catalog_csv(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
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
            ],
        )
        writer.writeheader()
        writer.writerows(rows)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download Wikimedia Commons stadium images and catalog them in CSV."
    )
    parser.add_argument(
        "--input",
        default="data/top5_stadiums.csv",
        help="Input CSV from fetch_top5_stadiums.py",
    )
    parser.add_argument(
        "--output-dir",
        default="data/stadium_images",
        help="Directory where images will be downloaded.",
    )
    parser.add_argument(
        "--catalog",
        default="data/stadium_images_catalog.csv",
        help="Output CSV catalog path.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=5,
        help="How many images to download per stadium.",
    )
    parser.add_argument(
        "--max-stadiums",
        type=int,
        help="Optional limit for test runs.",
    )
    parser.add_argument(
        "--request-delay",
        type=float,
        default=REQUEST_DELAY_SECONDS,
        help="Delay in seconds between Wikimedia requests. Increase this if you hit 429 limits.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="How many stadiums to process concurrently.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    rows = read_input_rows(Path(args.input))
    if args.max_stadiums is not None:
        rows = rows[: args.max_stadiums]

    all_catalog_rows: list[dict[str, str]] = []
    failures = 0
    skipped = 0
    output_dir = Path(args.output_dir)

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        future_to_row = {}
        for idx, row in enumerate(rows, start=1):
            stadium_label = f"{row['league']} | {row['team']} | {row['stadium']}"
            print(f"[{idx}/{len(rows)}] queued {stadium_label}", file=sys.stderr)
            future = executor.submit(
                fetch_images_for_row,
                row,
                args.limit,
                output_dir,
                args.request_delay,
            )
            future_to_row[future] = row

        for future in concurrent.futures.as_completed(future_to_row):
            row = future_to_row[future]
            stadium_label = f"{row['league']} | {row['team']} | {row['stadium']}"
            try:
                catalog_rows, was_skipped = future.result()
                if was_skipped:
                    skipped += 1
                    print(f"  skipped existing: {stadium_label}", file=sys.stderr)
                    continue
                all_catalog_rows.extend(catalog_rows)
                print(f"  downloaded: {len(catalog_rows)} for {stadium_label}", file=sys.stderr)
            except urllib.error.URLError as exc:
                failures += 1
                print(f"  ERROR network for {stadium_label}: {exc}", file=sys.stderr)
            except Exception as exc:  # noqa: BLE001
                failures += 1
                print(f"  ERROR for {stadium_label}: {exc}", file=sys.stderr)

    write_catalog_csv(Path(args.catalog), all_catalog_rows)
    print(
        f"Wrote {len(all_catalog_rows)} image rows to {args.catalog} with {failures} failures and {skipped} skips",
        file=sys.stderr,
    )
    return 0 if failures == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
