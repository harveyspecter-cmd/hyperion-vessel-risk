"""Self-audit run on every model run. It turns the leak classes found in runs 3 to 12 into checks.

Root cause of every leak so far: data was collected or kept differently for vessels that later had the outcome
(always fetched, refetched, listed in sanctions collections, present in today's snapshots). So the audit asks one
question in several ways: does anything other than the vessel's own past behaviour separate the outcomes?

Checks:
  A1 source availability by outcome (training rows): sources whose availability differs are removed before modelling
  A2 label-shuffle null test: the pipeline trained on shuffled labels must score near 0.5 on the test rows
  A3 single-feature scan: any feature that alone ranks the outcome very well must have a stated real-world reason
  A4 design integrity: label windows closed before each test cutoff, enough positives, sample completeness
  A5 seed stability of the cross-validated AUC
  A6 margin over the one-feature rule, with a paired owner-group bootstrap interval
Verdict: NOT VALID if A2 or A4 fails; VALID WITH CAUTIONS if A3, A5 or A6 raise a caution; else VALID.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.metrics import roc_auc_score

from .features import (AIS_FEATURES, COPRESENCE_FEATURES, ENCOUNTER_FEATURES, IDENTITY_FEATURES, NEWS_FEATURES,
                       SAR_FEATURES, STS_SAR_FEATURES)

PORT = [c for c in AIS_FEATURES if "port" in c] + COPRESENCE_FEATURES
GAPS = [c for c in AIS_FEATURES if c not in PORT]
SOURCE_FEATURES = {
    "gaps": GAPS, "port_visits": PORT, "encounters": [c for c in ENCOUNTER_FEATURES if "encounter" in c],
    "loitering": [c for c in ENCOUNTER_FEATURES if "loiter" in c], "sar": SAR_FEATURES, "news": NEWS_FEATURES,
    "presence": IDENTITY_FEATURES, "sar_sts": STS_SAR_FEATURES,
}


def availability_screen(train_df, max_gap):
    """A1. Uses training rows only. Returns (features to drop, table)."""
    rows, drop = [], []
    pos = train_df.label == 1
    for src, feats in SOURCE_FEATURES.items():
        col = f"_av_{src}"
        if col not in train_df:
            continue
        a1, a0 = float(train_df.loc[pos, col].mean()), float(train_df.loc[~pos, col].mean())
        bad = abs(a1 - a0) >= max_gap
        rows.append({"source": src, "available_positives": a1, "available_others": a0, "dropped": bool(bad)})
        if bad:
            drop += feats
    return drop, rows


def null_test(model, Xtr, ytr, Xte, yte, cutoffs, reps=20, seed=0):
    """A2. Shuffle labels within each training cutoff, refit, score the real test labels.
    Returns the mean null AUC and sd0, the standard deviation of a random score's AUC on these test labels
    (Mann-Whitney under no signal). With 15 to 20 positives sd0 is about 0.07, so single draws far from 0.5
    are expected. A leak pushes the mean ABOVE 0.5 by more than 3 x sd0; a mean below 0.5 cannot be a leak."""
    rng = np.random.default_rng(seed)
    yte = np.asarray(yte)
    if len(np.unique(yte)) < 2:
        return None
    out = []
    for _ in range(reps):
        ys = ytr.copy().values
        for c in np.unique(cutoffs):
            m = cutoffs == c
            ys[m] = rng.permutation(ys[m])
        if len(np.unique(ys)) < 2:
            continue
        p = clone(model).fit(Xtr, ys).predict_proba(Xte)[:, 1]
        out.append(float(roc_auc_score(yte, p)))
    if not out:
        return None
    n1 = int(yte.sum()); n0 = len(yte) - n1
    sd0 = float(np.sqrt((n1 + n0 + 1) / (12 * n1 * n0)))
    return {"mean": float(np.mean(out)), "min": float(min(out)), "max": float(max(out)), "reps": len(out),
            "sd0": sd0, "positives": n1}


def single_feature_scan(train_df, cols, threshold):
    """A3. AUC of each numeric feature alone on training rows (missing as lowest value), either direction."""
    out = []
    y = train_df.label
    if y.nunique() < 2:
        return out
    for c in cols:
        x = pd.to_numeric(train_df[c], errors="coerce")
        if x.notna().sum() == 0 or x.nunique() < 2:
            continue
        a = roc_auc_score(y, x.fillna(x.min() - 1))
        a = max(a, 1 - a)
        if a >= threshold:
            out.append({"feature": c, "auc_alone": float(a)})
    return sorted(out, key=lambda d: -d["auc_alone"])


def seed_spread(cv_fn, model, X, y, g, folds, seeds=(0, 1, 2)):
    """A5."""
    v = [cv_fn(model, X, y, g, folds, seed=s) for s in seeds]
    v = [x for x in v if x == x]
    return {"values": v, "spread": float(max(v) - min(v)) if v else None}


def paired_margin(y, p_model, p_rule, groups, reps=1000, seed=0):
    """A6. Model AUC minus rule AUC with an owner-group bootstrap interval."""
    rng = np.random.default_rng(seed)
    d = pd.DataFrame({"y": np.asarray(y), "a": np.asarray(p_model), "b": np.asarray(p_rule), "g": np.asarray(groups)})
    idx = d.groupby("g").indices; keys = list(idx)
    point = roc_auc_score(d.y, d.a) - roc_auc_score(d.y, d.b)
    vals = []
    for _ in range(reps):
        s = d.iloc[np.concatenate([idx[k] for k in rng.choice(keys, size=len(keys), replace=True)])]
        if s.y.nunique() == 2:
            vals.append(roc_auc_score(s.y, s.a) - roc_auc_score(s.y, s.b))
    lo, hi = (np.percentile(vals, [2.5, 97.5]) if vals else (np.nan, np.nan))
    return {"margin": float(point), "ci95": [float(lo), float(hi)]}


def fetch_timing(test_df, p, cfg_a):
    """A7. Does fetch timing explain the result? Positives and others can be fetched on different days (run 17:
    fetch time alone gave AUC 0.82 for the outcome). Re-scores the test rows using only vessels fetched on the
    days that hold most test positives, and compares with the full test."""
    if "_fetched" not in test_df or test_df.label.nunique() < 2:
        return None
    day = pd.to_datetime(test_df["_fetched"], unit="s").dt.date
    y = test_df.label.values
    pos_days = day[y == 1].value_counts(normalize=True)
    keep_days, cum = [], 0.0
    for d_, share in pos_days.items():
        keep_days.append(d_); cum += share
        if cum >= cfg_a.get("fetch_core_share", 0.9):
            break
    m = day.isin(keep_days).values
    out = {"fetch_time_auc": float(roc_auc_score(y[~np.isnan(test_df["_fetched"].values)],
                                                  test_df["_fetched"].dropna().values)),
           "core_days": [str(d) for d in keep_days], "core_rows": int(m.sum()), "core_positives": int(y[m].sum()),
           "full_auc": float(roc_auc_score(y, p))}
    out["core_auc"] = float(roc_auc_score(y[m], np.asarray(p)[m])) if len(np.unique(y[m])) == 2 else None
    return out


def verdict(a, cfg_a):
    """Combine checks into one verdict with reasons."""
    fails, cautions = [], []
    for n in a.get("null_auc", []):
        if not n:
            continue
        z = (n["mean"] - 0.5) / n["sd0"]
        if n["mean"] > cfg_a.get("null_hard_fail_auc", 0.70):
            fails.append(f"A2 label-shuffle mean AUC {n['mean']:.3f} is above {cfg_a.get('null_hard_fail_auc', 0.70)}: "
                         "scores line up with the test outcome without learning it, which points to a code fault")
        elif abs(z) > cfg_a.get("null_caution_sd", 2):
            cautions.append(f"A2 label-shuffle mean AUC {n['mean']:.3f} is {z:+.1f} noise widths from 0.5 "
                            f"({n['positives']} positives); with rare outcomes a tree fitted to random labels scores "
                            "dense and sparse parts of the data differently, so this is read as a caution")
    for ft in a.get("fetch_timing", []):
        if not ft or ft.get("core_auc") is None:
            continue
        drop = ft["full_auc"] - ft["core_auc"]
        if ft["core_positives"] >= cfg_a.get("min_test_positives", 15) and drop > cfg_a.get("max_fetch_drop", 0.05):
            fails.append(f"A7 AUC falls from {ft['full_auc']:.3f} to {ft['core_auc']:.3f} when only vessels fetched "
                         f"on the positives' main fetch days are scored: fetch timing explains part of the result")
        elif ft["core_positives"] < cfg_a.get("min_test_positives", 15):
            cautions.append(f"A7 only {ft['core_positives']} positives on the main fetch days; fetch timing not tested")
    d = a.get("design", {})
    for msg in d.get("errors", []):
        fails.append(f"A4 {msg}")
    for msg in d.get("warnings", []):
        cautions.append(f"A4 {msg}")
    known = cfg_a.get("known_signals", {})
    for f in a.get("strong_features", []):
        if f["feature"] not in known:
            cautions.append(f"A3 {f['feature']} alone reaches AUC {f['auc_alone']:.3f} on training rows and has no "
                            "stated real-world reason in config [audit.known_signals]")
    sp = a.get("seed_spread")
    if sp is not None and sp > cfg_a["max_seed_spread"]:
        cautions.append(f"A5 cross-validated AUC moves by {sp:.3f} across seeds")
    m = a.get("rule_margin")
    if m and m["ci95"][0] == m["ci95"][0] and m["ci95"][0] <= 0:
        cautions.append(f"A6 the model's margin over the one-feature rule is {m['margin']:.3f} "
                        f"(95% interval {m['ci95'][0]:.3f} to {m['ci95'][1]:.3f}), not shown to be above zero")
    for s in a.get("dropped_sources", []):
        cautions.append(f"A1 source '{s}' was removed: its availability differed by outcome in training rows")
    status = "NOT VALID" if fails else ("VALID WITH CAUTIONS" if cautions else "VALID")
    return {"status": status, "fails": fails, "cautions": cautions}


def summarise(fold_results, tc, cfg_a, pooled=None):
    """Combine per-fold audit records and design checks into one verdict."""
    auds = [r.get("audit") or {} for r in fold_results]
    a = {"null_auc": [n for x in auds for n in (x.get("null_auc") or []) if n is not None],
         "strong_features": (auds[-1].get("strong_features") if auds else []) or [],
         "seed_spread": max([x["seed_spread"] for x in auds if x.get("seed_spread") is not None], default=None),
         "dropped_sources": sorted({s for x in auds for s in x.get("dropped_sources", [])}),
         "fetch_timing": [x.get("fetch_timing") for x in auds if x.get("fetch_timing")],
         "availability": auds[-1].get("availability") if auds else []}
    errors, warnings = [], []
    h = tc.get("horizon_days", 0)
    from datetime import date, timedelta
    for f in tc.get("folds", []) or []:
        late = [c for c in f["train"] if (c if isinstance(c, date) else date.fromisoformat(str(c))) + timedelta(days=h)
                > (f["test"] if isinstance(f["test"], date) else date.fromisoformat(str(f["test"])))]
        if late:
            errors.append(f"training cutoffs {late} have label windows that close after test cutoff {f['test']}")
    for r in fold_results:
        t = r.get("test_time_forward") or r.get("test") or {}
        if t.get("positives") is not None and t["positives"] < cfg_a.get("min_test_positives", 15):
            warnings.append(f"only {t['positives']} positives in a test window; intervals are wide")
    fc = tc.get("fetch_check")
    if fc:
        if min(fc["complete_share_designated"], fc["complete_share_other"]) < cfg_a.get("min_complete_share", 0.95):
            warnings.append(f"complete AIS fetch for {fc['complete_share_designated']:.3f} of designated and "
                            f"{fc['complete_share_other']:.3f} of other chosen vessels; the rest are not scored")
        if abs(fc["complete_share_designated"] - fc["complete_share_other"]) > cfg_a.get("max_complete_gap", 0.05):
            errors.append("complete-fetch share differs by outcome by more than "
                          f"{cfg_a.get('max_complete_gap', 0.05)}: the scored sample depends on the outcome")
    a["design"] = {"errors": errors, "warnings": warnings}
    if pooled is not None and len(pooled) and "rule_watch" in pooled and pooled.y.nunique() == 2 \
            and pooled.rule_watch.notna().all():
        a["rule_margin"] = paired_margin(pooled.y, pooled.p, pooled.rule_watch, pooled.group)
    a["verdict"] = verdict(a, cfg_a)
    return a
