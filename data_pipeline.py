#!/usr/bin/env python3
"""Fetch rat complaint data from three US city Socrata APIs and standardize it.

No API key required; every request sends a User-Agent of "RatMap/1.0".

Sources:
  - NYC 311 (Rodent complaints)
  - Chicago Rodent Baiting service requests
  - Cambridge Smart Rat Boxes

Output: data/combined.json and data/combined.csv
"""

import csv
import json
import os
import sys
import time

import requests

USER_AGENT = "RatMap/1.0"
PAGE_LIMIT = 50000
MAX_RETRIES = 3
BACKOFF_SECONDS = 5

STANDARD_TYPES = ["sighting", "baiting", "inspection", "signs"]

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
OUTPUT_JSON = os.path.join(OUTPUT_DIR, "combined.json")
OUTPUT_CSV = os.path.join(OUTPUT_DIR, "combined.csv")
CSV_FIELDS = ["city", "source_id", "date", "lat", "lon", "type_original", "type_standard"]

NYC_URL = "https://data.cityofnewyork.us/resource/erm2-nwe9.json"
CHICAGO_URL = "https://data.cityofchicago.org/resource/uqhs-j723.json"
CAMBRIDGE_URL = "https://data.cambridgema.gov/resource/78bs-b5ig.json"


def _headers():
    return {"User-Agent": USER_AGENT, "Accept": "application/json"}


def fetch_page(url, params):
    """Fetch a single page with up to MAX_RETRIES attempts and 5s backoff."""
    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.get(url, params=params, headers=_headers(), timeout=60)
            response.raise_for_status()
            return response.json()
        except Exception as exc:  # noqa: BLE001 - retry on any transport/HTTP error
            last_error = exc
            print(
                "  request failed (attempt %d/%d): %s" % (attempt, MAX_RETRIES, exc),
                file=sys.stderr,
            )
            if attempt < MAX_RETRIES:
                time.sleep(BACKOFF_SECONDS)
    raise RuntimeError("giving up after %d attempts: %s" % (MAX_RETRIES, last_error))


def fetch_all(url, base_params):
    """Paginate through a Socrata dataset using $limit and $offset."""
    records = []
    offset = 0
    while True:
        params = dict(base_params)
        params["$limit"] = PAGE_LIMIT
        params["$offset"] = offset
        page = fetch_page(url, params)
        if not page:
            break
        records.extend(page)
        if len(page) < PAGE_LIMIT:
            break
        offset += PAGE_LIMIT
    return records


def _to_float(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _clean(value):
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def standardize_type(original):
    """Map a raw complaint/box type to one of STANDARD_TYPES."""
    if not original:
        return "sighting"
    text = original.lower()
    if any(word in text for word in ("bait", "box", "pipe", "trap", "device")):
        return "baiting"
    if any(word in text for word in ("inspect", "investigat", "survey", "follow")):
        return "inspection"
    if any(word in text for word in ("sign", "track", "dropping", "evidence")):
        return "signs"
    if any(word in text for word in ("rat", "rodent", "mice", "mouse", "sighting", "seen", "vision", "report", "complaint")):
        return "sighting"
    return "sighting"


def standardize(city, source_id, date, lat, lon, type_original):
    type_standard = standardize_type(type_original)
    if type_standard not in STANDARD_TYPES:
        type_standard = "sighting"
    return {
        "city": city,
        "source_id": _clean(source_id),
        "date": _clean(date),
        "lat": _to_float(lat),
        "lon": _to_float(lon),
        "type_original": _clean(type_original),
        "type_standard": type_standard,
    }


def fetch_nyc():
    params = {
        "$where": "complaint_type='Rodent'",
        "$select": "created_date,descriptor,city,incident_zip,latitude,longitude,unique_key",
    }
    raw = fetch_all(NYC_URL, params)
    out = []
    for rec in raw:
        out.append(
            standardize(
                "NYC",
                rec.get("unique_key"),
                rec.get("created_date"),
                rec.get("latitude"),
                rec.get("longitude"),
                rec.get("descriptor"),
            )
        )
    return out


def fetch_chicago():
    params = {
        "$select": "creation_date,service_request_number,type_of_service_request,latitude,longitude,zip_code,status",
    }
    raw = fetch_all(CHICAGO_URL, params)
    out = []
    for rec in raw:
        out.append(
            standardize(
                "Chicago",
                rec.get("service_request_number"),
                rec.get("creation_date"),
                rec.get("latitude"),
                rec.get("longitude"),
                rec.get("type_of_service_request"),
            )
        )
    return out


def fetch_cambridge():
    # Cambridge Smart Boxes has no per-record creation date; it exposes monthly
    # catch/kill counts per device. We stamp the most recent reporting year.
    params = {
        "$select": "serial_number,device_name,device_type,latitude,longitude",
    }
    raw = fetch_all(CAMBRIDGE_URL, params)
    nominal_date = "2026-01-01"
    out = []
    for rec in raw:
        # Prefer explicit lat/lon fields, fall back to GeoJSON coordinates.
        lat = rec.get("latitude")
        lon = rec.get("longitude")
        if lat is None or lon is None:
            coords = rec.get("coordinates") or {}
            if isinstance(coords, dict):
                coord_list = coords.get("coordinates") or []
                if len(coord_list) == 2:
                    lon, lat = coord_list[0], coord_list[1]
        type_original = rec.get("device_type") or "Smart Rat Box"
        out.append(
            standardize(
                "Cambridge",
                rec.get("serial_number"),
                nominal_date,
                lat,
                lon,
                type_original,
            )
        )
    return out


def summarize(city, records):
    total = len(records)
    kept = [r for r in records if r["lat"] is not None and r["lon"] is not None]
    skipped = total - len(kept)
    return {
        "city": city,
        "total": total,
        "kept": len(kept),
        "skipped_no_coords": skipped,
        "records": kept,
    }


def write_outputs(records):
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    with open(OUTPUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(records, fh, indent=2)
    with open(OUTPUT_CSV, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(records)


def main():
    sources = [
        ("NYC", fetch_nyc),
        ("Chicago", fetch_chicago),
        ("Cambridge", fetch_cambridge),
    ]

    all_records = []
    print("Fetching rat complaint data...\n")
    for city, fetcher in sources:
        try:
            records = fetcher()
        except Exception as exc:  # noqa: BLE001 - report and continue with other cities
            print("  [%s] FAILED: %s" % (city, exc))
            continue
        stats = summarize(city, records)
        all_records.extend(stats["records"])
        print(
            "  [%s] fetched=%d kept=%d skipped_no_coords=%d"
            % (city, stats["total"], stats["kept"], stats["skipped_no_coords"])
        )

    write_outputs(all_records)
    print(
        "\nWrote %d records to %s and %s"
        % (len(all_records), OUTPUT_JSON, OUTPUT_CSV)
    )


if __name__ == "__main__":
    main()
