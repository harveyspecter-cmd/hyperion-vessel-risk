"""Global Fishing Watch: identity, AIS gaps, port visits and SAR dark detections.

Uses the official gfw-api-python-client. Every response is cached as JSON
under <cache>/<imo>/, so an interrupted run resumes where it stopped.

SAR layer: for up to `sar_gaps_per_year` of a vessel's longest AIS gaps in each
calendar year, the 4Wings SAR presence report counts radar vessel detections
NOT matched to any AIS track inside a box around the gap's off and on
positions, over the gap's dates. A dark detection near a gap is consistent
with a vessel operating dark, but it does not identify the vessel. SAR
coverage is uneven and mostly near coasts, so "no detection" is not proof of
anything. GFW labels all of this as apparent, algorithmic estimates.
GFW data is free for non-commercial use under its terms of use.
"""
from __future__ import annotations

import asyncio
import json
import os
import random
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

DATASETS = {
    "gaps": "public-global-gaps-events:latest",
    "port_visits": "public-global-port-visits-events:latest",
    # Vessel-to-vessel encounters (possible ship-to-ship transfers) and loitering. GFW's coverage of
    # these for non-fishing vessels may be partial; a failed fetch is stored as missing, not as zero.
    "encounters": "public-global-encounters-events:latest",
    "loitering": "public-global-loitering-events:latest",
}
OPTIONAL = {"encounters", "loitering"}


def _dump(items):
    return [it.model_dump(mode="json") if hasattr(it, "model_dump") else it for it in (items or [])]


def _match(entries, imo=None, mmsi=None):
    for e in entries:
        for block in (e.get("registry_info") or []) + (e.get("self_reported_info") or []):
            if imo and str(block.get("imo") or "") == str(imo):
                return e
            if mmsi and str(block.get("ssvid") or "") == str(mmsi):
                return e
    return None


def identity_imo(entry):
    for block in (entry or {}).get("registry_info") or []:
        if block.get("imo"):
            return str(block["imo"])
    for block in (entry or {}).get("self_reported_info") or []:
        if block.get("imo"):
            return str(block["imo"])
    return None


def identity_mmsis(entry):
    return sorted({str(b["ssvid"]) for b in (entry or {}).get("self_reported_info") or [] if b.get("ssvid")})


def _vessel_ids(entry):
    return list(dict.fromkeys(b.get("id") for b in entry.get("self_reported_info") or [] if b.get("id")))


class GFWStop(Exception):
    """Raised to stop every GFW request: token rejected, repeated rate-limit replies, or the call budget is used."""


# Every GFW request in the pipeline passes through _with_retry, so the limits below apply to all of them.
LIMITS = {"min_seconds_between_calls": 1.5, "max_calls_per_run": 4000, "max_consecutive_rate_limits": 3,
          "rate_limit_wait_seconds": 120}
_STATE = {"calls": 0, "consec_429": 0, "last": 0.0, "lock": None, "loop": None}


def configure(g_cfg):
    for k in LIMITS:
        if k in g_cfg:
            LIMITS[k] = g_cfg[k]


def _status(exc):
    for attr in ("status_code", "status"):
        v = getattr(exc, attr, None)
        if isinstance(v, int):
            return v
    resp = getattr(exc, "response", None)
    v = getattr(resp, "status_code", None)
    if isinstance(v, int):
        return v
    text = f"{type(exc).__name__} {exc}"
    for code in (429, 401, 403):
        if str(code) in text:
            return code
    if "TooManyRequests" in text or "RateLimit" in text:
        return 429
    if "Unauthorized" in text or "Forbidden" in text:
        return 401
    return None


async def _throttle():
    loop = asyncio.get_running_loop()
    if _STATE["loop"] is not loop:
        _STATE["lock"], _STATE["loop"] = asyncio.Lock(), loop
    async with _STATE["lock"]:
        if LIMITS["max_calls_per_run"] and _STATE["calls"] >= LIMITS["max_calls_per_run"]:
            raise GFWStop(f"call budget of {LIMITS['max_calls_per_run']} used; rerun later to continue from the cache")
        wait = _STATE["last"] + LIMITS["min_seconds_between_calls"] - loop.time()
        if wait > 0:
            await asyncio.sleep(wait)
        _STATE["last"] = loop.time()
        _STATE["calls"] += 1


def calls_made():
    return _STATE["calls"]


async def _with_retry(fn, tries=5):
    for attempt in range(tries):
        await _throttle()
        try:
            out = await fn()
            _STATE["consec_429"] = 0
            return out
        except GFWStop:
            raise
        except Exception as exc:
            code = _status(exc)
            if code in (401, 403):
                raise GFWStop(f"GFW rejected the token ({code}); stop and check access before any rerun") from exc
            if code == 429:
                _STATE["consec_429"] += 1
                if _STATE["consec_429"] >= LIMITS["max_consecutive_rate_limits"]:
                    raise GFWStop(f"{_STATE['consec_429']} rate-limit replies in a row; stopped to respect GFW limits") from exc
                await asyncio.sleep(LIMITS["rate_limit_wait_seconds"] * _STATE["consec_429"])
                continue
            if attempt == tries - 1:
                raise
            await asyncio.sleep(2 ** attempt + random.random())


def _gap_box(g, pad, max_deg):
    gp = g.get("gap") or {}
    pts = [p for p in (gp.get("off_position"), gp.get("on_position"), g.get("position")) if p and p.get("lat") is not None]
    if not pts:
        return None
    lats = [p["lat"] for p in pts]; lons = [p["lon"] for p in pts]
    s, n, w, e = min(lats) - pad, max(lats) + pad, min(lons) - pad, max(lons) + pad
    if (n - s) > max_deg or (e - w) > max_deg or (e - w) < 0:
        return None  # long or antimeridian-crossing gaps are not boxed
    return [[w, s], [e, s], [e, n], [w, n], [w, s]]


def select_sar_gaps(gaps, per_year, min_hours):
    by_year = defaultdict(list)
    for g in gaps:
        h = (g.get("gap") or {}).get("duration_hours") or 0
        if h >= min_hours and g.get("start"):
            by_year[str(g["start"])[:4]].append((h, g))
    chosen = []
    for yr in sorted(by_year):
        chosen += [g for _, g in sorted(by_year[yr], key=lambda x: -x[0])[:per_year]]
    return chosen


async def _sar_for_gaps(client, gaps, g_cfg):
    out = []
    for g in select_sar_gaps(gaps, g_cfg["sar_gaps_per_year"], g_cfg["sar_min_gap_hours"]):
        box = _gap_box(g, g_cfg["sar_box_pad_deg"], g_cfg["sar_box_max_deg"])
        s = date.fromisoformat(str(g["start"])[:10])
        e = date.fromisoformat(str(g.get("end") or g["start"])[:10])
        e = min(e, s + timedelta(days=g_cfg["sar_max_days"])) + timedelta(days=1)
        rec = {"gap_id": g.get("id"), "gap_start": g["start"], "gap_end": g.get("end"), "detections": None,
               "status": "not_boxed" if box is None else "ok"}
        if box:
            try:
                res = await _with_retry(lambda: client.fourwings.create_sar_presence_report(
                    spatial_resolution="LOW", temporal_resolution="ENTIRE", start_date=s.isoformat(),
                    end_date=e.isoformat(), filters=["matched='false'"], spatial_aggregation=True,
                    geojson={"type": "Polygon", "coordinates": [box]}))
                rows = _dump(res.data())
                rec["detections"] = int(sum((r.get("detections") or 0) for r in rows))
            except Exception as exc:
                rec["status"] = f"error: {type(exc).__name__}"
        out.append(rec)
    return out


async def fetch_vessel(client, cache: Path, start, end, g_cfg, imo=None, mmsi=None, refresh=False,
                       identity_only=False, extra_ids=None):
    """extra_ids: GFW vessel IDs seen for this IMO in AIS presence before the cutoffs. Events are fetched
    for these as well as the identity record's IDs, so a later change of MMSI cannot hide earlier activity."""
    """Fetch and cache one vessel. Returns (imo, status). Works with an IMO or an MMSI."""
    key = imo or f"mmsi_{mmsi}"
    vdir = cache / key
    vdir.mkdir(parents=True, exist_ok=True)
    ident_path = vdir / "identity.json"
    if ident_path.exists() and not refresh:
        identity = json.loads(ident_path.read_text())
    else:
        where = f"imo = '{imo}'" if imo else f"ssvid = '{mmsi}'"
        res = await _with_retry(lambda: client.vessels.search_vessels(
            where=where, includes=["OWNERSHIP", "MATCH_CRITERIA"], limit=10))
        identity = _match(_dump(res.data()), imo=imo, mmsi=mmsi)
        ident_path.write_text(json.dumps(identity))
    if not identity:
        return imo, "no_match"
    if identity_only:
        return identity_imo(identity) or imo, "ok"
    ids = list(dict.fromkeys(_vessel_ids(identity) + sorted(set(extra_ids or []))))
    ids_path = vdir / "event_ids.json"
    used = set(json.loads(ids_path.read_text())) if ids_path.exists() else set(_vessel_ids(identity))
    if not set(ids) <= used:
        refresh = True  # earlier cache missed some IDs: refetch events and radar checks
    data = {}
    for k, ds in DATASETS.items():
        p = vdir / f"{k}.json"
        if p.exists() and not refresh:
            data[k] = json.loads(p.read_text()); continue
        try:
            res = await _with_retry(lambda: client.events.get_all_events(
                datasets=[ds], vessels=ids, start_date=start, end_date=end))
            data[k] = _dump(res.data())
        except Exception as exc:
            if k not in OPTIONAL:
                raise
            p.write_text(json.dumps({"_error": type(exc).__name__}))
            data[k] = None
            continue
        p.write_text(json.dumps(data[k]))
    sp = vdir / "sar.json"
    if g_cfg.get("sar_enabled", True) and (refresh or not sp.exists()):
        sp.write_text(json.dumps(await _sar_for_gaps(client, data["gaps"], g_cfg)))
    ids_path.write_text(json.dumps(ids))
    return identity_imo(identity) or imo, "ok"


async def fetch_sts_sar(imos, cfg, root: Path, boxes):
    """For each vessel's longest loitering events inside ship-to-ship transfer areas, count Sentinel-1 radar
    detections NOT matched to any AIS track within 0.1 degrees during the event: possible dark transfer partners.
    Vessels are processed in a fixed hash order, so a run that stops at the call budget leaves a random subset."""
    import zlib
    g = cfg["gfw"]; configure(g)
    cache = root / cfg["paths"]["gfw_cache"]
    client = client_from_env()
    done = todo = 0
    for imo in sorted(imos, key=lambda i: zlib.crc32(f"sts:{i}".encode())):
        out_p = cache / imo / "sar_sts.json"
        lp = cache / imo / "loitering.json"
        if out_p.exists() or not lp.exists():
            continue
        lo = json.loads(lp.read_text())
        if isinstance(lo, dict):
            continue  # loitering fetch failed for this vessel
        ev = []
        for e in lo:
            pos = e.get("position") or {}
            la, ln = pos.get("lat"), pos.get("lon")
            if la is None or ln is None or not any(b[0] <= ln <= b[2] and b[1] <= la <= b[3] for b in boxes):
                continue
            s, en = str(e.get("start", ""))[:10], str(e.get("end") or e.get("start", ""))[:10]
            if s:
                ev.append((en >= s and (date.fromisoformat(en) - date.fromisoformat(s)).days, s, en, la, ln))
        ev = sorted(ev, reverse=True)[: g.get("sts_sar_max_events", 6)]
        recs = []
        try:
            for _, s, en, la, ln in ev:
                e_d = min(date.fromisoformat(en), date.fromisoformat(s) + timedelta(days=10)) + timedelta(days=1)
                box = [[ln - .1, la - .1], [ln + .1, la - .1], [ln + .1, la + .1], [ln - .1, la + .1], [ln - .1, la - .1]]
                res = await _with_retry(lambda: client.fourwings.create_sar_presence_report(
                    spatial_resolution="LOW", temporal_resolution="ENTIRE", start_date=s, end_date=e_d.isoformat(),
                    filters=["matched='false'"], spatial_aggregation=True, geojson={"type": "Polygon", "coordinates": [box]}))
                recs.append({"start": s, "end": en, "lat": la, "lon": ln,
                             "detections": int(sum((r.get("detections") or 0) for r in _dump(res.data())))})
        except GFWStop as stop:
            return f"stopped after {calls_made()} calls ({stop}); {done} vessels done, rerun to continue"
        except Exception:
            continue
        out_p.write_text(json.dumps(recs)); done += 1
    return f"{done} vessels checked, {calls_made()} GFW calls"


def client_from_env():
    import gfwapiclient as gfw
    token = os.environ.get("GFW_API_TOKEN")
    if not token:
        raise SystemExit("Set GFW_API_TOKEN (free token from globalfishingwatch.org/our-apis/tokens).")
    return gfw.Client(access_token=token)


async def fetch(imos, cfg, root: Path, identity_only=False, extra_ids=None):
    g = cfg["gfw"]
    cache = root / cfg["paths"]["gfw_cache"]
    client = client_from_env()
    configure(g)
    sem = asyncio.Semaphore(g["concurrency"])

    async def one(i):
        async with sem:
            return await fetch_vessel(client, cache, g["history_start"], g["history_end"], g, imo=i,
                                      identity_only=identity_only, extra_ids=(extra_ids or {}).get(i))

    status = {"ok": 0, "no_match": 0, "error": 0}
    tasks = [one(i) for i in imos]
    for n, coro in enumerate(asyncio.as_completed(tasks), 1):
        try:
            _, s = await coro
        except GFWStop as stop:
            print(f"  GFW stopped after {calls_made()} calls: {stop}. Everything fetched so far is cached.", flush=True)
            raise SystemExit(f"GFW stopped: {stop}")
        except Exception:
            s = "error"
        status[s] += 1
        if n % 100 == 0:
            print(f"  GFW {n}/{len(tasks)} {status}", flush=True)
    return status


def load_cache(key: str, cache: Path):
    vdir = cache / key
    out = {"identity": None, "gaps": [], "port_visits": [], "sar": None, "news": None,
           "encounters": None, "loitering": None, "sar_sts": None}
    if not vdir.exists():
        return out
    avail = set()
    for k in list(out):
        p = vdir / f"{k}.json"
        if p.exists():
            v = json.loads(p.read_text())
            out[k] = None if isinstance(v, dict) and "_error" in v else v
            if out[k] is not None:
                avail.add(k)
    out["_available"] = avail
    return out
