#!/usr/bin/env python3
"""Fetch current top-5 European league stadiums from Wikipedia into CSV."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable


LEAGUES = (
    "Premier League",
    "La Liga",
    "Serie A",
    "Bundesliga",
    "Ligue 1",
)

WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "stadium-quiz/1.0 (educational script)"


@dataclass
class Cell:
    text: str
    rowspan: int = 1
    colspan: int = 1


class TableHTMLParser(HTMLParser):
    """Extract raw table cells from the first wikitable in an HTML fragment."""

    def __init__(self) -> None:
        super().__init__()
        self.in_table = False
        self.table_depth = 0
        self.in_row = False
        self.in_cell = False
        self.capture_table = False
        self.current_row: list[Cell] = []
        self.current_cell_parts: list[str] = []
        self.current_cell_attrs: dict[str, str] = {}
        self.rows: list[list[Cell]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = {key: value or "" for key, value in attrs}

        if tag == "table":
            classes = attrs_dict.get("class", "")
            if not self.capture_table and "wikitable" in classes:
                self.capture_table = True
                self.in_table = True
                self.table_depth = 1
                return
            if self.in_table:
                self.table_depth += 1
            return

        if not self.in_table:
            return

        if tag == "tr":
            self.in_row = True
            self.current_row = []
            return

        if tag in {"th", "td"} and self.in_row:
            self.in_cell = True
            self.current_cell_parts = []
            self.current_cell_attrs = attrs_dict
            return

        if self.in_cell and tag == "br":
            self.current_cell_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "table" and self.in_table:
            self.table_depth -= 1
            if self.table_depth == 0:
                self.in_table = False
            return

        if not self.in_table:
            return

        if tag in {"th", "td"} and self.in_cell:
            text = clean_text("".join(self.current_cell_parts))
            rowspan = parse_span(self.current_cell_attrs.get("rowspan"))
            colspan = parse_span(self.current_cell_attrs.get("colspan"))
            self.current_row.append(Cell(text=text, rowspan=rowspan, colspan=colspan))
            self.in_cell = False
            return

        if tag == "tr" and self.in_row:
            if self.current_row:
                self.rows.append(self.current_row)
            self.current_row = []
            self.in_row = False

    def handle_data(self, data: str) -> None:
        if self.in_cell:
            self.current_cell_parts.append(data)


def parse_span(value: str | None) -> int:
    try:
        return max(1, int(value or "1"))
    except ValueError:
        return 1


def clean_text(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = re.sub(r"\[[^\]]*\]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def api_get(params: dict[str, str]) -> dict:
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(
        f"{WIKIPEDIA_API}?{query}",
        headers={"User-Agent": USER_AGENT},
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def current_season_years() -> tuple[int, int]:
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    start_year = now.year if now.month >= 7 else now.year - 1
    return start_year, start_year + 1


def page_title(league: str, start_year: int, end_year: int) -> str:
    return f"{start_year}\u2013{str(end_year)[-2:]} {league}"


def section_index_for(page: str, section_name: str) -> str:
    payload = api_get(
        {
            "action": "parse",
            "page": page,
            "prop": "sections",
            "format": "json",
        }
    )
    sections = payload["parse"]["sections"]
    for section in sections:
        if section["line"].strip().lower() == section_name.lower():
            return section["index"]
    raise ValueError(f"Section '{section_name}' not found in '{page}'")


def section_html(page: str, section_index: str) -> str:
    payload = api_get(
        {
            "action": "parse",
            "page": page,
            "prop": "text",
            "section": section_index,
            "format": "json",
        }
    )
    return payload["parse"]["text"]["*"]


def normalize_table(rows: list[list[Cell]]) -> list[list[str]]:
    pending: dict[int, tuple[str, int]] = {}
    output: list[list[str]] = []

    for raw_row in rows:
        row: list[str] = []
        col = 0

        def consume_pending() -> None:
            nonlocal col
            while col in pending:
                text, remaining = pending[col]
                row.append(text)
                if remaining <= 1:
                    del pending[col]
                else:
                    pending[col] = (text, remaining - 1)
                col += 1

        consume_pending()
        for cell in raw_row:
            consume_pending()
            for _ in range(cell.colspan):
                row.append(cell.text)
                if cell.rowspan > 1:
                    pending[col] = (cell.text, cell.rowspan - 1)
                col += 1
        consume_pending()
        output.append(row)

    return output


def parse_table(html: str) -> list[list[str]]:
    parser = TableHTMLParser()
    parser.feed(html)
    return normalize_table(parser.rows)


def find_column(headers: Iterable[str], *keywords: str) -> int:
    lowered = [header.lower() for header in headers]
    for idx, header in enumerate(lowered):
        if any(keyword in header for keyword in keywords):
            return idx
    raise ValueError(f"Could not find any of columns matching: {keywords}")


def extract_stadium_rows(league: str, season_page: str, table: list[list[str]]) -> list[dict[str, str]]:
    if not table:
        return []

    headers = table[0]
    team_idx = find_column(headers, "team", "club")
    location_idx = find_column(headers, "location")
    stadium_idx = find_column(headers, "stadium", "venue")
    capacity_idx = find_column(headers, "capacity")

    results: list[dict[str, str]] = []
    for row in table[1:]:
        if len(row) <= max(team_idx, location_idx, stadium_idx, capacity_idx):
            continue

        team = row[team_idx].strip()
        location = row[location_idx].strip()
        stadium = row[stadium_idx].strip()
        capacity = row[capacity_idx].strip()

        if not team or not stadium:
            continue

        results.append(
            {
                "league": league,
                "season_page": season_page,
                "team": team,
                "location": location,
                "stadium": stadium,
                "capacity": capacity,
                "alternate_venues": "",
                "wikipedia_url": f"https://en.wikipedia.org/wiki/{urllib.parse.quote(season_page.replace(' ', '_'))}",
            }
        )
    return results


def capacity_to_int(value: str) -> int:
    digits = re.sub(r"[^\d]", "", value)
    return int(digits) if digits else -1


def dedupe_team_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    grouped: dict[tuple[str, str], list[dict[str, str]]] = {}
    for row in rows:
        grouped.setdefault((row["league"], row["team"]), []).append(row)

    deduped: list[dict[str, str]] = []
    for _, team_rows in grouped.items():
        if len(team_rows) == 1:
            deduped.append(team_rows[0])
            continue

        ranked = sorted(
            team_rows,
            key=lambda row: (
                capacity_to_int(row["capacity"]),
                len(row["stadium"]),
            ),
            reverse=True,
        )
        chosen = dict(ranked[0])
        chosen["alternate_venues"] = " | ".join(
            f"{row['stadium']} ({row['location']}; {row['capacity']})"
            for row in ranked[1:]
        )
        deduped.append(chosen)

    return sorted(deduped, key=lambda row: (row["league"], row["team"]))


def fetch_league_rows(league: str, start_year: int, end_year: int) -> list[dict[str, str]]:
    season_page = page_title(league, start_year, end_year)
    section_idx = section_index_for(season_page, "Stadiums and locations")
    html = section_html(season_page, section_idx)
    table = parse_table(html)
    return extract_stadium_rows(league, season_page, table)


def write_csv(output_path: Path, rows: list[dict[str, str]]) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "league",
                "season_page",
                "team",
                "location",
                "stadium",
                "capacity",
                "alternate_venues",
                "wikipedia_url",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch current top-5 European league stadiums into CSV."
    )
    parser.add_argument(
        "-o",
        "--output",
        default="data/top5_stadiums.csv",
        help="Output CSV path. Default: %(default)s",
    )
    parser.add_argument(
        "--start-year",
        type=int,
        help="Override season start year, e.g. 2025 for the 2025–26 season.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    start_year, end_year = current_season_years()
    if args.start_year is not None:
        start_year = args.start_year
        end_year = start_year + 1

    all_rows: list[dict[str, str]] = []
    failures: list[str] = []

    for league in LEAGUES:
        try:
            rows = fetch_league_rows(league, start_year, end_year)
            all_rows.extend(rows)
            print(f"{league}: {len(rows)} rows", file=sys.stderr)
        except (KeyError, ValueError, urllib.error.URLError) as exc:
            failures.append(f"{league}: {exc}")

    if failures:
        for failure in failures:
            print(f"ERROR {failure}", file=sys.stderr)

    if not all_rows:
        print("No stadium rows fetched.", file=sys.stderr)
        return 1

    all_rows = dedupe_team_rows(all_rows)
    write_csv(Path(args.output), all_rows)
    print(f"Wrote {len(all_rows)} rows to {args.output}", file=sys.stderr)
    return 0 if not failures else 2


if __name__ == "__main__":
    raise SystemExit(main())
