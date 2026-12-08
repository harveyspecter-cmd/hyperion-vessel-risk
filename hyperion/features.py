"""Point-in-time feature construction.

Every feature for cutoff T uses only information dated before T:
  - static vessel facts (build year, type, tonnage) from the inspected-fleet list
  - flag and name history from GFW identity records with transmission dates
  - AIS gaps and port visits from GFW events in [T - lookback, T)
  - prior detentions and sanctions dated before T
  - owner network from GFW registry owners valid at T, and OpenSanctions
    company links dated before T (undated links are dropped when strict)
Labels use only events inside [T, T + horizon).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .gfw import load_cache


def _d(x):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return None
    try:
        return date.fromisoformat(str(x)[:10])
    except ValueError:
        return None


def _dt(x):
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _d8(x):
    try:
        return date(int(x[:4]), int(x[4:6]), int(x[6:8]))
    except (TypeError, ValueError):
        return None


def _flag_history(identity):
    rows = []
    for b in (identity or {}).get("self_reported_info") or []:
        rows.append((_d(b.get("transmission_date_from")), _d(b.get("transmission_date_to")),
                     b.get("flag"), b.get("n_ship_name") or b.get("ship_name")))
    return [r for r in rows if r[0]]


def _owners_at(identity, t):
    names = set()
    for o in (identity or {}).get("registry_owners") or []:
        f, to = _d(o.get("date_from")), _d(o.get("date_to"))
        if f and f <= t and (to is None or to >= t) and o.get("name"):
            names.add(" ".join(str(o["name"]).upper().split()))
    return names


def _ship_type(identity):
    for st in ((identity or {}).get("combined_sources_info") or [{}])[0].get("ship_types") or []:
        if st.get("name"):
            return st["name"]
    return None


def _port_key(p):
    a = ((p.get("port_visit") or {}).get("intermediate_anchorage") or {})
    k = a.get("anchorage_id") or a.get("id")
    if not k and a.get("name"):
        k = f"{a.get('name')}|{a.get('flag')}"
    return k


def _port_keys(visits, lo, t):
    """(anchorage, date) pairs for port visits starting in [lo, t)."""
    out = []
    for p in visits:
        s = _d(p.get("start")); k = _port_key(p)
        if s and k and lo <= s < t:
            out.append((k, s))
    return out


def copresence_counts(rows_keys, designated_keys, days=2):
    """For each vessel, the number of distinct vessels designated before t seen at the same anchorage within
    `days` days in the lookback year. designated_keys: {imo: [(anchorage, date)]}."""
    idx = defaultdict(list)
    for imo, keys in designated_keys.items():
        for k, d in keys:
            idx[k].append((d, imo))
    out = []
    for imo, keys in rows_keys:
        hit = set()
        for k, d in keys:
            for d2, other in idx.get(k, ()):
                if other != imo and abs((d - d2).days) <= days:
                    hit.add(other)
        out.append(float(len(hit)))
    return out


def vessel_features(imo, static, gfwd, t, lookback, watch_countries, presence=None, sts_boxes=None):
    """presence: optional sorted [(sample_day, flag, ship_name)] from the AIS presence frame. When given,
    identity features come from it, because today's identity record lacks earlier AIS IDs far more often
    for vessels designated later (run 11: 0.866 against 0.380), which would make missingness reveal the label."""
    lo = t - timedelta(days=lookback)
    f = {"imo": imo}
    by = static.get("build_year")
    f["age_years"] = (t.year - by) if by and by <= t.year else np.nan
    f["log_gt"] = np.log1p(static["gross_tonnage"]) if static.get("gross_tonnage") else np.nan
    f["log_dwt"] = np.log1p(static["dwt"]) if static.get("dwt") else np.nan

    ident = gfwd["identity"]
    f["gfw_matched"] = int(ident is not None)
    # Availability of each source for this vessel. Not model inputs: the audit uses them to check that
    # collection did not depend on the outcome.
    av = gfwd.get("_available", set())
    for k in ("gaps", "port_visits", "encounters", "loitering", "sar", "news", "sar_sts"):
        f[f"_av_{k}"] = int(k in av)
    if presence is not None:
        f["_av_presence"] = int(any(h[0] < t for h in presence))
    hist = _flag_history(ident)
    at_t = [h for h in hist if h[0] <= t and (h[1] is None or h[1] >= t)]
    before = [h for h in hist if h[0] < t]
    f["flag_at_t"] = (sorted(at_t, key=lambda h: h[0])[-1][2] if at_t else
                      (sorted(before, key=lambda h: h[0])[-1][2] if before else None))
    three_y = t - timedelta(days=3 * 365)
    recent = [h for h in before if (h[1] or t) >= three_y]
    f["n_flags_3y"] = len({h[2] for h in recent if h[2]}) if ident else np.nan
    f["n_names_3y"] = len({h[3] for h in recent if h[3]}) if ident else np.nan
    starts = sorted(h[0] for h in before)
    f["days_since_identity_change"] = (t - starts[-1]).days if len(starts) > 1 else np.nan
    if presence is not None:
        ph = [h for h in presence if h[0] < t]
        rec3 = [h for h in ph if h[0] >= three_y]
        f["flag_at_t"] = (ph[-1][1] or None) if ph else None
        f["n_flags_3y"] = len({h[1] for h in rec3 if h[1]}) if ph else np.nan
        f["n_names_3y"] = len({h[2] for h in rec3 if h[2]}) if ph else np.nan
        last_change = None
        for a, b in zip(ph, ph[1:]):
            if (a[1], a[2]) != (b[1], b[2]) and a[1] and b[1]:
                last_change = b[0]
        f["days_since_identity_change"] = (t - last_change).days if last_change else np.nan

    gaps = [g for g in gfwd["gaps"] if (s := _d(g.get("start"))) and lo <= s < t]
    hrs = [((g.get("gap") or {}).get("duration_hours") or 0.0) for g in gaps]
    f["n_gaps"] = len(gaps) if ident else np.nan
    f["n_gaps_24h"] = sum(h >= 24 for h in hrs) if ident else np.nan
    f["gap_hours_total"] = float(sum(hrs)) if ident else np.nan
    f["gap_hours_max"] = float(max(hrs)) if hrs else (0.0 if ident else np.nan)
    f["n_gaps_intentional"] = (sum(bool((g.get("gap") or {}).get("intentional_disabling")) for g in gaps)
                               if ident else np.nan)
    # Satellite reception before a gap: low reception makes a gap more likely to be a coverage artefact.
    rec = [(g.get("gap") or {}).get("positions_per_day_sat_reception") for g in gaps]
    rec = [r for r in rec if r is not None]
    f["gap_sat_reception_mean"] = float(np.mean(rec)) if rec else np.nan

    # SAR layer: radar detections not matched to AIS, near this vessel's gaps, before t.
    sar = gfwd.get("sar")
    if sar is None or not ident:
        f["sar_gaps_checked"] = f["sar_dark_detections"] = f["sar_any_dark"] = np.nan
    else:
        chk = [x for x in sar if x.get("detections") is not None and (s := _d(x.get("gap_start"))) and lo <= s < t
               and (_d(x.get("gap_end")) or s) < t]
        f["sar_gaps_checked"] = len(chk)
        f["sar_dark_detections"] = float(sum(x["detections"] for x in chk)) if chk else np.nan
        f["sar_any_dark"] = float(any(x["detections"] > 0 for x in chk)) if chk else np.nan

    # News layer: GDELT articles first seen before t.
    news = gfwd.get("news")
    if news is None:
        f["news_articles"] = f["news_adverse"] = np.nan
    else:
        arts = [a for a in news.get("articles", []) if (d := _d8(a.get("date"))) and lo <= d < t]
        f["news_articles"] = len(arts)
        f["news_adverse"] = sum(bool(a.get("adverse")) for a in arts)

    pv = [p for p in gfwd["port_visits"] if (s := _d(p.get("start"))) and lo <= s < t]
    countries = []
    for p in pv:
        a = ((p.get("port_visit") or {}).get("intermediate_anchorage") or {})
        countries.append(a.get("flag"))
    f["n_port_visits"] = len(pv) if ident else np.nan
    f["n_port_countries"] = len({c for c in countries if c}) if ident else np.nan
    f["n_watch_port_visits"] = sum(c in watch_countries for c in countries) if ident else np.nan
    f["share_watch_port_visits"] = (f["n_watch_port_visits"] / len(pv)) if pv else (0.0 if ident else np.nan)
    f["n_india_port_visits"] = sum(c == "IND" for c in countries) if ident else np.nan
    f["n_russia_port_visits"] = sum(c == "RUS" for c in countries) if ident else np.nan
    f["n_iran_port_visits"] = sum(c == "IRN" for c in countries) if ident else np.nan
    stays = []
    for p_ in pv:
        a, b = _dt(p_.get("start")), _dt(p_.get("end"))
        if a and b and b > a:
            stays.append((b - a).total_seconds() / 3600)
    f["port_stay_hours_median"] = float(np.median(stays)) if stays else np.nan
    # Recency (v1.4): the last 90 days before t, as designations tend to follow recent behaviour.
    t90 = t - timedelta(days=90)
    pv90 = [p_ for p_ in pv if _d(p_.get("start")) >= t90]
    c90 = [((p_.get("port_visit") or {}).get("intermediate_anchorage") or {}).get("flag") for p_ in pv90]
    f["n_port_visits_90d"] = len(pv90) if ident else np.nan
    f["n_russia_port_visits_90d"] = sum(c == "RUS" for c in c90) if ident else np.nan
    f["share_watch_port_visits_90d"] = (sum(c in watch_countries for c in c90) / len(pv90)) if pv90 else (0.0 if ident else np.nan)
    f["n_gaps_90d"] = sum(1 for g_ in (gfwd.get("gaps") or []) if (s_ := _d(g_.get("start"))) and t90 <= s_ < t) if ident else np.nan
    # Satellite (v1.4): unmatched radar detections next to the vessel while it loitered in a transfer area.
    ss = gfwd.get("sar_sts")
    if ss is None:
        f["sts_dark_events"] = f["sts_dark_detections"] = np.nan
    else:
        ok = [x for x in ss if (s_ := _d(x.get("start"))) and lo <= s_ < t]
        f["sts_dark_events"] = float(sum(x["detections"] > 0 for x in ok))
        f["sts_dark_detections"] = float(sum(x["detections"] for x in ok))

    # Encounters (possible ship-to-ship transfers) and loitering, when GFW provides them.
    for key, prefix in (("encounters", "encounters"), ("loitering", "loitering")):
        evs = gfwd.get(key)
        if evs is None or not ident:
            f[f"n_{prefix}"] = f[f"{prefix}_hours"] = np.nan
            continue
        win = [e for e in evs if (s_ := _d(e.get("start"))) and lo <= s_ < t]
        f[f"n_{prefix}"] = len(win)
        hrs = []
        for e in win:
            a, b = _dt(e.get("start")), _dt(e.get("end"))
            if a and b and b > a:
                hrs.append((b - a).total_seconds() / 3600)
        f[f"{prefix}_hours"] = float(sum(hrs))
    # Loitering inside known ship-to-ship transfer areas (boxes set in config [sts_hubs]).
    evs = gfwd.get("loitering")
    if sts_boxes is not None:
        if evs is None or not ident:
            f["n_sts_loitering"] = f["sts_loitering_hours"] = np.nan
        else:
            n_, h_ = 0, 0.0
            for e in evs:
                s_ = _d(e.get("start"))
                pos = e.get("position") or {}
                la, lo_ = pos.get("lat"), pos.get("lon")
                if not (s_ and lo <= s_ < t) or la is None or lo_ is None:
                    continue
                if any(b[0] <= lo_ <= b[2] and b[1] <= la <= b[3] for b in sts_boxes):
                    n_ += 1
                    a, b = _dt(e.get("start")), _dt(e.get("end"))
                    if a and b and b > a:
                        h_ += (b - a).total_seconds() / 3600
            f["n_sts_loitering"], f["sts_loitering_hours"] = n_, h_
    # IMO numbers are issued roughly in build order, so the number is a time-invariant proxy for build era,
    # available for every vessel alike. Numbers in the newer 1xxxxxx range are moved above 9999999.
    try:
        num = int(imo)
        f["imo_number_era"] = float(num + 10_000_000 if num < 2_000_000 else num)
    except (TypeError, ValueError):
        f["imo_number_era"] = np.nan
    if presence is not None:
        ph12 = [h for h in presence if lo <= h[0] < t and h[1]]
        f["flag_changes_12m"] = float(sum(a[1] != b[1] for a, b in zip(ph12, ph12[1:]))) if ph12 else np.nan
    f["_port_keys"] = _port_keys(gfwd.get("port_visits") or [], lo, t)
    f["_owners"] = _owners_at(ident, t)
    f["_ship_type_gfw"] = _ship_type(ident)
    return f


def build(population: pd.DataFrame, events: pd.DataFrame, links: pd.DataFrame, cache, t: date,
          horizon: int, lookback: int, task: str, watch_countries, strict_links=True, company_events=None,
          network_identities=None, presence_hist=None, sts_boxes=None, exclude_imos=None):
    """network_identities: optional {imo: GFW identity} for every vessel in the full (unsampled) population
    at t. When given, owner networks are counted over it, so sampling cannot shape them."""
    """Return one row per vessel at cutoff t with features, label and group key."""
    ev = events.copy()
    ev["d"] = ev["date"].map(_d)
    ev = ev[ev["d"].notna()]
    first_sanction = ev[ev.kind == "sanction"].groupby("imo")["d"].min()
    # Designations on other lists (US, EU, UN and others in OpenSanctions). Their first-seen dates can
    # only be later than the real listing date, so using them before t is conservative.
    other_first = ev[ev.kind == "other_list_sanction"].groupby("imo")["d"].min()
    det = ev[ev.kind == "detention"]
    end = t + timedelta(days=horizon)

    rows = []
    for rec in population.to_dict("records"):
        imo = rec["imo"]
        if exclude_imos and imo in exclude_imos:
            continue  # held out for the untouched lock-box test
        fs = first_sanction.get(imo)
        if task == "sanctions" and fs is not None and fs < t:
            continue  # already designated, not at risk
        r = vessel_features(imo, rec, load_cache(imo, cache), t, lookback, watch_countries,
                            presence=None if presence_hist is None else presence_hist.get(imo, []),
                            sts_boxes=sts_boxes)
        pv_file = cache / imo / "port_visits.json"
        r["_fetched"] = pv_file.stat().st_mtime if pv_file.exists() else np.nan  # audit only, not a model input
        dd = det[det.imo == imo]["d"]
        r["prior_detentions"] = int((dd < t).sum())
        of = other_first.get(imo)
        r["other_list_sanctioned_before_t"] = float(of is not None and of < t)
        r["sanctioned_before_t"] = int(fs is not None and fs < t)
        if task == "sanctions":
            r["label"] = int(fs is not None and t <= fs < end)
        else:
            r["label"] = int(((dd >= t) & (dd < end)).any())
        r["name"] = rec.get("name")
        rows.append(r)
    df = pd.DataFrame(rows)
    if df.empty:
        return df

    if company_events is not None:
        cst = company_state(links, company_events, events, t)
        for col, vals in company_features(list(df.imo), cst, t).items():
            df[col] = vals
    if network_identities is not None:
        pool = {i: _owners_at(idn, t) for i, idn in network_identities.items()}
        for i, ow in zip(df.imo, df._owners):
            pool.setdefault(i, ow)
        net = network_state(list(pool), list(pool.values()), first_sanction, links, cache, t, strict_links)
    else:
        net = network_state(df.imo, df._owners, first_sanction, links, cache, t, strict_links)
    for col, vals in network_features(df.imo, df._owners, net).items():
        df[col] = vals

    other_before = set(other_first[other_first < t].index)
    ov = net["owner_vessels"]
    for imo in other_before:
        for o in _owners_at(load_cache(imo, cache)["identity"], t):
            ov[o].add(imo)
    df["owner_peers_other_list"] = [(len(set().union(*(ov[o] for o in ow)) & other_before - {i}) if ow else np.nan)
                                    for i, ow in zip(df.imo, df._owners)]
    if task == "sanctions":
        lo_ = t - timedelta(days=lookback)
        des = {i: _port_keys(load_cache(i, cache)["port_visits"] or [], lo_, t) for i in first_sanction[first_sanction < t].index}
        df["port_copresence_designated"] = copresence_counts(list(zip(df.imo, df._port_keys)), des)
    df["group"] = [sorted(ow)[0] if ow else f"vessel:{i}" for i, ow in zip(df.imo, df._owners)]
    df["cutoff"] = t.isoformat()
    return df.drop(columns=["_owners", "_port_keys"])


def network_state(imos, owners_list, first_sanction, links, cache, t, strict_links=True, extra_owners=None):
    """Owner and company network as known at t. extra_owners maps imo to owner names at t."""
    owner_vessels = defaultdict(set)
    for imo, owners in zip(imos, owners_list):
        for o in owners:
            owner_vessels[o].add(imo)
    sanctioned_before = set(first_sanction[first_sanction < t].index)
    for imo in sanctioned_before:
        ow = (extra_owners or {}).get(imo)
        if ow is None:
            ow = _owners_at(load_cache(imo, cache)["identity"], t)
        for o in ow:
            owner_vessels[o].add(imo)
    lk = links.copy()
    lk["sd"] = lk["start_date"].map(_d)
    lk = lk[lk.sd.notna() & (lk.sd < t)] if strict_links else lk[(lk.sd.isna()) | (lk.sd < t)]
    return {"owner_vessels": owner_vessels, "sanctioned_before": sanctioned_before,
            "comp_vessels": lk.groupby("company_id")["imo"].apply(set).to_dict(),
            "vessel_comps": lk.groupby("imo")["company_id"].apply(set).to_dict()}


def network_features(imos, owners_list, net):
    ov, sb, cv, vc = net["owner_vessels"], net["sanctioned_before"], net["comp_vessels"], net["vessel_comps"]
    return {
        "owner_fleet_size": [max((len(ov[o] | {i}) for o in ow), default=np.nan) for i, ow in zip(imos, owners_list)],
        "owner_peers_sanctioned": [(len(set().union(*(ov[o] for o in ow)) & sb - {i}) if ow else np.nan)
                                   for i, ow in zip(imos, owners_list)],
        "linked_company_sanction_peers": [
            len(set().union(*(cv.get(c, set()) for c in vc.get(i, set()))) & sb - {i}) for i in imos],
    }


INDIA = {"in", "ind", "india"}


def company_state(links, company_events, events, t, allow_first_seen=False):
    """Vessel to company links and company records known before t."""
    lk = links.copy()
    lk["sd"] = lk["start_date"].map(_d)
    lk = lk[lk.sd.notna() & (lk.sd < t)]
    ce = company_events.copy()
    if not allow_first_seen and "date_source" in ce:
        ce = ce[ce.date_source != "first_seen"]
    ce["d"] = ce["date"].map(_d)
    sanctioned_cos = set(ce[ce.d.notna() & (ce.d < t)].company_key)
    det = events[events.kind == "detention"].copy()
    det["d"] = det["date"].map(_d)
    det = det[det.d.notna() & (det.d < t)]
    det_by_vessel = det.groupby("imo").size().to_dict()
    return {"vessel_cos": lk.groupby("imo")["company_id"].apply(set).to_dict(),
            "co_vessels": lk.groupby("company_id")["imo"].apply(set).to_dict(),
            "co_country": lk.dropna(subset=["company_country"]).groupby("company_id")["company_country"].first().to_dict(),
            "sanctioned_cos": sanctioned_cos, "det_by_vessel": det_by_vessel,
            "det_dates": det.groupby("imo")["d"].apply(sorted).to_dict()}


def company_features(imos, st, t):
    out = {k: [] for k in ("company_linked", "company_fleet", "company_detentions_other", "company_detention_rate",
                           "company_sanctioned_before_t", "company_india", "detentions_3y", "days_since_last_detention")}
    for i in imos:
        cos = st["vessel_cos"].get(i, set())
        fleet = set().union(*(st["co_vessels"].get(c, set()) for c in cos)) if cos else set()
        others = fleet - {i}
        det_o = sum(st["det_by_vessel"].get(v, 0) for v in others)
        out["company_linked"].append(float(bool(cos)))
        out["company_fleet"].append(float(len(fleet)) if cos else np.nan)
        out["company_detentions_other"].append(float(det_o) if cos else np.nan)
        out["company_detention_rate"].append(det_o / len(others) if others else np.nan)
        out["company_sanctioned_before_t"].append(float(bool(cos & st["sanctioned_cos"])) if cos else np.nan)
        out["company_india"].append(float(any(str(st["co_country"].get(c, "")).lower() in INDIA for c in cos)) if cos else np.nan)
        dd = st["det_dates"].get(i, [])
        out["detentions_3y"].append(float(sum((t - d).days <= 3 * 365 for d in dd)))
        out["days_since_last_detention"].append(float((t - dd[-1]).days) if dd else np.nan)
    return out


# gfw_matched is kept for coverage reporting only. Whether GFW can match an
# IMO today is present-day knowledge, so it is not a model input.
NUMERIC = ["age_years", "log_gt", "log_dwt", "n_flags_3y", "n_names_3y",
           "days_since_identity_change", "n_gaps", "n_gaps_24h", "gap_hours_total", "gap_hours_max",
           "n_gaps_intentional", "gap_sat_reception_mean", "sar_gaps_checked", "sar_dark_detections",
           "sar_any_dark", "news_articles", "news_adverse", "n_port_visits", "n_port_countries", "n_watch_port_visits",
           "share_watch_port_visits", "n_india_port_visits", "prior_detentions", "sanctioned_before_t",
           "owner_fleet_size", "owner_peers_sanctioned", "linked_company_sanction_peers",
           "company_fleet", "company_detentions_other", "company_detention_rate", "company_sanctioned_before_t",
           "company_india", "detentions_3y", "days_since_last_detention",
           "n_russia_port_visits", "n_iran_port_visits", "port_stay_hours_median",
           "n_encounters", "encounters_hours", "n_loitering", "loitering_hours",
           "other_list_sanctioned_before_t", "owner_peers_other_list",
           "imo_number_era", "flag_changes_12m", "n_sts_loitering", "sts_loitering_hours", "port_copresence_designated",
           "n_port_visits_90d", "n_russia_port_visits_90d", "share_watch_port_visits_90d", "n_gaps_90d",
           "sts_dark_events", "sts_dark_detections"]
CATEGORICAL = ["flag_at_t"]
AIS_FEATURES = ["n_gaps", "n_gaps_24h", "gap_hours_total", "gap_hours_max", "n_gaps_intentional",
                "gap_sat_reception_mean", "n_port_visits", "n_port_countries", "n_watch_port_visits",
                "share_watch_port_visits", "n_india_port_visits", "n_russia_port_visits", "n_iran_port_visits",
                "port_stay_hours_median", "n_port_visits_90d", "n_russia_port_visits_90d", "share_watch_port_visits_90d",
                "n_gaps_90d"]
ENCOUNTER_FEATURES = ["n_encounters", "encounters_hours", "n_loitering", "loitering_hours", "n_sts_loitering",
                      "sts_loitering_hours"]
VESSEL_FACT_FEATURES = ["imo_number_era"]
COPRESENCE_FEATURES = ["port_copresence_designated"]
OTHER_LIST_FEATURES = ["other_list_sanctioned_before_t", "owner_peers_other_list"]
SAR_FEATURES = ["sar_gaps_checked", "sar_dark_detections", "sar_any_dark"]
STS_SAR_FEATURES = ["sts_dark_events", "sts_dark_detections"]
NEWS_FEATURES = ["news_articles", "news_adverse"]
IDENTITY_FEATURES = ["n_flags_3y", "n_names_3y", "days_since_identity_change", "flag_at_t", "flag_changes_12m"]
NETWORK_FEATURES = ["owner_fleet_size", "owner_peers_sanctioned", "linked_company_sanction_peers"]
HISTORY_FEATURES = ["prior_detentions", "sanctioned_before_t", "detentions_3y", "days_since_last_detention"]
COMPANY_FEATURES = ["company_fleet", "company_detentions_other", "company_detention_rate",
                    "company_sanctioned_before_t", "company_india"]
SOURCE_GROUPS = {"AIS behaviour (GFW)": AIS_FEATURES, "Encounters and loitering (GFW)": ENCOUNTER_FEATURES,
                 "Other sanctions lists (OpenSanctions)": OTHER_LIST_FEATURES, "Satellite SAR (GFW)": SAR_FEATURES,
                 "News (GDELT)": NEWS_FEATURES, "Identity history (GFW)": IDENTITY_FEATURES,
                 "Ownership network": NETWORK_FEATURES, "Company performance (PSC links)": COMPANY_FEATURES, "Inspection and sanction history": HISTORY_FEATURES,
                 "Vessel facts (IMO number era)": VESSEL_FACT_FEATURES,
                 "Co-location with designated vessels": COPRESENCE_FEATURES,
                 "Satellite: dark vessels at transfer hubs": STS_SAR_FEATURES}
