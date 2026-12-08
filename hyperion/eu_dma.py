"""EU vessel designations, dated, from the Danish Maritime Authority's published table.

The DMA page lists every vessel designated under the EU Russia/Belarus regime (port access and service ban)
with its IMO number and "Date of application", the date each listing round took effect. Rows come back in
the events format: imo, kind="sanction", date, date_source="eu_date_of_application", authority="EU".
A vessel listed more than once keeps its earliest date. Free public page; check DMA's terms before
commercial use.
"""
from __future__ import annotations

import io
import re
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests

PAGE = "https://www.dma.dk/growth-and-framework-conditions/maritime-sanctions/general-information/eu-vessel-designations"
IMO_RE = re.compile(r"(?<!\d)(\d{7})(?!\d)")


def download(dest: Path, headers=None):
    if dest.exists() and dest.stat().st_size > 5000:
        return "cached"
    r = requests.get(PAGE, timeout=90, headers=headers)
    r.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(r.text, encoding="utf-8")
    return PAGE


def _date(s):
    s = str(s or "").strip()
    for fmt in ("%d.%m.%Y", "%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%d %B %Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


DATE_RE = re.compile(r"(?<!\d)(\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}-\d{2}-\d{2})(?!\d)")
TAG_RE = re.compile(r"<[^>]+>")
DPRK_RE = re.compile(r"DPRK|North Korea|Democratic People|Subject to", re.I)


def _rows_from_html(html):
    """Row by row: every <tr> with a 7-digit IMO and a date. Works whatever the header row looks like."""
    rows = []
    for tbl in re.findall(r"<table.*?</table>", html, flags=re.S | re.I):
        if DPRK_RE.search(TAG_RE.sub(" ", tbl)[:3000]):
            continue  # DPRK table: not the Russia/Belarus regime
        for tr in re.findall(r"<tr.*?</tr>", tbl, flags=re.S | re.I):
            text = " ".join(TAG_RE.sub(" ", tr).split())
            m, d = IMO_RE.search(text), DATE_RE.search(text)
            if m and d and _date(d.group(1).replace("/", ".").replace("-", ".")
                                 if "-" not in d.group(1)[:5] else d.group(1)):
                rows.append({"imo": m.group(1), "date": _date(d.group(1).replace("/", ".").replace("-", "."))
                             or _date(d.group(1))})
    return rows


def _rows_from_text(html):
    """Fallback for pages that lay the list out without <table>: lines holding an IMO and a date,
    before any DPRK section."""
    text = TAG_RE.sub("\n", html)
    cut = DPRK_RE.search(text)
    rows = []
    for line in (text[:cut.start()] if cut else text).splitlines():
        m, d = IMO_RE.search(line), DATE_RE.search(line)
        if m and d:
            rows.append({"imo": m.group(1), "date": _date(d.group(1).replace("/", ".")) or _date(d.group(1))})
    return rows


def diagnose(path: Path):
    html = path.read_text(encoding="utf-8", errors="replace")
    return {"bytes": len(html), "tables": len(re.findall(r"<table", html, flags=re.I)),
            "seven_digit_numbers": len(IMO_RE.findall(TAG_RE.sub(" ", html))),
            "dates": len(DATE_RE.findall(TAG_RE.sub(" ", html)))}


def parse(path: Path) -> pd.DataFrame:
    """Russia/Belarus regime rows only (the DPRK table is skipped). Earliest date per IMO."""
    html = path.read_text(encoding="utf-8", errors="replace")
    rows = [r for r in _rows_from_html(html) if r["date"]] or [r for r in _rows_from_text(html) if r["date"]]
    df = pd.DataFrame(rows, columns=["imo", "date"])
    if df.empty:
        raise ValueError(f"EU DMA page: no rows with an IMO number and a date found ({diagnose(path)}); "
                         "the page may be served by script or its layout may have changed")
    df = df.sort_values("date").drop_duplicates("imo")
    return df.assign(kind="sanction", date_source="eu_date_of_application", authority="EU", reason=None,
                     dataset="eu_dma")
