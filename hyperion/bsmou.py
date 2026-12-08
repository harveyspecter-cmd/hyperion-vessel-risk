"""Black Sea MoU monthly detention lists (free PDFs, one per month at a fixed address).

Each list names the ships detained that month in Black Sea MoU ports, with IMO numbers. Rows come back in the
events format: imo, kind="detention", date, date_source. The detention date is taken from the same line when
it falls in the list's month; otherwise the 15th of that month is used (date_source says which).
"""
from __future__ import annotations

import re
import time
from datetime import date
from pathlib import Path

import pandas as pd

URL = "https://bsmou.org/downloads/detention-lists/{ym}.pdf"
IMO_RE = re.compile(r"(?<!\d)([1-9]\d{6})(?!\d)")
DATE_RE = re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4})(?!\d)")


def months(start="2022-01", end=None):
    y, m = map(int, start.split("-"))
    end = end or date.today().strftime("%Y-%m")
    out = []
    while f"{y:04d}-{m:02d}" <= end:
        out.append(f"{y:04d}{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def download(folder: Path, start="2022-01", headers=None, pause=2.0):
    import requests
    folder.mkdir(parents=True, exist_ok=True)
    got = miss = 0
    for ym in months(start):
        p = folder / f"{ym}.pdf"
        if p.exists() and p.stat().st_size > 1000:
            got += 1; continue
        r = requests.get(URL.format(ym=ym), timeout=60, headers=headers)
        if r.status_code == 200 and r.content[:4] == b"%PDF":
            p.write_bytes(r.content); got += 1
        else:
            miss += 1
        time.sleep(pause)
    return got, miss


def _valid_imo(s):
    d = [int(c) for c in s]
    return sum(d[i] * (7 - i) for i in range(6)) % 10 == d[6]  # IMO check digit


YM_RE = re.compile(r"(20\d\d)[-_ ]?(0[1-9]|1[0-2])")


def parse(folder: Path, authority="Black Sea MoU", prefix="bsmou") -> pd.DataFrame:
    from pypdf import PdfReader
    rows = []
    for p in sorted(folder.glob("*.pdf")):
        mm_ = YM_RE.search(p.stem)
        if not mm_:
            continue
        y, m = int(mm_.group(1)), int(mm_.group(2))
        try:
            text = "\n".join(pg.extract_text() or "" for pg in PdfReader(str(p)).pages)
        except Exception:
            continue
        for line in text.splitlines():
            for imo in {x for x in IMO_RE.findall(line) if _valid_imo(x)}:
                d_, src = None, f"{prefix}_list_month"
                for dd, mm, yy in DATE_RE.findall(line):
                    try:
                        c = date(int(yy), int(mm), int(dd))
                    except ValueError:
                        continue
                    if (c.year, c.month) == (y, m):
                        d_, src = c, f"{prefix}_line_date"; break
                rows.append({"imo": imo, "date": (d_ or date(y, m, 15)).isoformat(), "date_source": src})
    df = pd.DataFrame(rows, columns=["imo", "date", "date_source"]).drop_duplicates(["imo", "date"])
    return df.assign(kind="detention", authority=authority, reason=None, dataset=prefix)
