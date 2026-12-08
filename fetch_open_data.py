"""Download the HYPERION open data that needs no request, account or approval.

Usage (from the project folder, Python 3.11+):
  python fetch_open_data.py                  everything at the small defaults below
  python fetch_open_data.py --only sanctions noaa
  python fetch_open_data.py --ais-days 3 --sar-images 2

What it fetches, into data/open/ (and data/raw/ for OpenSanctions):
  sanctions  OpenSanctions maritime, Tokyo MoU inspected vessels and detentions  (~100 MB, CC BY-NC 4.0)
  uk         UK Sanctions List CSV with ship IMO numbers and Date Designated        (small, gov.uk)
  eu         EU vessel designations with IMO and date of application              (small, dma.dk)
  noaa       NOAA MarineCadastre AIS, US waters, full tracks with IMO            (~0.3 to 1 GB per day)
  dma        Danish Maritime Authority AIS, Danish waters, full tracks with IMO   (~0.5 to 1 GB per day)
  capella    Capella Space open SAR data: STAC metadata, optional images          (images are GB-sized)
  umbra      Umbra open SAR data: STAC metadata, optional images                  (images are GB-sized)

Every source is tried independently. Failures are reported, never fatal, and
finished files are skipped on a rerun. Check each provider's licence page
before any use beyond research; the summary lists them.
Global Fishing Watch and GDELT are fetched by run_all.py (GFW needs a free
self-serve token).
"""
from __future__ import annotations

import argparse
import json
import tomllib
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urljoin

import requests

ROOT = Path(__file__).resolve().parent
OPEN = ROOT / "data" / "open"
UA = {"User-Agent": "hyperion-research-download/0.2"}
LICENCES = {
    "sanctions": "https://www.opensanctions.org/licensing/",
    "uk": "https://www.gov.uk/government/publications/the-uk-sanctions-list (Open Government Licence)",
    "bsmou": "https://bsmou.org",
    "ofac": "https://ofac.treasury.gov/recent-actions",
    "parismou": "https://parismou.org",
    "eu": "https://www.dma.dk/growth-and-framework-conditions/maritime-sanctions/general-information/eu-vessel-designations",
    "noaa": "https://hub.marinecadastre.gov/pages/vesseltraffic",
    "dma": "https://www.dma.dk/safety-at-sea/navigational-information/ais-data",
    "capella": "https://www.capellaspace.com/earth-observation/gallery",
    "umbra": "https://umbra.space/open-data/",
}


def get_file(urls, dest: Path, min_bytes=1000):
    """Try each candidate URL until one downloads. Returns the URL used or None."""
    if dest.exists() and dest.stat().st_size >= min_bytes:
        return "cached"
    dest.parent.mkdir(parents=True, exist_ok=True)
    for url in urls:
        try:
            with requests.get(url, stream=True, timeout=60, headers=UA) as r:
                if r.status_code != 200:
                    continue
                tmp = dest.with_suffix(dest.suffix + ".part")
                size = 0
                with open(tmp, "wb") as fh:
                    for chunk in r.iter_content(1 << 20):
                        fh.write(chunk); size += len(chunk)
                if size < min_bytes:
                    tmp.unlink(missing_ok=True); continue
                tmp.rename(dest)
                return url
        except requests.RequestException:
            continue
    return None


def fetch_sanctions(args, log):
    cfg = tomllib.loads((ROOT / "config.toml").read_text())["opensanctions"]
    for ds in (cfg["population_dataset"], cfg["detention_dataset"], cfg["sanctions_dataset"]):
        url = f"{cfg['base_url']}/{ds}/entities.ftm.json"
        used = get_file([url], ROOT / "data" / "raw" / f"{ds}.entities.ftm.json")
        log.append(("sanctions", ds, "ok" if used else f"failed: {url}"))


def _days(args):
    end = date.fromisoformat(args.ais_end)
    return [end - timedelta(days=i) for i in range(args.ais_days)]


def fetch_uk(args, log):
    import sys
    sys.path.insert(0, str(ROOT))
    from hyperion import uk_list
    dest = ROOT / "data" / "raw" / "uk_sanctions_list.csv"
    try:
        used = uk_list.download(dest, UA)
        log.append(("uk", "UK Sanctions List CSV", "ok" if used else "no CSV link found on the gov.uk page"))
    except Exception as exc:
        log.append(("uk", "UK Sanctions List CSV", f"failed: {exc}"))


def fetch_noaa(args, log):
    for d in _days(args):
        y, m, dd = d.year, f"{d.month:02d}", f"{d.day:02d}"
        base = f"https://coast.noaa.gov/htdata/CMSP/AISDataHandler/{y}/"
        cands = [base + f"AIS_{y}_{m}_{dd}.zip", base + f"ais-{y}-{m}-{dd}.csv.zst", base + f"AIS_{y}_{m}_{dd}.csv.zst"]
        name = cands[0].rsplit("/", 1)[1]
        used = get_file(cands, OPEN / "noaa_ais" / name)
        log.append(("noaa", d.isoformat(), "ok" if used else "not found (NOAA publishes with a lag; try --ais-end earlier)"))


def fetch_dma(args, log):
    for d in _days(args):
        s = d.isoformat()
        cands = [f"http://aisdata.ais.dk/{d.year}/aisdk-{s}.zip", f"http://aisdata.ais.dk/aisdk-{s}.zip",
                 f"http://web.ais.dk/aisdata/aisdk-{s}.zip"]
        used = get_file(cands, OPEN / "dma_ais" / f"aisdk-{s}.zip")
        log.append(("dma", s, "ok" if used else "not found (older days are packed by month: aisdk-YYYY-MM.zip)"))


def _walk_stac(start_url, max_items, log_name, log):
    """Breadth-first walk of a static STAC catalog. Returns item dicts."""
    items, queue, seen = [], [start_url], set()
    while queue and len(items) < max_items:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        try:
            r = requests.get(url, timeout=60, headers=UA); r.raise_for_status(); doc = r.json()
        except Exception as exc:
            log.append((log_name, url, f"failed: {type(exc).__name__}")); continue
        if doc.get("type") == "Feature":
            doc["_self"] = url; items.append(doc); continue
        for link in doc.get("links", []):
            if link.get("rel") in ("child", "item"):
                queue.append(urljoin(url, link["href"]))
    return items


def fetch_stac_sar(name, root_url, args, log):
    items = _walk_stac(root_url, args.sar_items, name, log)
    out = OPEN / f"{name}_sar"
    out.mkdir(parents=True, exist_ok=True)
    meta = []
    for it in items:
        p = it.get("properties", {})
        meta.append({"id": it.get("id"), "datetime": p.get("datetime") or p.get("start_datetime"),
                     "bbox": it.get("bbox"), "platform": p.get("platform"), "instrument_mode": p.get("sar:instrument_mode"),
                     "product_type": p.get("sar:product_type"), "item_url": it["_self"],
                     "assets": {k: urljoin(it["_self"], a.get("href", "")) for k, a in it.get("assets", {}).items()}})
    (out / "items.json").write_text(json.dumps(meta, indent=1))
    log.append((name, "STAC metadata", f"{len(meta)} scenes listed in {out / 'items.json'}"))
    got = 0
    for m in meta:
        if got >= args.sar_images:
            break
        href = next((u for k, u in m["assets"].items() if u.lower().endswith((".tif", ".tiff"))), None)
        if not href:
            continue
        used = get_file([href], out / "images" / href.rsplit("/", 1)[1])
        log.append((name, m["id"], "image ok" if used else f"image failed: {href}"))
        got += bool(used)


def fetch_eu(args, log):
    import sys
    sys.path.insert(0, str(ROOT))
    from hyperion import eu_dma
    dest = ROOT / "data" / "raw" / "eu_dma_vessels.html"
    try:
        used = eu_dma.download(dest, UA)
        n = len(eu_dma.parse(dest))
        log.append(("eu", "EU vessel designations (Danish Maritime Authority table)", f"ok, {n} dated vessels ({used})"))
    except Exception as exc:
        log.append(("eu", "EU vessel designations (Danish Maritime Authority table)", f"failed: {exc}"))


def fetch_bsmou(args, log):
    import sys
    sys.path.insert(0, str(ROOT))
    from hyperion import bsmou
    folder = ROOT / "data" / "raw" / "bsmou"
    try:
        got, miss = bsmou.download(folder, "2022-01", UA)
        n = len(bsmou.parse(folder))
        log.append(("bsmou", "Black Sea MoU monthly detention lists", f"ok, {got} months, {miss} missing, {n} detention rows"))
    except Exception as exc:
        log.append(("bsmou", "Black Sea MoU monthly detention lists", f"failed: {exc}"))


def fetch_parismou(args, log):
    import sys
    sys.path.insert(0, str(ROOT))
    from hyperion import paris_mou
    folder = ROOT / "data" / "raw" / "parismou"
    try:
        status = paris_mou.download(folder, headers=UA)
        n = len(paris_mou.parse(folder)) if any(folder.glob("*.pdf")) else 0
        log.append(("parismou", "Paris MoU monthly detention lists", f"{status}; {n} detention rows"))
    except Exception as exc:
        log.append(("parismou", "Paris MoU monthly detention lists", f"failed: {exc}"))


def fetch_ofac(args, log):
    import sys
    sys.path.insert(0, str(ROOT))
    from hyperion import ofac
    folder = ROOT / "data" / "raw" / "ofac"
    try:
        status = ofac.download(folder, "2022-01-01", UA)
        n = len(ofac.parse(folder))
        log.append(("ofac", "OFAC Recent Actions (vessels added to the SDN List, dated)", f"{status}; {n} dated vessels"))
    except Exception as exc:
        log.append(("ofac", "OFAC Recent Actions", f"failed: {exc}"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=["sanctions", "uk", "eu", "bsmou", "parismou", "ofac", "noaa", "dma", "capella", "umbra"])
    ap.add_argument("--ais-days", type=int, default=1, help="days of AIS per source (each day is large)")
    ap.add_argument("--ais-end", default=(date.today() - timedelta(days=120)).isoformat(),
                    help="last AIS day; default is 120 days ago because both sources publish with a lag")
    ap.add_argument("--sar-items", type=int, default=200, help="scenes to list from each SAR catalogue")
    ap.add_argument("--sar-images", type=int, default=0, help="SAR images to download per source (GB each)")
    args = ap.parse_args()
    log = []
    steps = {"sanctions": fetch_sanctions, "uk": fetch_uk, "eu": fetch_eu, "bsmou": fetch_bsmou, "ofac": fetch_ofac, "parismou": fetch_parismou, "noaa": fetch_noaa, "dma": fetch_dma,
             "capella": lambda a, l: fetch_stac_sar("capella", "https://capella-open-data.s3.us-west-2.amazonaws.com/stac/catalog.json", a, l),
             "umbra": lambda a, l: fetch_stac_sar("umbra", "https://s3.us-west-2.amazonaws.com/umbra-open-data-catalog/stac/catalog.json", a, l)}
    for name in args.only:
        print(f"== {name}", flush=True)
        try:
            steps[name](args, log)
        except Exception as exc:
            log.append((name, "-", f"failed: {exc}"))
    OPEN.mkdir(parents=True, exist_ok=True)
    lines = ["| Source | Item | Result |", "|---|---|---|"] + [f"| {a} | {b} | {c} |" for a, b, c in log]
    lines += ["", "Licence pages to read before any non-research use:"] + [f"- {k}: {v}" for k, v in LICENCES.items()]
    (OPEN / "DOWNLOAD_SUMMARY.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
