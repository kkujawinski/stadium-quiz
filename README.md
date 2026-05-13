# Top 5 League Stadiums CSV

Fetches current top-5 European league stadium data from Wikipedia season pages and stores it in CSV.

## Usage

```bash
python3 fetch_top5_stadiums.py
```

Default output:

```text
data/top5_stadiums.csv
```

Choose a custom output path:

```bash
python3 fetch_top5_stadiums.py --output /tmp/top5_stadiums.csv
```

Override season start year:

```bash
python3 fetch_top5_stadiums.py --start-year 2025
```

Download images from Wikimedia Commons and create a CSV catalog:

```bash
python3 fetch_commons_stadium_images.py --input data/top5_stadiums.csv --limit 5 --request-delay 2.0
```

Limit the run during testing:

```bash
python3 fetch_commons_stadium_images.py --max-stadiums 3 --limit 2 --request-delay 2.0
```

If Wikimedia Commons starts returning `429 Too Many Requests`, increase `--request-delay` further.

## Output columns

- `league`
- `season_page`
- `team`
- `location`
- `stadium`
- `capacity`
- `alternate_venues`
- `wikipedia_url`

When Wikipedia lists multiple venues for one club, the script keeps one row per team and stores the other venues in `alternate_venues`.

The image catalog CSV contains licensing and attribution fields from Wikimedia Commons, plus the local downloaded file path for each image.

## Add one extra image manually

Download a direct image URL into the correct stadium folder and append it to the catalog:

```bash
python3 add_stadium_image.py \
  --league "La Liga" \
  --team "Barcelona" \
  --location "Barcelona" \
  --url "https://example.com/camp-nou.jpg"
```

The script looks up the existing stadium entry from `data/stadium_images_catalog.csv`, saves the file as the next numbered image in that stadium directory, and appends a new catalog row with `commons_source_strategy=manual-url`.

## Resize all images

Resize every image under `data/stadium_images` in place to fit inside `1200x1200` while preserving aspect ratio:

```bash
python3 resize_stadium_images.py
```

Preview changes without writing files:

```bash
python3 resize_stadium_images.py --dry-run
```

Use different bounds if needed:

```bash
python3 resize_stadium_images.py --max-width 1600 --max-height 1200
```

This script requires Pillow:

```bash
python3 -m pip install Pillow
```
