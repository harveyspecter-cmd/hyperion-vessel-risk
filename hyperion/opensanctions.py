"""Download and parse OpenSanctions FollowTheMoney exports.

Produces three tables keyed by IMO number:
  vessels  : one row per vessel in a dataset, static attributes only
  events   : dated detention or sanction events per vessel
  links    : vessel to company links with their start date when published

The parser does not assume a fixed schema. It records every schema and
property it sees in schema_profile.json so the run shows what the source
actually contained.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd
import requests

DATE_PROPS_PRIORITY = ["startDate", "listingDate", "date", "authorityId"]
COMPANY_SCHEMAS = {"Company", "Organization", "LegalEntity"}


def company_key(eid, entity):
    """Stable cross-dataset key: the IMO company number when present, else the entity id."""
    for raw in (entity.get("properties", {}).get("imoNumber") or []):
        m = IMO_RE.search(str(raw))
        if m:
            return f"imo:{m.group(1)}"
    return eid


LINK_SCHEMAS = {"Ownership", "UnknownLink", "Directorship", "Representation", "Succession"}
IMO_RE = re.compile(r"(\d{7})")


def download(dataset: str, base_url: str, raw_dir: Path, force: bool = False) -> Path:
    raw_dir.mkdir(parents=True, exist_ok=True)
    dest = raw_dir / f"{dataset}.entities.ftm.json"
    if dest.exists() and not force:
        return dest
    url = f"{base_url}/{dataset}/entities.ftm.json"
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        tmp = dest.with_suffix(".part")
        with open(tmp, "wb") as fh:
            for chunk in r.iter_content(1 << 20):
                fh.write(chunk)
        tmp.rename(dest)
    return dest


def _first(props: dict, key: str):
    v = props.get(key) or []
    return v[0] if v else None


def _imo(props: dict):
    for raw in props.get("imoNumber", []) or []:
        m = IMO_RE.search(str(raw))
        if m:
            return m.group(1)
    return None


def _year(value):
    if not value:
        return None
    m = re.match(r"(\d{4})", str(value))
    return int(m.group(1)) if m else None


def _num(value):
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def parse(path: Path, dataset: str, event_kind: str | None):
    """Parse one FtM export. event_kind is 'detention', 'sanction' or None."""
    entities = {}
    profile = defaultdict(Counter)
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            e = json.loads(line)
            entities[e["id"]] = e
            for p in e.get("properties", {}):
                profile[e["schema"]][p] += 1

    vessel_rows = []
    vessel_ids = {}
    for eid, e in entities.items():
        if e.get("schema") != "Vessel":
            continue
        p = e.get("properties", {})
        imo = _imo(p)
        if not imo:
            continue
        vessel_ids[eid] = imo
        vessel_rows.append({
            "imo": imo,
            "os_id": eid,
            "dataset": dataset,
            "name": _first(p, "name"),
            "flag": _first(p, "flag"),
            "vessel_type": _first(p, "type"),
            "build_year": _year(_first(p, "buildDate")),
            "gross_tonnage": _num(_first(p, "grossRegisteredTonnage") or _first(p, "tonnage")),
            "dwt": _num(_first(p, "deadweightTonnage")),
            "first_seen": e.get("first_seen"),
        })

    events, links, company_events = [], [], []
    for eid, e in entities.items():
        if e.get("schema") == "Vessel":
            continue
        p = e.get("properties", {})
        refs = [v for vals in p.values() for v in (vals or []) if v in vessel_ids]
        if event_kind == "sanction" and e.get("schema") == "Sanction" and not refs:
            for cid in p.get("entity", []) or []:
                c = entities.get(cid)
                if not c or c.get("schema") not in COMPANY_SCHEMAS:
                    continue
                cdate, csrc = None, None
                for dp in DATE_PROPS_PRIORITY:
                    val = _first(p, dp)
                    if val and re.match(r"\d{4}-\d{2}", str(val)):
                        cdate, csrc = str(val)[:10], dp
                        break
                if not cdate and e.get("first_seen"):
                    cdate, csrc = e["first_seen"][:10], "first_seen"
                company_events.append({"company_key": company_key(cid, c), "company_name": _first(c.get("properties", {}), "name"),
                                       "date": cdate, "date_source": csrc, "dataset": dataset})
        if not refs:
            continue
        date, date_prop = None, None
        for dp in DATE_PROPS_PRIORITY:
            val = _first(p, dp)
            if val and re.match(r"\d{4}-\d{2}", str(val)):
                date, date_prop = str(val)[:10], dp
                break
        if e["schema"] in LINK_SCHEMAS:
            others = [v for vals in p.values() for v in (vals or [])
                      if v in entities and v not in vessel_ids]
            for vid in refs:
                for oid in others:
                    c = entities[oid]
                    cp = c.get("properties", {})
                    ld = _first(p, "startDate") or _first(p, "date")
                    links.append({
                        "imo": vessel_ids[vid],
                        "company_id": company_key(oid, c),
                        "company_name": _first(cp, "name"),
                        "company_country": (_first(cp, "mainCountry") or _first(cp, "country") or _first(cp, "jurisdiction")),
                        "role": _first(p, "role"),
                        "link_schema": e["schema"],
                        "start_date": (str(ld)[:10] if ld and re.match(r"\d{4}-\d{2}", str(ld)) else None),
                        "dataset": dataset,
                    })
            continue
        if event_kind and (event_kind != "sanction" or e["schema"] == "Sanction"):
            for vid in refs:
                if not date and e.get("first_seen"):
                    date, date_prop = e["first_seen"][:10], "first_seen"
                events.append({
                    "imo": vessel_ids[vid],
                    "kind": event_kind,
                    "date": date,
                    "date_source": date_prop,
                    "authority": _first(p, "authority"),
                    "reason": _first(p, "reason") or _first(p, "summary"),
                    "dataset": dataset,
                })

    # Detention lists can carry the detention date on the vessel itself.
    if event_kind == "detention":
        have = {ev["imo"] for ev in events if ev["date"]}
        for eid, imo in vessel_ids.items():
            if imo in have:
                continue
            p = entities[eid].get("properties", {})
            date = None
            for dp in ["detentionDate", "startDate", "date", "modifiedAt", "createdAt"]:
                val = _first(p, dp)
                if val and re.match(r"\d{4}-\d{2}", str(val)):
                    date, src = str(val)[:10], dp
                    break
            if not date and entities[eid].get("first_seen"):
                date, src = entities[eid]["first_seen"][:10], "first_seen"
            events.append({"imo": imo, "kind": "detention", "date": date, "date_source": src if date else None,
                           "authority": None, "reason": None, "dataset": dataset})

    prof = {schema: dict(c) for schema, c in profile.items()}
    return pd.DataFrame(vessel_rows), pd.DataFrame(events), pd.DataFrame(links), pd.DataFrame(company_events), prof


def load_all(cfg: dict, root: Path, offline: bool = False):
    oc = cfg["opensanctions"]
    raw = root / cfg["paths"]["raw_dir"]
    specs = [(oc["population_dataset"], None),
             (oc["detention_dataset"], "detention"),
             (oc["sanctions_dataset"], "sanction")]
    vessels, events, links, cevents, profiles = [], [], [], [], {}
    for ds, kind in specs:
        path = raw / f"{ds}.entities.ftm.json"
        if not offline:
            path = download(ds, oc["base_url"], raw)
        v, ev, lk, ce, prof = parse(path, ds, kind)
        vessels.append(v); events.append(ev); links.append(lk); cevents.append(ce); profiles[ds] = prof
    cols_ev = ["imo", "kind", "date", "date_source", "authority", "reason", "dataset"]
    ev = pd.concat([e for e in events if len(e)] or [pd.DataFrame(columns=cols_ev)], ignore_index=True)
    lk = pd.concat([l for l in links if len(l)] or [pd.DataFrame(columns=["imo", "company_id", "company_name",
                    "company_country", "role", "link_schema", "start_date", "dataset"])], ignore_index=True)
    ce = pd.concat([c for c in cevents if len(c)] or [pd.DataFrame(columns=["company_key", "company_name", "date",
                    "date_source", "dataset"])], ignore_index=True)
    return pd.concat(vessels, ignore_index=True), ev, lk, ce, profiles
