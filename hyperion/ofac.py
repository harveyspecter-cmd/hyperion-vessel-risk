"""US OFAC vessel designations with their official dates, from OFAC's Recent Actions pages.

Each action page (ofac.treasury.gov/recent-actions/YYYYMMDD) is dated with the designation date and lists the
vessels added to the SDN List with their IMO numbers. Only the "added to OFAC's SDN List" part of each page is
read, so updates and removals are ignored. Rows come back in the events format.
"""
from __future__ import annotations

import re
import time
from datetime import date
from pathlib import Path

import pandas as pd

BASE = "https://ofac.treasury.gov"
ACTION = re.compile(r"/recent-actions/(20\d{6})")
TAG = re.compile(r"<[^>]+>")
IMO = re.compile(r"IMO\s*(\d{7})")


def _get(url, headers):
    import requests
    try:
        return requests.get(url, timeout=60, headers=headers)
    except Exception:
        return None


def download(folder: Path, start="2022-01-01", headers=None, pause=1.5, max_pages=120):
    folder.mkdir(parents=True, exist_ok=True)
    ids, pages = set(), 0
    for n in range(max_pages):
        r = _get(f"{BASE}/recent-actions?page={n}", headers); time.sleep(pause)
        if r is None or r.status_code != 200:
            break
        pages += 1
        found = set(ACTION.findall(r.text))
        if not found - ids:
            break
        ids |= found
        if min(found) < start.replace("-", ""):
            break
    ids = sorted(i for i in ids if i >= start.replace("-", ""))
    got = 0
    for i in ids:
        p = folder / f"{i}.html"
        if p.exists() and p.stat().st_size > 2000:
            got += 1; continue
        r = _get(f"{BASE}/recent-actions/{i}", headers); time.sleep(pause)
        if r is not None and r.status_code == 200:
            p.write_text(r.text, encoding="utf-8"); got += 1
    return f"{pages} index pages, {len(ids)} actions since {start}, {got} action pages saved"


def _valid(s):
    d = [int(c) for c in s]
    return sum(d[k] * (7 - k) for k in range(6)) % 10 == d[6]


def parse(folder: Path) -> pd.DataFrame:
    rows = []
    for p in sorted(folder.glob("20*.html")):
        d = date(int(p.stem[:4]), int(p.stem[4:6]), int(p.stem[6:8])).isoformat()
        text = " ".join(TAG.sub(" ", p.read_text(encoding="utf-8", errors="replace")).split())
        for m in re.finditer(r"have been added to OFAC'?s SDN List", text, flags=re.I):
            seg = text[m.end():]
            nxt = re.search(r"The following [^.:]{0,80}(have been|has been)", seg)
            seg = seg[:nxt.start()] if nxt else seg[:200000]
            rows += [{"imo": x, "date": d} for x in IMO.findall(seg) if _valid(x)]
    df = pd.DataFrame(rows, columns=["imo", "date"]).sort_values("date").drop_duplicates("imo")
    return df.assign(kind="sanction", date_source="ofac_recent_action", authority="OFAC", reason=None, dataset="ofac")
