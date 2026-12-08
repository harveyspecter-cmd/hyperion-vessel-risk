"""UK Sanctions List (FCDO) as a dated source of ship designations.

The CSV published at gov.uk/government/publications/the-uk-sanctions-list
carries, for each designated ship, its IMO number and "Date Designated".
The parser finds the header row and the relevant columns by name, so small
format changes do not break it. Output rows match the events table:
imo, kind="sanction", date, date_source="uk_date_designated", authority="UK".
"""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd
import requests

PAGE = "https://www.gov.uk/government/publications/the-uk-sanctions-list"
IMO_RE = re.compile(r"(?<!\d)(\d{7})(?!\d)")  # matches "IMO9562233", "IMO 9562233" and "9562233"


def download(dest: Path, headers=None):
    """Find the CSV link on the publication page and download it."""
    if dest.exists() and dest.stat().st_size > 10000:
        return "cached"
    html = requests.get(PAGE, timeout=60, headers=headers).text
    links = re.findall(r'href="([^"]+\.csv[^"]*)"', html, flags=re.I)
    if not links:
        return None
    url = urljoin(PAGE, links[0])
    r = requests.get(url, timeout=120, headers=headers)
    r.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(r.content)
    return url


def _date(s):
    s = str(s or "").strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d %B %Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s[:10] if fmt == "%Y-%m-%d" else s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def parse(path: Path) -> pd.DataFrame:
    text = path.read_bytes().decode("utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(text)))
    h = next((i for i, r in enumerate(rows[:20]) if any("date designated" in c.lower() for c in r)), None)
    if h is None:
        raise ValueError("UK list: no header row with 'Date Designated' found")
    head = [c.strip().lower() for c in rows[h]]
    col = lambda *keys: next((i for i, c in enumerate(head) if all(k in c for k in keys)), None)
    i_date = col("date designated")
    i_imo = col("imo")
    i_type = col("designation type") if col("designation type") is not None else col("type")
    i_regime = col("regime")
    i_id = col("unique id") if col("unique id") is not None else col("ref")
    out = []
    for r in rows[h + 1:]:
        if len(r) <= i_date:
            continue
        cells = " | ".join(r)
        is_ship = (i_type is not None and i_type < len(r) and "ship" in r[i_type].lower()) or (i_imo is not None and i_imo < len(r) and r[i_imo].strip())
        if not is_ship:
            continue
        src = r[i_imo] if (i_imo is not None and i_imo < len(r) and r[i_imo].strip()) else cells
        m = IMO_RE.search(src)
        d = _date(r[i_date])
        if m and d:
            out.append({"imo": m.group(1), "kind": "sanction", "date": d, "date_source": "uk_date_designated",
                        "authority": "UK", "reason": r[i_regime] if i_regime is not None and i_regime < len(r) else None,
                        "dataset": "uk_sanctions_list", "uk_id": r[i_id] if i_id is not None and i_id < len(r) else None})
    df = pd.DataFrame(out)
    # One row per ship: its first designation date (aliases repeat the same ship).
    return df.sort_values("date").drop_duplicates("imo") if len(df) else df
