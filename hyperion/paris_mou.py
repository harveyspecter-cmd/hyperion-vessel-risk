"""Paris MoU monthly detention lists (free PDFs). File names and upload folders vary, so the year index pages are
read and every PDF link on them is downloaded. Parsed with the Black Sea parser (IMO check digit, date in month)."""
from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import unquote, urljoin

BASE = "https://parismou.org"
INDEX = ["/Statistics%26Current-Lists/monthly-detentions",
         "/Statistics%26Current-Lists/monthly-detentions/detentionlists-{y}",
         "/detentions-banning/monthly-detentions/detentionlists-{y}"]
HREF = re.compile(r'href="([^"]+\.pdf)"', re.I)


PROBE = BASE + "/"  # the home page: checks the site is reachable (old file addresses can move)
NAMES = ["{y}-{m:02d}%20Detention%20Lists.pdf", "{y}-{m:02d}%20DetentionLists.pdf", "{y}-{m:02d}-DetentionLists.pdf"]
BATCH = ["2021-10", "2023-03", "2023-04", "2024-02"]  # folders seen holding several months at once


def _get(url, headers):
    import requests
    try:
        return requests.get(url, timeout=60, headers=headers)
    except Exception as exc:
        return type("R", (), {"status_code": type(exc).__name__, "content": b"", "text": ""})()


def download(folder: Path, years=range(2022, 2027), headers=None, pause=1.5):
    """The 2026 site serves each monthly list as a PDF at /download/YYYY-MM-detention-lists/."""
    from datetime import date
    folder.mkdir(parents=True, exist_ok=True)
    probe = _get(PROBE, headers)
    if probe.status_code != 200:
        return f"site home page not reachable (HTTP {probe.status_code}); try again later, nothing fetched"
    got, miss, codes = 0, [], {}
    for y in years:
        for m in range(1, 13):
            if date(y, m, 1) >= date.today().replace(day=1):
                break
            p = folder / f"{y}-{m:02d}_paris.pdf"
            if p.exists() and p.stat().st_size > 1000:
                got += 1; continue
            ok = False
            for slug in (f"{y}-{m:02d}-detention-lists", f"{y}-{m:02d}-detention-list", f"{y}-{m:02d}-detentionlists"):
                r = _get(f"{BASE}/download/{slug}/", headers); time.sleep(pause)
                codes[r.status_code] = codes.get(r.status_code, 0) + 1
                if r.status_code == 200 and r.content[:4] == b"%PDF":
                    p.write_bytes(r.content); got += 1; ok = True
                    break
            if not ok:
                miss.append(f"{y}-{m:02d}")
    return f"{got} monthly lists saved; missing {len(miss)} ({', '.join(miss[:12])}{' ...' if len(miss) > 12 else ''}); HTTP replies {codes}"


def parse(folder: Path):
    from . import bsmou
    return bsmou.parse(folder, authority="Paris MoU", prefix="parismou")
