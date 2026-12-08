"""Open-source news layer from the GDELT DOC 2.0 API.

One query per vessel over the whole history window, cached as news.json in the
vessel's cache folder. The query matches the IMO number written as "IMO nnnnnnn",
and the vessel name only when the name is distinctive (two or more words,
eight or more letters), combined with a ship keyword. Name matching is noisy,
so news is a weak, corroborating signal.

GDELT asks for no more than one request every five seconds. Vessels are
fetched in random order so that an unfinished run leaves news missing at
random rather than missing for one class of vessel.
"""
from __future__ import annotations

import json
import random
import re
import time
from pathlib import Path

import requests

API = "https://api.gdeltproject.org/api/v2/doc/doc"
ADVERSE = re.compile(r"sanction|detain|detention|seiz|arrest|collision|aground|grounding|fire|explosion|"
                     r"spill|sink|sank|attack|hijack|dark fleet|shadow fleet|ship[- ]to[- ]ship|smuggl|blacklist|ban",
                     re.I)


def build_query(imo, name):
    parts = [f'"IMO {imo}"']
    if name:
        clean = re.sub(r"[^A-Za-z0-9 ]", " ", str(name)).strip()
        if len(clean.split()) >= 2 and len(clean.replace(" ", "")) >= 8:
            parts.append(f'"{clean}"')
    return f"({' OR '.join(parts)}) (tanker OR vessel OR ship)" if len(parts) > 1 else f"{parts[0]} (tanker OR vessel OR ship)"


class RateLimited(Exception):
    pass


def fetch_one(imo, name, start, end, session=None, timeout=30, retries=3, backoff=60):
    s = session or requests
    for attempt in range(retries + 1):
        try:
            return _fetch_once(imo, name, start, end, s, timeout)
        except RateLimited:
            if attempt == retries:
                raise
            time.sleep(backoff * (attempt + 1))


def _fetch_once(imo, name, start, end, s, timeout):
    params = {"query": build_query(imo, name), "mode": "artlist", "maxrecords": 250, "format": "json",
              "sort": "datedesc", "startdatetime": start.replace("-", "") + "000000",
              "enddatetime": end.replace("-", "") + "235959"}
    r = s.get(API, params=params, timeout=timeout)
    if r.status_code == 429 or "limit requests" in r.text[:200].lower():
        raise RateLimited()
    r.raise_for_status()
    try:
        arts = r.json().get("articles", []) if r.text.strip() else []
    except ValueError:
        arts = []  # GDELT returns plain text for some query errors
    keep = [{"date": a.get("seendate", "")[:8], "title": a.get("title"), "domain": a.get("domain"),
             "url": a.get("url"), "adverse": bool(ADVERSE.search(a.get("title") or ""))} for a in arts]
    return {"query": params["query"], "n": len(keep), "truncated": len(keep) >= 250, "articles": keep}


def fetch(population, cfg, root: Path, imos):
    nc = cfg["news"]
    cache = root / cfg["paths"]["gfw_cache"]
    names = population.drop_duplicates("imo").set_index("imo")["name"].to_dict()
    todo = [i for i in imos if not (cache / i / "news.json").exists()]
    random.Random(cfg["gfw"]["random_seed"]).shuffle(todo)
    todo = todo[: nc["max_vessels"]] if nc.get("max_vessels") else todo
    print(f"   news to fetch: {len(todo):,} vessels, about {len(todo) * nc['seconds_between_calls'] / 3600:.1f} h")
    sess = requests.Session()
    ok = 0
    errs = {}
    for n, imo in enumerate(todo, 1):
        t0 = time.time()
        try:
            res = fetch_one(imo, names.get(imo), cfg["gfw"]["history_start"], cfg["gfw"]["history_end"], sess)
            (cache / imo).mkdir(parents=True, exist_ok=True)
            (cache / imo / "news.json").write_text(json.dumps(res))
            ok += 1
        except Exception as exc:
            k = type(exc).__name__
            errs[k] = errs.get(k, 0) + 1
        if n % 100 == 0:
            print(f"   news {n}/{len(todo)} ok {ok} errors {errs}", flush=True)
        time.sleep(max(0.0, nc["seconds_between_calls"] - (time.time() - t0)))
    err = sum(errs.values())
    return {"ok": ok, "error": err, "error_types": errs}
