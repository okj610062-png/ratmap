# 🐀 US Rat Map

Interactive map of rodent complaints & baiting data across US cities, consolidated from municipal 311 open-data APIs (Socrata).

**Live:** https://okj610062-png.github.io/ratmap/

## Cities covered
| City | Dataset | Records (geocoded) | Coverage |
|------|---------|--------------------|----------|
| New York City | [311 Service Requests](https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2010-to-Present/erm2-nwe9) — `complaint_type='Rodent'` | 245,097 | 2020-01 → 2026-12 |
| Chicago | [311 Rodent Baiting](https://data.cityofchicago.org/Service-Requests/311-Service-Requests-Rodent-Baiting-No-Duplic/uqhs-j723) | 298,412 | 1999-11 → 2018-12 (historical, series ended) |
| Cambridge MA | [Smart Rat Boxes](https://data.cambridgema.gov/Infrastructure/Smart-Rat-Boxes/78bs-b5ig) | 550 | device locations + 2026 monthly catch counts |

## Features
- Interactive Leaflet map, one circle per ~1km grid cell (radius ∝ √complaints)
- Filter by city; date-range filter applied to each city's monthly statistics
- Per-city stats: type breakdown + monthly trend sparklines
- Download filtered cells as CSV
- Dark theme, mobile responsive

## Data pipeline
`data_pipeline.py` fetches all three sources with pagination, retries, and standardizes records to `{city, source_id, date, lat, lon, type_original, type_standard}` where `type_standard ∈ {sighting, baiting, inspection, signs}`. Records without coordinates are skipped (NYC 1,565 · Chicago 24 · Cambridge 1).

Aggregate output (`data/aggregate.json`, 1560 grid cells) powers the site. Re-run `python3 data_pipeline.py` to refresh — the Socrata endpoints are live, so new NYC 311 records appear automatically.

## Limitations
- Complaint volume does **not** necessarily reflect actual rat population size (reporting propensity varies by neighborhood).
- Chicago's rodent-baiting series ended in 2018; Cambridge data has no per-record timestamps (monthly counts per device, stamped 2026-01).
- Grid cells are ~0.01° aggregates for performance; raw 544k records stay in `data/combined.csv` (gitignored).

Built for the [poidh bounty #1570](https://poidh.xyz/base/bounty/1570).
