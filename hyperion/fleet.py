"""Sanctions population drawn from AIS presence, independent of the outcome.

For each year, the GFW 4Wings AIS presence report lists the vessels of the
configured types seen inside the configured sea areas (default: the Arabian Sea
and Bay of Bengal approaches to India) on evenly spaced sample days. Vessels
with an IMO number form that year's frame. At a cutoff T the population is the
frame for the year before T, so membership uses only information before T.

Tankers are then kept using GFW identity ship types (or the Tokyo MoU type when
the vessel is also in that file). Presence counts AIS transmissions, so a
vessel dark on every sample day is missed; that bias works against finding
dark-fleet vessels, not for it.
"""
from __future__ import annotations

import asyncio
import json
import re
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from . import gfw

IMO7 = re.compile(r"^\d{7}$")


def sample_windows(year, n, days):
    start = date(year, 1, 1)
    step = 365 // n
    return [(start + timedelta(days=step * i + step // 2), start + timedelta(days=step * i + step // 2 + days))
            for i in range(n)]


async def _presence(client, box, s, e, filters):
    res = await gfw._with_retry(lambda: client.fourwings.create_ais_presence_report(
        spatial_resolution="LOW", group_by="VESSEL_ID", temporal_resolution="ENTIRE",
        filters=filters, start_date=s.isoformat(), end_date=e.isoformat(), spatial_aggregation=True,
        geojson={"type": "Polygon", "coordinates": [[[box[0], box[1]], [box[2], box[1]], [box[2], box[3]],
                                                     [box[0], box[3]], [box[0], box[1]]]]}))
    return gfw._dump(res.data())


def filter_sets(fc):
    """(file suffix, filters) pairs. The base set keeps its old file names, so earlier downloads are reused;
    each extra set is stored beside it with its own suffix and never overwrites the base files."""
    out = [("", fc["presence_filters"])]
    for x in fc.get("extra_presence", []):
        out.append((f"__{x['suffix']}", x["filters"]))
    return out


async def _build_year(client, year, fc, cache: Path):
    rows = []
    for s, e in sample_windows(year, fc["sample_days_per_year"], fc["window_days"]):
        for name, box in fc["areas"].items():
            for suf, filters in filter_sets(fc):
                p = cache / f"{year}_{s}_{name}{suf}.json"
                if p.exists():
                    data = json.loads(p.read_text())
                else:
                    try:
                        data = await _presence(client, box, s, e, filters)
                    except gfw.GFWStop as stop:
                        raise SystemExit(f"GFW stopped during presence reports: {stop}. Cached files are kept.")
                    except Exception as exc:
                        print(f"   presence {name}{suf} {s}: failed ({type(exc).__name__}), skipped")
                        continue
                    p.write_text(json.dumps(data))
                for r in data:
                    rows.append({"year": year, "sample_day": str(s), "area": name, "filter_set": suf or "base",
                                 "imo": str(r.get("imo") or ""), "mmsi": r.get("mmsi"), "flag": r.get("flag"),
                                 "ship_name": r.get("ship_name"), "gfw_vessel_type": r.get("vessel_type"),
                                 "vessel_id": r.get("vessel_id")})
    return rows


def build_frames(cfg, root: Path, years):
    fc = cfg["fleet"]
    cache = root / fc["cache"]
    cache.mkdir(parents=True, exist_ok=True)
    client = gfw.client_from_env()
    gfw.configure(cfg["gfw"])

    async def run():
        out = []
        for y in sorted(set(years)):
            out += await _build_year(client, y, fc, cache)
        return out

    df = pd.DataFrame(asyncio.run(run()))
    if df.empty:
        return df
    df = df[df.imo.str.match(IMO7)]
    return df.drop_duplicates(["sample_day", "area", "imo"])


def load_frames(cfg, root: Path, years):
    """Frames from cache only (no API calls). Reads exactly the files build_frames would read for the current
    sample days and areas, so a cached run uses the same population as an online run. Older cache files from
    other settings (quick mode, earlier areas) are ignored; reading them in run 14 changed the population and the
    seeded sample, and 45% of sampled negatives had never been fetched."""
    fc = cfg["fleet"]
    cache = root / fc["cache"]
    rows, expected, found = [], 0, 0
    for y in years:
        for s, e in sample_windows(y, fc["sample_days_per_year"], fc["window_days"]):
            for name in fc["areas"]:
              for suf, _ in filter_sets(fc):
                expected += 1
                p = cache / f"{y}_{s}_{name}{suf}.json"
                if not p.exists():
                    continue
                found += 1
                for r in json.loads(p.read_text()):
                    rows.append({"year": y, "sample_day": str(s), "area": name, "filter_set": suf or "base",
                                 "imo": str(r.get("imo") or ""),
                                 "flag": r.get("flag"),
                                 "ship_name": r.get("ship_name"), "gfw_vessel_type": r.get("vessel_type"),
                                 "vessel_id": r.get("vessel_id")})
    print(f"   cached presence files for current settings: {found} of {expected}")
    df = pd.DataFrame(rows)
    return df[df.imo.str.match(IMO7)].drop_duplicates(["sample_day", "area", "imo"]) if len(df) else df


def is_tanker(identity, tokyo_type=None):
    if tokyo_type and "tank" in str(tokyo_type).lower():
        return True
    for c in (identity or {}).get("combined_sources_info") or []:
        for st in c.get("ship_types") or []:
            if "TANK" in str(st.get("name", "")).upper():
                return True
    return False


def static_from_identity(identity):
    reg = ((identity or {}).get("registry_info") or [{}])
    reg = reg[0] if reg else {}
    by = None
    for x in (identity or {}).get("registry_info") or []:
        for ef in x.get("extra_fields") or []:
            if ef.get("built_year"):
                by = ef["built_year"]
    try:
        by = int(str(by)[:4]) if by else None
    except ValueError:
        by = None
    return {"gross_tonnage": reg.get("tonnage_gt"), "build_year": by, "dwt": None}
