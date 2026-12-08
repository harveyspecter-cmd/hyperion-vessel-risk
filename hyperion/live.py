"""Live vessel file: MMSI or IMO in, both scores with evidence out.

Shared by the FastAPI endpoint and the Streamlit demo. It fetches the vessel's
latest GFW identity, AIS gaps, port visits and SAR checks, its GDELT news and
ERA5 wind at recent gaps, builds the same point-in-time features the models
were trained on (cutoff = today), and scores them with the saved models.
offline=True uses only cached data, for testing without network access.
"""
from __future__ import annotations

import asyncio
import json
import time
import tomllib
from datetime import date, timedelta
from pathlib import Path

import joblib

from hyperion import vessel_story as VS
import numpy as np
import pandas as pd

from . import features as F
from . import gfw, news, weather

ROOT = Path(__file__).resolve().parents[1]


def _clean(x):
    """Make a result JSON-safe: NaN to None, numpy scalars to Python types."""
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [_clean(v) for v in x]
    if isinstance(x, np.generic):
        x = x.item()
    if isinstance(x, float) and not np.isfinite(x):
        return None
    return x


class Scorer:
    def __init__(self, root: Path = ROOT, config="config.toml"):
        self.root = Path(root)
        self.cfg = tomllib.loads((ROOT / config).read_text())
        out = self.root / self.cfg["paths"]["out_dir"]
        self.out = out
        self.cache = self.root / self.cfg["paths"]["gfw_cache"]
        self.live_cache = self.root / self.cfg["paths"].get("live_cache", "data/live_cache")
        self.metrics = json.loads((out / "metrics.json").read_text())
        self.models = {t: joblib.load(out / f"model_{t}.joblib") for t in self.metrics}
        self.scores = pd.read_csv(out / "scores.csv", dtype={"imo": str})
        self.events = pd.read_csv(out / "all_events.csv", dtype={"imo": str})
        self.links = pd.read_csv(out / "links.csv", dtype={"imo": str})
        cp = out / "company_events.csv"
        self.company_events = pd.read_csv(cp) if cp.exists() else None
        self.static = pd.read_csv(out / "population.csv", dtype={"imo": str}).set_index("imo")
        self.owner_index = json.loads((out / "owner_index.json").read_text())

    # ---------- data ----------
    def _mmsi_to_imo(self, mmsi):
        if not hasattr(self, "_mmsi_index"):
            self._mmsi_index = {}
            for imo, ident in self._cached_identities():
                for m in gfw.identity_mmsis(ident):
                    self._mmsi_index.setdefault(m, imo)
        return self._mmsi_index.get(str(mmsi))

    def _cached_identities(self):
        for d in self.cache.iterdir() if self.cache.exists() else []:
            p = d / "identity.json"
            if p.exists():
                ident = json.loads(p.read_text())
                if ident:
                    yield d.name, ident

    def _fetch(self, imo=None, mmsi=None, offline=False):
        if offline and mmsi and not imo:
            imo = self._mmsi_to_imo(mmsi)
        if imo and (self.cache / imo / "identity.json").exists() and offline:
            return imo, gfw.load_cache(imo, self.cache)
        if offline:
            return imo, None
        g = dict(self.cfg["gfw"])
        start = (date.today() - timedelta(days=self.cfg["live"]["lookback_days"] + 30)).isoformat()
        end = date.today().isoformat()
        client = gfw.client_from_env()
        live = self.cfg.get("live", {})
        # Live lookups: one request at a time, 1 s apart (GFW allows 50,000 a day); news is optional because GDELT is slow.
        gfw.LIMITS["min_seconds_between_calls"] = float(live.get("seconds_between_calls", 1.0))
        key0 = imo or f"mmsi_{mmsi}"
        ident = self.live_cache / key0 / "identity.json"
        fresh = ident.exists() and (time.time() - ident.stat().st_mtime) < 3600 * float(live.get("cache_hours", 24))
        found, status = asyncio.run(gfw.fetch_vessel(client, self.live_cache, start, end, g, imo=imo, mmsi=mmsi,
                                                     refresh=not fresh))
        key = imo or f"mmsi_{mmsi}"
        data = gfw.load_cache(key, self.live_cache)
        if status != "ok":
            return found, None
        name = self._name(found, data)
        data["news"] = None
        if self.cfg.get("live", {}).get("news", False):
            try:
                data["news"] = news.fetch_one(found or "0000000", name, start, end)
            except Exception:
                data["news"] = None
        return found, data

    def _name(self, imo, data):
        if imo in self.static.index and pd.notna(self.static.loc[imo, "name"]):
            return self.static.loc[imo, "name"]
        for b in ((data or {}).get("identity") or {}).get("self_reported_info") or []:
            if b.get("ship_name") or b.get("n_ship_name"):
                return b.get("ship_name") or b.get("n_ship_name")
        return None

    # ---------- fleet-wide state, computed once per scoring date (speeds up repeat lookups) ----------
    def _memo(self, key, fn):
        if not hasattr(self, "_cache_state"):
            self._cache_state = {}
        if key not in self._cache_state:
            self._cache_state[key] = fn()
        return self._cache_state[key]

    def _fleet_state(self, t, mc):
        def build():
            all_ev = self.events.copy(); all_ev["d"] = pd.to_datetime(all_ev.date, errors="coerce").dt.date
            fs = all_ev[(all_ev.kind == "sanction") & all_ev.d.notna()].groupby("imo")["d"].min()
            owners = {i: F._owners_at({"registry_owners": o}, t) for i, o in self.owner_index.items()}
            net = F.network_state(list(owners), list(owners.values()), fs, self.links, self.cache, t,
                                  mc["strict_links"], extra_owners=owners)
            return all_ev, fs, owners, net
        return self._memo(("fleet", t), build)

    # ---------- scoring ----------
    def lookup(self, imo=None, mmsi=None, offline=False, t: date | None = None):
        t0 = time.time()
        imo = str(imo).strip() if imo else None
        mmsi = str(mmsi).strip() if mmsi else None
        found_imo, data = self._fetch(imo, mmsi, offline)
        if data is None or not data.get("identity"):
            return {"query": {"imo": imo, "mmsi": mmsi}, "found": False,
                    "message": "No vessel identity match. Absence of a match is not a clean record.",
                    "seconds": round(time.time() - t0, 1)}
        imo = found_imo or imo
        t = t or date.today()
        static = self.static.loc[imo].to_dict() if imo in self.static.index else {}
        mc = self.cfg["model"]
        row = F.vessel_features(imo, static, data, t, self.cfg["live"]["lookback_days"], set(mc["watch_port_countries"]))
        ev = self.events[self.events.imo == imo].copy()
        ev["d"] = pd.to_datetime(ev.date, errors="coerce").dt.date
        ev = ev[ev.d.notna() & (ev.d < t)]
        row["prior_detentions"] = int((ev.kind == "detention").sum())
        first_s = ev[ev.kind == "sanction"].d.min() if (ev.kind == "sanction").any() else None
        row["sanctioned_before_t"] = int(first_s is not None)
        all_ev, fs, owners, net = self._fleet_state(t, mc)
        for col, vals in F.network_features([imo], [row["_owners"]], net).items():
            row[col] = vals[0]
        oth = all_ev[(all_ev.kind == "other_list_sanction") & all_ev.d.notna()]
        other_before = set(oth[oth.d < t].imo)
        row["other_list_sanctioned_before_t"] = float(imo in other_before)
        peers = set().union(*(net["owner_vessels"][o] for o in row["_owners"])) if row["_owners"] else None
        row["owner_peers_other_list"] = (len(peers & other_before - {imo}) if peers is not None else None)
        if self.company_events is not None:
            cst = self._memo(("company", t), lambda: F.company_state(self.links, self.company_events, self.events, t))
            for col, vals in F.company_features([imo], cst, t).items():
                row[col] = vals[0]

        result = {"query": {"imo": imo, "mmsi": mmsi}, "found": True, "imo": imo, "name": self._name(imo, data),
                  "mmsis": gfw.identity_mmsis(data["identity"]), "flag": row.get("flag_at_t"),
                  "as_of": t.isoformat(), "scores": {}, "evidence": [], "data_gaps": [], "positions": []}
        X = pd.DataFrame([row])
        for task, model in self.models.items():
            if task not in VS.SHOWN_TASKS:
                continue
            m = self.metrics[task]
            if task == "sanctions" and row["sanctioned_before_t"]:
                result["scores"][task] = {"status": "already designated", "first_designation": str(first_s)}
                continue
            if task == "sanctions" and self.cfg["task"]["sanctions"].get("tankers_only", False) and static and \
                    "tank" not in str(static.get("vessel_type", "")).lower():
                result["scores"][task] = {"status": "outside model population (tankers only)"}
                continue
            cols = m["features"]
            s = float(model.predict_proba(X.reindex(columns=cols))[:, 1][0])
            pop = self.scores[self.scores.task == task].score
            drivers = []
            for d in (m.get("permutation_importance") or [])[:6]:
                f = d["feature"]; v = row.get(f)
                med = self.scores[self.scores.task == task][f].median() if f in self.scores and f != "flag_at_t" else None
                drivers.append({"feature": f, "value": None if v is None or (isinstance(v, float) and np.isnan(v)) else v,
                                "population_median": None if med is None or pd.isna(med) else float(med)})
            pct = float((pop < s).mean() * 100)
            result["scores"][task] = {"score": s, "percentile": pct, "title": VS.SHOWN_TASKS[task],
                                      "heldout_auc": (m.get("test_time_forward") or {}).get("roc_auc"),
                                      "drivers": drivers, "band": VS.band(pct), "reasons": VS.reasons(drivers)}
        result["features"] = {k: (None if isinstance(v, float) and np.isnan(v) else v)
                              for k, v in row.items() if not k.startswith("_")}
        result["evidence"] = [{"date": str(r.d), "kind": r.kind, "authority": r.authority, "reason": r.reason}
                              for r in ev.sort_values("d").itertuples()]
        result["history"] = VS.history(result["features"], result["evidence"])
        result["checks"] = VS.checks(result["features"], result["evidence"])
        lo = t - timedelta(days=self.cfg["live"]["lookback_days"])
        for g in data.get("gaps") or []:
            if (s := F._d(g.get("start"))) and lo <= s < t:
                pos = (g.get("gap") or {}).get("off_position") or g.get("position") or {}
                if pos.get("lat") is not None:
                    result["positions"].append({"kind": "AIS gap start", "lat": pos["lat"], "lon": pos["lon"],
                                                "date": str(s), "hours": (g.get("gap") or {}).get("duration_hours")})
        for pv in data.get("port_visits") or []:
            if (s := F._d(pv.get("start"))) and lo <= s < t:
                a = (pv.get("port_visit") or {}).get("intermediate_anchorage") or pv.get("position") or {}
                if a.get("lat") is not None:
                    result["positions"].append({"kind": "Port visit", "lat": a["lat"], "lon": a["lon"],
                                                "date": str(s), "port": a.get("name"), "country": a.get("flag")})
        result["sar_checks"] = [x for x in data.get("sar") or [] if (s := F._d(x.get("gap_start"))) and lo <= s < t]
        result["news"] = [a for a in ((data.get("news") or {}).get("articles") or [])
                          if (d := F._d8(a.get("date"))) and lo <= d < t][:15]
        result["weather_at_gaps"] = [] if offline else weather.gap_wind(
            [g for g in data.get("gaps") or [] if (s := F._d(g.get("start"))) and lo <= s < t])
        for f in F.NUMERIC:
            if f in result["features"] and result["features"][f] is None:
                result["data_gaps"].append(f)
        result["seconds"] = round(time.time() - t0, 1)
        result["caveat"] = ("Research demo on public data. Scores rank vessels against public proxies (sanctions "
                            "designation, Port State Control detention). Not a loss probability, underwriting advice "
                            "or sanctions determination. Non-commercial data licences apply.")
        return _clean(result)
