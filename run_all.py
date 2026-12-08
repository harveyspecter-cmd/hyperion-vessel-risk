"""HYPERION real-data pipeline: download, fetch AIS history, build features, train, report.

Usage (Python 3.11+):
  pip install -r requirements.txt
  export GFW_API_TOKEN=...          # Windows PowerShell: $env:GFW_API_TOKEN="..."
  python run_all.py                 # full run, resumable
  python run_all.py --skip-gfw      # rebuild from cached GFW data only
  streamlit run app/demo.py         # open the demo on the results
"""
from __future__ import annotations

import argparse
import asyncio
import json
import tomllib
from datetime import date, timedelta
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from hyperion import features as F
from hyperion import audit, eu_dma, fleet, gfw, news, opensanctions, report, train, uk_list

ROOT = Path(__file__).resolve().parent


def _d(s):
    return date.fromisoformat(s)


def validate_first_seen(events, since="2024-01-01", window=30, min_n=30, min_share=0.8):
    """Compare OpenSanctions first-seen dates with published designation dates on vessels that have both."""
    s = events[events.kind == "sanction"].copy()
    s["d"] = pd.to_datetime(s.date, errors="coerce")
    fs = s[s.date_source == "first_seen"].groupby("imo").d.min()
    pub = s[(s.date_source != "first_seen") & (s.d >= since)].groupby("imo").d.min()
    both = fs.index.intersection(pub.index)
    lag = (fs[both] - pub[both]).dt.days
    out = {"since": since, "vessels_with_both": int(len(both)),
           "median_lag_days": float(lag.median()) if len(lag) else None,
           "share_within_days": float((lag.abs() <= window).mean()) if len(lag) else None, "window_days": window}
    out["accepted"] = bool(len(lag) >= min_n and out["share_within_days"] >= min_share)
    return out


def inspection_rows(p, events, feat_links, company_events, cache, tc, mc, insp_dates):
    """One row per vessel: features before its inspection date, label = detention on that date."""
    rows = []
    for d, imos in insp_dates[insp_dates.imo.isin(set(p.imo))].groupby("d").imo:
        sub = p[p.imo.isin(set(imos))]
        df = F.build(sub, events, feat_links, cache, d, 1, tc["lookback_days"], "detention",
                     set(mc["watch_port_countries"]), mc["strict_links"], company_events=company_events)
        if len(df):
            rows.append(df)
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.toml")
    ap.add_argument("--skip-gfw", action="store_true", help="use cached GFW data only")
    ap.add_argument("--offline", action="store_true", help="use already-downloaded OpenSanctions files")
    ap.add_argument("--skip-news", action="store_true", help="do not call GDELT (news features stay missing)")
    ap.add_argument("--quick", action="store_true",
                    help="first pass: 2 sample days a year, 1,500 sanctions vessels, 1,000 detention vessels, 1,000 news")
    ap.add_argument("--root", default=str(ROOT), help="data and outputs folder")
    ap.add_argument("--lockbox", nargs="*", default=None, metavar="TASK",
                    help="final one-time test at score_cutoff (outcomes observed to the latest label date). "
                         "Run only after the design is frozen; later openings are marked as not a first look. "
                         "Name tasks to open only those, e.g. --lockbox detention_ais.")
    args = ap.parse_args()
    root = Path(args.root)
    cfg = tomllib.loads((ROOT / args.config).read_text())
    out = root / cfg["paths"]["out_dir"]; out.mkdir(parents=True, exist_ok=True)
    cache = root / cfg["paths"]["gfw_cache"]
    mc = cfg["model"]
    if args.quick:
        cfg["fleet"]["sample_days_per_year"] = 2
        cfg["gfw"]["max_vessels"] = 1500
        cfg["gfw"]["detention_sample"] = 1000
        cfg["news"]["max_vessels"] = 1000

    print("1/5 OpenSanctions exports")
    vessels, events, links, company_events, profiles = opensanctions.load_all(cfg, root, offline=args.offline)
    (out / "schema_profile.json").write_text(json.dumps(profiles, indent=1))
    date_sources = events.groupby(["kind", "date_source"], dropna=False).size().reset_index(name="n")
    # Vessels whose sanction records carry no usable designation date have an
    # unknown label. They are removed from the sanctions population rather than
    # counted as never sanctioned.
    all_sanctioned = set(events[events.kind == "sanction"].imo)
    bs_dir = root / cfg["paths"]["raw_dir"] / "bsmou"
    if cfg.get("extra_detentions", {}).get("bsmou") and any(bs_dir.glob("*.pdf")):
        from hyperion import bsmou
        bs = bsmou.parse(bs_dir)
        bs = bs[~bs.set_index(["imo", "date"]).index.isin(events[events.kind == "detention"].set_index(["imo", "date"]).index)]
        print(f"   Black Sea MoU detentions: {len(bs):,} rows, {bs.imo.nunique():,} vessels, "
              f"{bs.date.min()} to {bs.date.max()}; dated on the line {(bs.date_source == 'bsmou_line_date').mean():.2f}")
        events = pd.concat([events, bs[events.columns.intersection(bs.columns)]], ignore_index=True)
        date_sources = events.groupby(["kind", "date_source"], dropna=False).size().reset_index(name="n")
    pm_dir = root / cfg["paths"]["raw_dir"] / "parismou"
    if cfg.get("extra_detentions", {}).get("parismou") and any(pm_dir.glob("*.pdf")):
        from hyperion import paris_mou
        pm = paris_mou.parse(pm_dir)
        pm = pm[~pm.set_index(["imo", "date"]).index.isin(events[events.kind == "detention"].set_index(["imo", "date"]).index)]
        print(f"   Paris MoU detentions: {len(pm):,} rows, {pm.imo.nunique():,} vessels, "
              f"{pm.date.min()} to {pm.date.max()}; dated on the line {(pm.date_source == 'parismou_line_date').mean():.2f}")
        events = pd.concat([events, pm[events.columns.intersection(pm.columns)]], ignore_index=True)
        date_sources = events.groupby(["kind", "date_source"], dropna=False).size().reset_index(name="n")
    events_all = events.copy()  # every dated record, including first-seen dates, before filtering
    fs_from = mc.get("first_seen_valid_from", "2023-01-01")
    fs_check = validate_first_seen(events, since=fs_from)
    use_fs = mc["allow_first_seen_dates"] is True or (mc["allow_first_seen_dates"] == "validate" and fs_check["accepted"])
    print(f"   first-seen date check: {fs_check}")
    is_fs = events.date_source == "first_seen"
    if use_fs:
        dated = set(events[(events.kind == "sanction") & ~is_fs & events.date.notna()].imo)
        late_enough = pd.to_datetime(events.date, errors="coerce") >= fs_from
        events = events[~is_fs | ((events.kind == "sanction") & ~events.imo.isin(dated) & late_enough)]
    else:
        events = events[~is_fs]
    events = events[events.date.notna()]
    undated_sanctioned = all_sanctioned - set(events[events.kind == "sanction"].imo)
    print(f"   sanctioned vessels without a usable designation date (excluded from sanctions model): "
          f"{len(undated_sanctioned):,}")

    # Label source for the sanctions model.
    if cfg["task"]["sanctions"].get("label_source") in ("uk", "multi"):
        uk_path = root / cfg["paths"]["raw_dir"] / "uk_sanctions_list.csv"
        if not uk_path.exists() and not args.offline:
            print(f"   UK Sanctions List download: {uk_list.download(uk_path, {'User-Agent': 'hyperion-research/0.5'})}")
        if uk_path.exists():
            uk = uk_list.parse(uk_path)
            print(f"   UK Sanctions List: {len(uk):,} dated ship designations, {uk.imo.nunique():,} ships, "
                  f"{uk.date.min()} to {uk.date.max()}")
            # Other lists as a feature: every dated record, first-seen included (it can only run late).
            other = events_all[(events_all.kind == "sanction") & events_all.date.notna()].assign(kind="other_list_sanction")
            outcome = [uk[events.columns.intersection(uk.columns)]]
            undated_sanctioned = set()  # outcome is UK designation; other lists do not remove a vessel from risk
            if cfg["task"]["sanctions"].get("label_source") == "multi":
                # Outcome: first designation on the UK, EU or US list, each with a published date.
                eu_path = root / cfg["paths"]["raw_dir"] / "eu_dma_vessels.html"
                if not eu_path.exists() and not args.offline:
                    print(f"   EU (DMA) download: {eu_dma.download(eu_path, {'User-Agent': 'hyperion-research/1.1'})}")
                if not eu_path.exists():
                    raise SystemExit("label_source = 'multi' needs data/raw/eu_dma_vessels.html. "
                                     "Run: python fetch_open_data.py --only eu")
                eu = eu_dma.parse(eu_path)
                print(f"   EU (DMA): {len(eu):,} dated vessels, {eu.date.min()} to {eu.date.max()}")
                us_re = cfg["task"]["sanctions"].get("us_authority_regex", "OFAC|Foreign Assets|Treasury")
                ea = events_all[(events_all.kind == "sanction")]
                is_us = ea.authority.fillna("").str.contains(us_re, case=False, regex=True)
                us = ea[is_us & ea.date.notna() & (ea.date_source != "first_seen")].assign(date_source="us_published_date")
                of_dir = root / cfg["paths"]["raw_dir"] / "ofac"
                if any(of_dir.glob("20*.html")):
                    from hyperion import ofac
                    us = ofac.parse(of_dir)  # official designation dates from OFAC Recent Actions (v1.4)
                print(f"   US (OFAC, published dates only): {us.imo.nunique():,} vessels")
                outcome += [eu[events.columns.intersection(eu.columns)], us[events.columns.intersection(us.columns)]]
                # EU or US records without a published date: the outcome date is unknown, so these vessels
                # are removed from the population rather than counted as never designated.
                eu_re = cfg["task"]["sanctions"].get("eu_authority_regex", "European|EU ")
                is_eu = ea.authority.fillna("").str.contains(eu_re, case=False, regex=True)
                dated_out = set(pd.concat(outcome).imo)
                undated_sanctioned = set(ea[is_us | is_eu].imo) - dated_out
                print(f"   EU or US listed without a published date (removed): {len(undated_sanctioned):,}")
            events = pd.concat([events[events.kind != "sanction"], other] + outcome, ignore_index=True)
            date_sources = events.groupby(["kind", "date_source"], dropna=False).size().reset_index(name="n")
        else:
            raise SystemExit("label_source = 'uk' but data/raw/uk_sanctions_list.csv is missing. "
                             "Run: python fetch_open_data.py --only uk")
    feat_links = links[links.dataset.isin(mc["feature_link_datasets"])].copy()
    yr = pd.to_numeric(feat_links.start_date.str[:4], errors="coerce")
    feat_links.loc[yr < mc["min_link_year"], "start_date"] = None
    print(f"   company links used as features: {len(feat_links):,} of {len(links):,}")
    pop_ds = cfg["opensanctions"]["population_dataset"]
    population = (vessels[vessels.dataset == pop_ds].sort_values("imo").drop_duplicates("imo").reset_index(drop=True))
    print(f"   population vessels with IMO: {len(population):,}; dated events: {len(events):,}")

    # Sanctions population from AIS presence near India (independent of the outcome).
    fleet_years, fleet_static, frame_identities, presence_ids, id_check, presence_hist = {}, None, {}, {}, None, None
    lockbox_imos = set()
    sts_boxes = list(cfg.get("sts_hubs", {}).values()) or None
    if cfg["task"]["sanctions"].get("population") == "gfw_frame":
        years = range(_d(cfg["gfw"]["history_start"]).year, date.today().year + 1)
        if args.skip_gfw:
            frame = fleet.load_frames(cfg, root, years)
        else:
            print("1b/5 Tanker frame from GFW AIS presence (cached, resumable)")
            frame = fleet.build_frames(cfg, root, years)
        if frame is None or frame.empty:
            print("   no GFW presence frame available; sanctions uses the Tokyo MoU population instead")
        else:
            if not args.skip_gfw:
                print(f"   identity lookups for {frame.imo.nunique():,} frame vessels")
                pre = sorted(set(frame.imo))
                if cfg["fleet"].get("identity_prepass") == "cached_only":
                    # New frame vessels get their identity with the full fetch, and only if sampled.
                    pre = [i for i in pre if (cache / i / "identity.json").exists()]
                print(f"   {asyncio.run(gfw.fetch(pre, cfg, root, identity_only=True))}")
            tokyo = population.set_index("imo")
            rows = []
            for imo, g in frame.groupby("imo"):
                ident = gfw.load_cache(imo, cache)["identity"]
                frame_identities[imo] = ident
                ttype = tokyo.vessel_type.get(imo) if imo in tokyo.index else None
                if cfg["task"]["sanctions"]["tankers_only"] and not fleet.is_tanker(ident, ttype):
                    continue
                # Vessel facts come from the GFW registry record for every frame vessel. The Tokyo MoU file
                # lists vessels inspected after the cutoffs, so its coverage would reveal later events.
                r = fleet.static_from_identity(ident)
                if imo in tokyo.index:
                    r["name"] = tokyo.loc[imo, "name"]
                if not r.get("name") and g.ship_name.notna().any():
                    r["name"] = g.ship_name.dropna().iloc[0]
                r.update({"imo": imo, "vessel_type": "tanker" if fleet.is_tanker(ident, ttype) else "cargo (GFW)"})
                rows.append(r)
                fleet_years[imo] = sorted(date.fromisoformat(str(x)[:10]) for x in g.sample_day.dropna().unique())
            fleet_static = pd.DataFrame(rows)
            lbc = cfg.get("lockbox", {})
            if lbc.get("untouched_vessels") or lbc.get("detention_untouched"):
                # Vessels never seen in any earlier evaluated population (the original areas, any year). Half of
                # them, by a fixed hash of the IMO number, are held out of all development rows for the lock-box.
                import zlib
                seen = set(frame[frame.area.isin(lbc.get("seen_areas", []))].imo) if "area" in frame else set(frame.imo)
                if lbc.get("seen_filter_sets") and "filter_set" in frame:
                    seen |= set(frame[frame.filter_set.isin(lbc["seen_filter_sets"])].imo)
                fresh = sorted(set(frame.imo) - seen)
                lockbox_imos = {i for i in fresh if zlib.crc32(f"lockbox:{i}".encode()) % 2 == 0}
                print(f"   lock-box vessels (never in an evaluated population, held out): {len(lockbox_imos):,} "
                      f"of {len(fresh):,} never-evaluated vessels")
            norm = lambda x: " ".join(str(x).upper().split()) if isinstance(x, str) and x.strip() else ""
            presence_hist = {imo: sorted({(date.fromisoformat(str(d)[:10]), norm(fl), norm(nm))
                                          for d, fl, nm in zip(g.sample_day, g.flag, g.ship_name) if d == d})
                             for imo, g in frame.groupby("imo")}
            if "vessel_id" in frame:
                presence_ids = frame.dropna(subset=["vessel_id"]).groupby("imo").vessel_id.apply(set).to_dict()
                miss = {i for i, v in presence_ids.items()
                        if not v <= set(gfw._vessel_ids(frame_identities.get(i) or {"self_reported_info": []}))}
                uk_ids = set(events[events.kind == "sanction"].imo)
                frame_imos = set(fleet_years)
                pos = frame_imos & uk_ids; neg = frame_imos - uk_ids
                id_check = {"designated_share_missing_ids": round(len(miss & pos) / max(1, len(pos)), 3),
                            "other_share_missing_ids": round(len(miss & neg) / max(1, len(neg)), 3)}
                print(f"   AIS IDs seen before cutoffs but missing from today's identity record: {id_check}")
            print(f"   vessel frame: {len(fleet_static):,} vessels; per year: "
                  f"{frame[frame.imo.isin(set(fleet_years))].groupby('year').imo.nunique().to_dict()}")

    # Cutoffs.
    tasks = {}
    AIS = ("sanctions", "detention_ais")
    for name in [n for n in ("sanctions", "detention", "detention_ais") if n in cfg["task"]]:
        tc = dict(cfg["task"][name])
        kind = "sanction" if name == "sanctions" else "detention"
        d = pd.to_datetime(events[events.kind == kind].date, errors="coerce").dropna()
        if d.empty:
            print(f"   {name}: no dated {kind} events, task skipped"); continue
        h = timedelta(days=tc["horizon_days"])
        dmin, dmax = d.min().date(), d.max().date()
        if tc["train_cutoff"] == "rolling":
            # Half-year cutoffs whose 12-month label window closed before the label source's last date.
            grid, c = [], _d(tc["rolling_start"])
            while c + h <= dmax:
                grid.append(c)
                c = date(c.year + (c.month + tc["step_months"] - 1) // 12, (c.month + tc["step_months"] - 1) % 12 + 1, 1)
            tests = [g for g in grid if g >= _d(tc["test_from"])
                     and (not tc.get("test_until") or g <= _d(tc["test_until"]))]
            tc["folds"] = [{"test": T, "train": [g for g in grid if g + h <= T]} for T in tests]
            tc["folds"] = [f for f in tc["folds"] if f["train"]]
            if not tc["folds"]:
                print("   sanctions: no rolling fold with closed label windows, task skipped"); continue
            tc["train_cutoff"] = tc["folds"][0]["train"][0]; tc["test_cutoff"] = tc["folds"][0]["test"]
            tc["score_cutoff"] = _d(tc["score_cutoff"])
            print("   sanctions: rolling folds " + "; ".join(
                f"test {f['test']} trained on {', '.join(map(str, f['train']))}" for f in tc["folds"]))
        elif tc["train_cutoff"] == "complete_year":
            # Count only vessels in the model's own population (tankers when tankers_only).
            pool = fleet_static if fleet_static is not None else population
            if tc["tankers_only"]:
                pool = pool[pool.vessel_type.fillna("").str.contains("tank", case=False)]
            sev = events[(events.kind == "sanction") & events.imo.isin(set(pool.imo))]
            firsts = pd.to_datetime(sev.groupby("imo").date.min(), errors="coerce").dropna()
            counts = firsts.dt.year.value_counts().sort_index()
            tc["designations_per_year"] = {int(k): int(v) for k, v in counts.items()}
            print(f"   sanctions: dated first designations per year in population: {tc['designations_per_year']}")
            c = lambda y: int(counts.get(y, 0))
            # Only finished years: the 12-month label window must have closed.
            ok = [y for y in counts.index if y < date.today().year and c(y) >= 10 and c(y - 1) >= 10
                  and c(y) >= 0.5 * (c(y - 1) + c(y - 2)) / 2]
            if not ok:
                print("   sanctions: no year pair with at least 10 dated designations each, task skipped"); continue
            ty = max(ok)
            print(f"   sanctions: train year {ty - 1}, test year {ty}")
            tc["train_cutoff"] = date(ty - 1, 1, 1); tc["test_cutoff"] = date(ty, 1, 1)
            tc["score_cutoff"] = _d(tc["score_cutoff"])
        elif tc["train_cutoff"] == "auto":
            if (dmax - dmin) >= 2 * h:
                tc["train_cutoff"] = dmax - 2 * h
                tc["test_cutoff"] = dmax - h
            else:
                tc["train_cutoff"] = dmin; tc["test_cutoff"] = None
            tc["score_cutoff"] = dmax
        else:
            tc["train_cutoff"] = _d(tc["train_cutoff"]); tc["test_cutoff"] = _d(tc["test_cutoff"])
            tc["score_cutoff"] = _d(tc["score_cutoff"])
        tc["event_span"] = [dmin.isoformat(), dmax.isoformat()]
        # Prior detention counts are unreliable when history before the train cutoff is short.
        tc["drop"] = ["prior_detentions"] if (tc["train_cutoff"] - dmin).days < 365 else []
        if name == "sanctions":
            # Registry snapshot fields: their availability can reflect events after the cutoff.
            tc["drop"] = list(tc.get("drop", [])) + list(cfg["task"]["sanctions"].get("exclude_features", []))
            if not cfg["gfw"].get("sar_enabled", True):
                tc["drop"] += F.SAR_FEATURES  # SAR is no longer fetched, so cached SAR exists only for older vessels
            tc["excluded_features"] = list(cfg["task"]["sanctions"].get("exclude_features", []))
            tc["id_check"] = id_check
            tc["first_seen_check"] = fs_check
            tc["first_seen_dates_used"] = bool(use_fs)
        elif name == "detention_ais" and not cfg["gfw"].get("sar_enabled", True):
            tc["drop"] = list(tc.get("drop", [])) + F.SAR_FEATURES
        tasks[name] = tc

    pop = {}
    for name, tc in tasks.items():
        p = fleet_static if (name in AIS and fleet_static is not None) else population
        if tc["tankers_only"]:
            p = p[p.vessel_type.fillna("").str.contains("tank", case=False)]
        if name == "sanctions":
            p = p[~p.imo.isin(undated_sanctioned)]
        pop[name] = p

    print("2/5 Choosing vessels for AIS history")
    rng = np.random.default_rng(cfg["gfw"]["random_seed"])
    sanc = events[events.kind == "sanction"].copy(); sanc["d"] = pd.to_datetime(sanc.date).dt.date
    # Each task gets its own vessel set so one task's sampling cannot bias the other.
    # Sampling uses only the label (sanctioned vessels always kept), never a feature,
    # which leaves ROC AUC unbiased.
    chosen_by_task = {}
    for name, p in pop.items():
        ids = set(p.imo)
        # The same seeded sample is drawn with or without --skip-gfw, so a cached rerun scores the same vessels.
        if name == "detention_ais":
            # Uniform random sample of the AIS frame: the hash-sampled part of the sanctions set, without the vessels
            # kept only because they were designated. Already fetched, so no new GFW calls. Uses no detention label.
            import zlib
            rate = cfg["gfw"]["negative_rate"]
            chosen_by_task[name] = {i for i in chosen_by_task.get("sanctions", set()) & ids
                                    if (zlib.crc32(f"neg:{i}".encode()) % 10_000) < rate * 10_000}
            print(f"   {name}: {len(chosen_by_task[name]):,} vessels (uniform sample of the AIS frame, all cached)")
            continue
        if name == "sanctions" and cfg["gfw"].get("negative_sampling") == "hash":
            # Every later-designated vessel is kept. Other vessels are kept by a fixed hash of the IMO number at
            # one rate for every area, so the sample is random with respect to behaviour, the same whatever the
            # population, and reuses the cache wherever a chosen vessel was fetched before.
            import zlib
            rate = cfg["gfw"]["negative_rate"]
            must = set(sanc.imo) & ids
            sample = {i for i in ids - must if (zlib.crc32(f"neg:{i}".encode()) % 10_000) < rate * 10_000}
            chosen_by_task[name] = must | sample
            cached_n = sum((cache / i / "port_visits.json").exists() for i in must | sample)
            print(f"   {name}: {len(must | sample):,} vessels ({len(must):,} designated kept, {len(sample):,} others at "
                  f"rate {rate}); already cached {cached_n:,}, to fetch {len(must | sample) - cached_n:,}")
            continue
        cap = cfg["gfw"]["max_vessels"] if name == "sanctions" else cfg["gfw"].get("detention_sample", 3000)
        must = (set(sanc.imo) & ids) if name == "sanctions" else set()
        rest = sorted(ids - must)
        room = max(0, cap - len(must))
        sample = set(rng.choice(rest, size=min(room, len(rest)), replace=False)) if rest else set()
        chosen_by_task[name] = must | sample
        print(f"   {name}: {len(must | sample):,} vessels ({len(must):,} sanctioned kept, {len(sample):,} sampled)")
    chosen = sorted(set().union(*chosen_by_task.values())) if chosen_by_task else []
    if not args.skip_gfw:
        print("3/5 Global Fishing Watch fetch (cached, resumable)")
        status = asyncio.run(gfw.fetch(chosen, cfg, root, extra_ids=presence_ids))
        print(f"   {status}")
    else:
        print("3/5 GFW fetch skipped, using cache")
    if cfg["gfw"].get("sts_sar") and not args.skip_gfw and sts_boxes:
        print("   satellite check of hub loitering (dark vessels alongside), rate-limited")
        print(f"   {asyncio.run(gfw.fetch_sts_sar(sorted(chosen_by_task.get('sanctions', set())), cfg, root, sts_boxes))}")
    # Keep only vessels whose AIS events were actually fetched. A vessel with an identity record but no event
    # files would otherwise score zero port visits and zero gaps, and since every later-designated vessel is
    # always fetched, those empty rows would all be negatives (run 12 fault: 50% of negatives had no events).
    def _complete(i):
        d = cache / i
        return (d / "gaps.json").exists() and (d / "port_visits.json").exists()
    fetch_check = {}
    for name in list(chosen_by_task):
        ids = chosen_by_task[name]
        keep = {i for i in ids if _complete(i)}
        pos = set(sanc.imo) & ids
        fetch_check[name] = {"chosen": len(ids), "complete": len(keep),
                             "complete_share_designated": round(len(keep & pos) / max(1, len(pos)), 3),
                             "complete_share_other": round(len(keep - pos) / max(1, len(ids - pos)), 3)}
        print(f"   {name}: vessels with complete AIS event fetch {fetch_check[name]}")
        chosen_by_task[name] = keep
        tasks[name]["fetch_check"] = fetch_check[name]
    chosen = sorted(set().union(*chosen_by_task.values())) if chosen_by_task else []
    if cfg["news"]["enabled"] and not args.skip_news and not args.offline:
        print("3b/5 GDELT news fetch (cached, resumable, about 5 s per vessel)")
        print(f"   {news.fetch(population, cfg, root, chosen)}")

    print("4/5 Point-in-time features and models")
    chosen_set = set(chosen)
    results, scored_all = {}, []
    for name, tc in tasks.items():
        p = pop[name][pop[name].imo.isin(chosen_by_task[name])]

        def mk(t, p=p, name=name, tc=tc, dev_only=True, horizon=None):
            pp = p
            if name in AIS and fleet_years:
                # Population at t: tankers seen in the frame during the year before t.
                # Population at t: vessels seen on any sample day in the 12 months before t.
                lo = t - timedelta(days=365)
                pp = p[p.imo.map(lambda i: any(lo <= d < t for d in fleet_years.get(i, ())))]
            net_ids = None
            if name in AIS and fleet_years:
                # Owner networks over the full frame at t, not the sample (the sample keeps every
                # later-designated vessel, which would inflate their owners' fleets).
                lo = t - timedelta(days=365)
                net_ids = {i: frame_identities.get(i) for i, ds in fleet_years.items() if any(lo <= d < t for d in ds)}
            return F.build(pp, events, feat_links, cache, t, horizon or tc["horizon_days"], tc["lookback_days"], name,
                           set(mc["watch_port_countries"]), mc["strict_links"],
                           company_events=company_events, network_identities=net_ids,
                           presence_hist=presence_hist if (name in AIS and fleet_years) else None,
                           sts_boxes=sts_boxes if name in AIS else None,
                           exclude_imos=lockbox_imos if (dev_only and (name == "detention_ais" or (name == "sanctions" and cfg.get("lockbox", {}).get("untouched_vessels")))) else None).reset_index(drop=True)
        if name in AIS:
            tc["population"] = ("non-fishing vessels (GFW cargo, bunker, other non-fishing and insufficient-data "
                                "classes; GFW has no tanker class) seen in AIS presence in the configured areas "
                                f"({', '.join(cfg['fleet']['areas'])}) on any sample day in the 12 months before each cutoff"
                                if fleet_years else "Tokyo MoU inspected tankers")
        if name == "detention" and tc.get("mode") == "inspection":
            ins = feat_links[(feat_links.dataset == cfg["opensanctions"]["population_dataset"]) & feat_links.start_date.notna()]
            ins = ins.assign(d=pd.to_datetime(ins.start_date.str[:10], errors="coerce").dt.date).dropna(subset=["d"])
            ins = ins.groupby("imo").d.max().reset_index()
            split = sorted(ins.d)[int(len(ins) * (1 - tc["test_fraction"]))]
            print(f"   detention per inspection: {len(ins):,} inspections, test from {split}")
            tr = inspection_rows(p, events, feat_links, company_events, cache, tc, mc, ins[ins.d < split])
            te = inspection_rows(p, events, feat_links, company_events, cache, tc, mc, ins[ins.d >= split])
            sc = mk(max(ins.d) + timedelta(days=1))
            det_days = events[events.kind == "detention"].assign(d=lambda x: pd.to_datetime(x.date, errors="coerce").dt.date)
            window = det_days[(det_days.d >= min(ins.d)) & (det_days.d <= max(ins.d))]
            matched = window.merge(ins, on=["imo", "d"]).shape[0]
            tc.update({"train_cutoff": min(ins.d), "test_cutoff": split, "score_cutoff": max(ins.d),
                       "horizon_days": 0, "inspections": int(len(ins)),
                       "detentions_in_window": int(len(window)), "detentions_matching_inspection_date": int(matched),
                       "test_kind": f"per inspection, forward in time: train on inspections before {split}, "
                                    f"test on inspections from {split}"})
        elif tc.get("folds"):
            fold_res, fold_audit_src = [], []
            cache_rows = {}
            get = lambda t: cache_rows.setdefault(t, mk(t))
            sc = mk(tc["score_cutoff"], dev_only=False)
            for k, f in enumerate(tc["folds"]):
                tr = pd.concat([get(c) for c in f["train"]], ignore_index=True)
                te = get(f["test"])
                print(f"   sanctions fold {k + 1}: train rows {len(tr):,} ({int(tr.label.sum())} positives), "
                      f"test rows {len(te):,} ({int(te.label.sum())} positives)")
                last = k == len(tc["folds"]) - 1
                res_k, model_k, scored_k = train.run_task(name, tr, te, sc if last else te.head(5), cfg, drop=tc["drop"])
                fold_res.append({"test_cutoff": str(f["test"]), "train_cutoffs": [str(c) for c in f["train"]],
                                 "selected": res_k["selected"], "dropped": res_k.get("layers_dropped_in_training"),
                                 "test": res_k.get("test_time_forward"), "unseen_owner": res_k.get("test_unseen_owner_groups"),
                                 "cutoffs": res_k.get("cutoffs")})
                fold_audit_src.append({"audit": res_k.get("audit"), "test": res_k.get("test_time_forward")})
                preds = [dict(p_, fold=k) for p_ in res_k.pop("test_predictions", [])]
                fold_res[-1]["_preds"] = preds
            pooled = pd.DataFrame([p_ for fr in fold_res for p_ in fr.pop("_preds")])
            res = res_k
            res["rolling_folds"] = fold_res
            # Each window may select a different model, whose scores are on different scales. Pooling uses each
            # vessel's rank within its own window (v1.3.1); the raw pooled figure is kept for comparison.
            if len(pooled):
                res["test_pooled_raw"] = train.evaluate(pooled.y.values, pooled.p.values, pooled.group.values, 200)
                pooled["p"] = pooled.groupby("fold").p.rank(pct=True)
            res["test_pooled"] = train.evaluate(pooled.y.values, pooled.p.values, pooled.group.values,
                                                mc["bootstrap_reps"]) if len(pooled) else {}
            for col, key in (("p_tree", "test_pooled_tree"), ("rule_watch", "test_pooled_rule")):
                if len(pooled) and col in pooled and pooled[col].notna().all():
                    res[key] = train.evaluate(pooled.y.values, pooled[col].values, pooled.group.values, 200)
            res["audit_summary"] = audit.summarise(fold_audit_src, tc, cfg.get("audit", {}), pooled)
            LB = args.lockbox is not None and (not args.lockbox or name in args.lockbox)
            if LB and res["audit_summary"]["verdict"]["status"] == "NOT VALID":
                print("   lock-box kept closed: the development run is NOT VALID, so opening it would waste the only first look")
                res["lockbox_closed_reason"] = "development run NOT VALID"
            elif LB and cfg.get("lockbox", {}).get("untouched_vessels") and not lockbox_imos:
                print("   lock-box kept closed: no untouched vessels were found (new-area presence not fetched?)")
                res["lockbox_closed_reason"] = "no untouched vessels in the frame"
            elif LB and name == "sanctions" and cfg.get("lockbox", {}).get("cutoff") and \
                    dmax < _d(cfg["lockbox"]["cutoff"]) + timedelta(days=cfg["lockbox"].get("horizon_days", tc["horizon_days"])):
                print(f"   lock-box kept closed: outcomes observed to {dmax}, the pre-registered window to "
                      f"{_d(cfg['lockbox']['cutoff']) + timedelta(days=cfg['lockbox'].get('horizon_days', tc['horizon_days']))} "
                      "is not complete")
                res["lockbox_closed_reason"] = "outcome window not yet complete"
            elif LB:
                T = _d(cfg["lockbox"]["cutoff"]) if (name == "sanctions" and cfg.get("lockbox", {}).get("cutoff")) \
                    else tc["score_cutoff"]
                if T != tc["score_cutoff"]:
                    sc = mk(T, dev_only=False, horizon=cfg["lockbox"].get("horizon_days"))
                cuts = sorted({c for f in tc["folds"] for c in f["train"] + [f["test"]]})
                train_c = [c for c in cuts if c + timedelta(days=tc["horizon_days"]) <= T]
                trl = pd.concat([get(c) for c in train_c], ignore_index=True)
                use_lb = lockbox_imos and (name != "sanctions" or cfg.get("lockbox", {}).get("untouched_vessels"))
                lb_test = sc[sc.imo.isin(lockbox_imos)].reset_index(drop=True) if use_lb else sc
                need = cfg.get("prereg", {}).get("average_min_positives", 30)
                if int(lb_test.label.sum()) < need:
                    # Counting labels reveals nothing about the model, so the lock-box stays unopened.
                    print(f"   lock-box kept closed: {int(lb_test.label.sum())} positives, below the pre-registered {need}")
                    res["lockbox_closed_reason"] = (f"only {int(lb_test.label.sum())} positives among "
                                                    f"{len(lb_test):,} lock-box vessels, below the pre-registered {need}")
                    lb_test = None
            if LB and res.get("audit_summary", {}).get("verdict", {}).get("status") != "NOT VALID" \
                    and not res.get("lockbox_closed_reason"):
                lb_res, _, _ = train.run_task(name, trl, lb_test, sc.head(5), cfg, drop=tc["drop"])
                lbp = pd.DataFrame(lb_res.pop("test_predictions", []))
                lb_file = out / "LOCKBOX.json"
                prior = json.loads(lb_file.read_text()) if lb_file.exists() else None
                if prior and prior.get("lockbox_id") != (cfg.get("lockbox", {}).get("id") if name == "sanctions" else tc.get("lockbox_id")):
                    lb_file = out / f"LOCKBOX_{cfg['lockbox']['id'] if name == 'sanctions' else tc['lockbox_id']}.json"
                    prior = json.loads(lb_file.read_text()) if lb_file.exists() else None
                lb = {"lockbox_id": (cfg.get("lockbox", {}).get("id") if name == "sanctions" else tc.get("lockbox_id")), "opened": date.today().isoformat(),
                      "first_look": prior is None,
                      "population": ("vessels never in an evaluated population, held out of development"
                                     if lockbox_imos else "all vessels at the cutoff"),
                      "first_opened": (prior or {}).get("first_opened", date.today().isoformat()),
                      "test_cutoff": T.isoformat(), "train_cutoffs": [c.isoformat() for c in train_c],
                      "outcomes_observed_to": str(dmax), "model": lb_res["selected"],
                      "test": lb_res.get("test_time_forward"),
                      "audit": audit.summarise([lb_res], {"horizon_days": 0}, cfg.get("audit", {}), lbp)}
                pr = cfg.get("prereg", {})
                t_ = lb.get("test") or {}
                auc_, lo_, npos = t_.get("roc_auc"), (t_.get("roc_auc_ci95") or [None])[0], t_.get("positives") or 0
                mg = (lb["audit"].get("rule_margin") or {}).get("ci95", [None])[0]
                valid = lb["audit"]["verdict"]["status"] != "NOT VALID"
                if (valid and auc_ is not None and auc_ >= pr.get("good_min_auc", 0.8) and lo_ is not None
                        and lo_ >= pr.get("good_min_lower_ci", 0.7) and npos >= pr.get("good_min_positives", 30)
                        and (not pr.get("good_requires_margin_over_rule", True) or (mg is not None and mg > 0))):
                    grade = "GOOD"
                elif (valid and auc_ is not None and auc_ >= pr.get("average_min_auc", 0.7) and lo_ is not None
                        and lo_ >= pr.get("average_min_lower_ci", 0.55) and npos >= pr.get("average_min_positives", 30)):
                    grade = "AVERAGE"
                else:
                    grade = "NOT SHOWN"
                lb["grade"] = grade
                lb["grade_rules"] = pr
                lb_file.write_text(json.dumps(lb, indent=1, default=str))
                res["lockbox"] = lb
                print(f"   lock-box at {T}: AUC {(lb['test'] or {}).get('roc_auc')} (first look: {lb['first_look']})")
            cms = [fr.get("cutoffs") for fr in fold_res if fr.get("cutoffs")]
            if cms:
                res["pooled_confusion"] = train.sum_confusion(cms)
            auc_p = res["test_pooled"].get("roc_auc")
            res["target_met"] = bool(auc_p is not None and auc_p >= mc["target_auc"])
            res["settings"] = {k_: (v.isoformat() if isinstance(v, date) else v) for k_, v in tc.items() if k_ != "folds"}
            res["settings"]["identity_source"] = "AIS presence frame" if presence_hist else "GFW identity record"
            res["settings"]["test_kind"] = "rolling forward in time over half-year cutoffs (primary result: pooled folds)"
            res["gfw_match_rate_train"] = float(tr.gfw_matched.mean()) if len(tr) else None
            results[name] = res
            joblib.dump(model_k, out / f"model_{name}.joblib")
            scored_k["task"] = name
            scored_all.append(scored_k)
            tr.to_csv(out / f"features_{name}_train.csv", index=False)
            te.to_csv(out / f"features_{name}_test.csv", index=False)
            print(f"   {name}: pooled held-out AUC {auc_p if auc_p is None else round(auc_p, 3)}")
            continue
        else:
            tr = mk(tc["train_cutoff"])
            te = mk(tc["test_cutoff"]) if tc["test_cutoff"] else None
            sc = mk(tc["score_cutoff"])
        if "test_kind" in tc:
            pass
        elif te is None:  # no time-forward window: hold out owner groups instead
            gs = tr.group.unique(); rng.shuffle(gs)
            hold = set(gs[: max(1, len(gs) // 4)])
            te, tr = tr[tr.group.isin(hold)].reset_index(drop=True), tr[~tr.group.isin(hold)].reset_index(drop=True)
            tc["test_kind"] = "owner-group holdout at one cutoff (no forward window available)"
        else:
            tc["test_kind"] = "forward in time"
        for df, tag in ((tr, "train"), (te, "test"), (sc, "score")):
            df.to_csv(out / f"features_{name}_{tag}.csv", index=False)
        res, model, scored = train.run_task(name, tr, te, sc, cfg, drop=tc["drop"])
        res["settings"] = {k: (v.isoformat() if isinstance(v, date) else v) for k, v in tc.items()}
        pv_ = pd.DataFrame(res.pop("test_predictions", []))
        res["audit_summary"] = audit.summarise([res], tc, cfg.get("audit", {}), pv_ if len(pv_) else None)
        res["gfw_match_rate_train"] = float(tr.gfw_matched.mean()) if len(tr) else None
        results[name] = res
        joblib.dump(model, out / f"model_{name}.joblib")
        scored["task"] = name
        scored_all.append(scored)
        auc = (res.get("test_time_forward") or {}).get("roc_auc")
        print(f"   {name}: selected {res['selected']}, held-out AUC {auc if auc is None else round(auc, 3)}")

    print("5/5 Report and demo files")
    (out / "metrics.json").write_text(json.dumps(results, indent=1, default=str))
    if scored_all:
        pd.concat(scored_all).to_csv(out / "scores.csv", index=False)
    ev_out = events[events.imo.isin(chosen_set)][["imo", "kind", "date", "date_source", "authority", "reason"]]
    ev_out.to_csv(out / "evidence_events.csv", index=False)
    # Files the live lookup needs.
    population.to_csv(out / "population.csv", index=False)
    events.to_csv(out / "all_events.csv", index=False)
    feat_links.to_csv(out / "links.csv", index=False)
    company_events.to_csv(out / "company_events.csv", index=False)
    lk = links.copy()
    link_profile = (lk.groupby(["dataset", "role"], dropna=False)
                      .agg(links=("imo", "size"), vessels=("imo", "nunique"), dated=("start_date", lambda x: x.notna().mean()),
                           first=("start_date", lambda x: x.dropna().astype(str).min() if x.notna().any() else None), last=("start_date", lambda x: x.dropna().astype(str).max() if x.notna().any() else None)).reset_index())
    link_profile["used_as_feature"] = link_profile.dataset.isin(mc["feature_link_datasets"])
    link_profile = link_profile.sort_values(["used_as_feature", "links"], ascending=[False, False])
    link_profile.to_csv(out / "link_profile.csv", index=False)
    owner_index = {}
    for imo in chosen:
        ident = gfw.load_cache(imo, cache)["identity"]
        if ident and ident.get("registry_owners"):
            owner_index[imo] = ident["registry_owners"]
    (out / "owner_index.json").write_text(json.dumps(owner_index))
    coverage = {}
    for name in tasks:
        f = pd.read_csv(out / f"features_{name}_train.csv")
        coverage[name] = {c: float(f[c].notna().mean()) for c in ("gfw_matched", "sar_gaps_checked", "news_articles")
                          if c in f}
        coverage[name]["gfw_matched"] = float(f.gfw_matched.mean()) if "gfw_matched" in f else None
    coverage["_links"] = link_profile.to_dict("records")
    coverage["_company_events"] = int(len(company_events))
    report.write(out / "REPORT.md", results, date_sources, len(population), len(chosen), coverage)
    print(f"Done. Read {out / 'REPORT.md'}")


if __name__ == "__main__":
    main()
