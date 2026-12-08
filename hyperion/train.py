"""Model selection, held-out evaluation and scoring.

Rules that keep the AUC honest:
  1. Labels come from public records and are never reshaped to reach a target.
  2. The model and its settings are chosen by grouped cross-validation on the
     training cutoff only. The test cutoff is scored once, after selection.
  3. The test is forward in time (later cutoff, later labels). A second test
     restricts it to owner groups never seen in training.
  4. Results are reported whether or not they reach the target.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import GroupKFold, StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler

from .features import CATEGORICAL, NUMERIC, SOURCE_GROUPS


def _logistic(num, cat, C):
    pre = ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median", add_indicator=True)),
                          ("sc", StandardScaler())]), num),
        ("cat", Pipeline([("imp", SimpleImputer(strategy="constant", fill_value="UNK")),
                          ("oh", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=20))]), cat),
    ])
    return Pipeline([("pre", pre), ("clf", LogisticRegression(C=C, max_iter=2000, class_weight="balanced"))])


def _hgb(num, cat, lr, leaf, balanced=False):
    pre = ColumnTransformer([
        ("num", "passthrough", num),
        ("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=np.nan,
                               encoded_missing_value=np.nan, min_frequency=20), cat),
    ])
    clf = HistGradientBoostingClassifier(learning_rate=lr, max_iter=300, min_samples_leaf=leaf,
                                         l2_regularization=1.0, categorical_features=list(range(len(num), len(num) + len(cat))),
                                         class_weight="balanced" if balanced else None, random_state=0)
    return Pipeline([("pre", pre), ("clf", clf)])


def candidates(num, cat):
    out = {}
    for C in (0.1, 1.0):
        out[f"logistic_C{C}"] = _logistic(num, cat, C)
    for lr in (0.03, 0.08):
        for leaf in (20, 60):
            out[f"hgb_lr{lr}_leaf{leaf}"] = _hgb(num, cat, lr, leaf)
    # Class-balanced boosting helps when positives are rare.
    for leaf in (20, 60):
        out[f"hgb_balanced_lr0.03_leaf{leaf}"] = _hgb(num, cat, 0.03, leaf, balanced=True)
    return out


def hash_group(g):
    import zlib
    return zlib.crc32(str(g).encode())


def _usable(df, cols):
    return [c for c in cols if c in df and df[c].notna().any() and df[c].nunique(dropna=True) > 1]


def grouped_cv_auc(model, X, y, groups, folds, return_oof=False, seed=0):
    """AUC of pooled out-of-fold predictions, folds grouped by owner and stratified by outcome.
    Pooling is more stable than averaging per-fold AUCs when positives are few."""
    k = min(folds, len(set(groups)), int(y.sum()))
    if k < 2 or y.nunique() < 2:
        return np.nan
    oof = np.full(len(y), np.nan)
    for tr, va in StratifiedGroupKFold(n_splits=k, shuffle=True, random_state=seed).split(X, y, groups):
        if y.iloc[tr].nunique() < 2:
            continue
        m = clone(model).fit(X.iloc[tr], y.iloc[tr])
        oof[va] = m.predict_proba(X.iloc[va])[:, 1]
    ok = ~np.isnan(oof)
    auc = float(roc_auc_score(y[ok], oof[ok])) if y[ok].nunique() == 2 else np.nan
    return (auc, oof) if return_oof else auc


def _confusion(y, p, cut):
    y = np.asarray(y); f = np.asarray(p) >= cut
    tp = int((f & (y == 1)).sum()); fp = int((f & (y == 0)).sum())
    fn = int((~f & (y == 1)).sum()); tn = int((~f & (y == 0)).sum())
    prec = tp / (tp + fp) if tp + fp else None; rec = tp / (tp + fn) if tp + fn else None
    f1 = 2 * prec * rec / (prec + rec) if prec and rec else None
    return {"cutoff": float(cut), "tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": prec, "recall": rec,
            "f1": f1, "specificity": tn / (tn + fp) if tn + fp else None, "flagged_share": float(f.mean())}


def choose_cutoffs(y, oof, cost_ratio):
    """Cutoffs from out-of-fold training predictions only (BMLP S5, Mid-Term Q1d).
    youden: maximises recall + specificity. cost: minimises cost_ratio x misses + false alarms."""
    from sklearn.metrics import roc_curve
    ok = ~np.isnan(oof); y = np.asarray(y)[ok]; p = oof[ok]
    if len(np.unique(y)) < 2:
        return {}
    fpr, tpr, thr = roc_curve(y, p)
    youden = float(thr[1:][np.argmax((tpr - fpr)[1:])])
    grid = np.unique(p)
    costs = [cost_ratio * ((p < c) & (y == 1)).sum() + ((p >= c) & (y == 0)).sum() for c in grid]
    return {"youden": youden, "cost": float(grid[int(np.argmin(costs))])}


def sum_confusion(fold_cutoffs):
    out = {}
    for kind in ("youden", "cost"):
        rows = [fc["test"][kind] for fc in fold_cutoffs if fc.get("test", {}).get(kind)]
        if not rows:
            continue
        t = {k: sum(r[k] for r in rows) for k in ("tp", "fp", "fn", "tn")}
        prec = t["tp"] / (t["tp"] + t["fp"]) if t["tp"] + t["fp"] else None
        rec = t["tp"] / (t["tp"] + t["fn"]) if t["tp"] + t["fn"] else None
        t.update({"precision": prec, "recall": rec, "f1": 2 * prec * rec / (prec + rec) if prec and rec else None,
                  "flagged_share": (t["tp"] + t["fp"]) / sum(t.values())})
        out[kind] = t
    return out


def missingness_by_label(df, cols, min_gap=0.2):
    """Share of missing and of zero values per feature, by outcome. A large gap means the feature's
    availability, not its value, could be telling the model the label."""
    out = []
    for c in cols:
        if c not in df:
            continue
        x = df[c]; pos = df.label == 1
        m1, m0 = float(x[pos].isna().mean()), float(x[~pos].isna().mean())
        z1 = z0 = None
        if pd.api.types.is_numeric_dtype(x):
            z1, z0 = float((x[pos] == 0).mean()), float((x[~pos] == 0).mean())
        flag = abs(m1 - m0) >= min_gap or (z1 is not None and abs(z1 - z0) >= min_gap)
        out.append({"feature": c, "missing_pos": m1, "missing_neg": m0, "zero_pos": z1, "zero_neg": z0, "flag": bool(flag)})
    return sorted(out, key=lambda d: -max(abs(d["missing_pos"] - d["missing_neg"]),
                                          abs((d["zero_pos"] or 0) - (d["zero_neg"] or 0))))


def vif_table(df, cols):
    """Variance inflation factors (BMLP S3) on median-imputed numeric features, from the inverse correlation matrix."""
    X = df[cols].apply(pd.to_numeric, errors="coerce")
    X = X.fillna(X.median()).loc[:, lambda d: d.std() > 0]
    if X.shape[1] < 2:
        return []
    v = np.diag(np.linalg.pinv(np.corrcoef(X.values, rowvar=False)))
    return sorted(({"feature": c, "vif": float(x)} for c, x in zip(X.columns, v)), key=lambda d: -d["vif"])


def manager_tree(num):
    """Depth-3 tree on numeric features, readable as rules (BMLP S8, S9, Mid-Term Q1e)."""
    from sklearn.impute import SimpleImputer
    from sklearn.tree import DecisionTreeClassifier
    return Pipeline([("imp", SimpleImputer(strategy="median")),
                     ("tree", DecisionTreeClassifier(max_depth=3, min_samples_leaf=40, class_weight="balanced",
                                                     random_state=0))])


RULE_FEATURE = "share_watch_port_visits"  # simple screen: share of port calls in watch-list countries


def select_layers(train_df, num, cat, folds, min_gain=0.005, passes=2):
    """Drop whole data layers that lower training cross-validated AUC. Uses training rows only."""
    cols = num + cat
    y, g = train_df.label, train_df.group
    ref = lambda n, c: _logistic(n, c, 1.0)
    base = grouped_cv_auc(ref(num, cat), train_df[cols], y, g, folds)
    log, dropped = [{"step": "all layers", "cv_auc": base}], []
    for _ in range(passes):
        best = None
        for src, feats in SOURCE_GROUPS.items():
            if src in dropped:
                continue
            keep = [c for c in cols if c not in feats]
            if len(keep) == len(cols) or not keep:
                continue
            n2 = [c for c in keep if c in num]; c2 = [c for c in keep if c in cat]
            a = grouped_cv_auc(ref(n2, c2), train_df[keep], y, g, folds)
            if a == a and (best is None or a > best[1]):
                best = (src, a, n2, c2)
        if best is None or base != base or best[1] - base < min_gain:
            break
        dropped.append(best[0]); num, cat, base = best[2], best[3], best[1]; cols = num + cat
        log.append({"step": f"drop {best[0]}", "cv_auc": base})
    return num, cat, dropped, log


def group_bootstrap_ci(y, p, groups, reps, seed=0):
    rng = np.random.default_rng(seed)
    df = pd.DataFrame({"y": np.asarray(y), "p": np.asarray(p), "g": np.asarray(groups)})
    idx = df.groupby("g").indices
    keys = list(idx)
    vals = []
    for _ in range(reps):
        pick = np.concatenate([idx[k] for k in rng.choice(keys, size=len(keys), replace=True)])
        s = df.iloc[pick]
        if s.y.nunique() == 2:
            vals.append(roc_auc_score(s.y, s.p))
    return (float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))) if vals else (np.nan, np.nan)


def evaluate(y, p, groups, reps):
    y = np.asarray(y)
    if len(np.unique(y)) < 2:
        return {"n": int(len(y)), "positives": int(y.sum()), "roc_auc": None, "note": "single class"}
    lo, hi = group_bootstrap_ci(y, p, groups, reps)
    order = np.argsort(-np.asarray(p))
    top = order[: max(1, len(order) // 10)]
    return {
        "n": int(len(y)), "positives": int(y.sum()), "base_rate": float(y.mean()),
        "roc_auc": float(roc_auc_score(y, p)), "roc_auc_ci95": [lo, hi],
        "pr_auc": float(average_precision_score(y, p)), "brier": float(brier_score_loss(y, p)),
        "top_decile_lift": float(y[top].mean() / y.mean()) if y.mean() > 0 else None,
    }


def calibration_table(y, p, bins=10):
    d = pd.DataFrame({"y": y, "p": p})
    d["bin"] = pd.qcut(d.p.rank(method="first"), q=min(bins, len(d)), labels=False)
    return d.groupby("bin").agg(mean_score=("p", "mean"), observed_rate=("y", "mean"), n=("y", "size")).reset_index()


def run_task(name, train_df, test_df, score_df, cfg, drop=()):
    mc = cfg["model"]
    from . import audit
    ac = cfg.get("audit", {})
    av_drop, av_table = audit.availability_screen(train_df, ac.get("max_availability_gap", 0.05))
    num = [c for c in _usable(train_df, NUMERIC) if c not in drop and c not in av_drop]
    cat = [c for c in _usable(train_df, CATEGORICAL) if c not in av_drop]
    cols = num + cat
    Xtr, ytr, gtr = train_df[cols], train_df.label, train_df.group
    if ytr.nunique() < 2:
        raise SystemExit(f"{name}: the training rows contain only one outcome class ({int(ytr.sum())} positives). "
                         "Check the cutoffs in config.toml.")

    sel_log, dropped = [], []
    if mc.get("select_layers", True):
        num, cat, dropped, sel_log = select_layers(train_df, num, cat, mc["cv_folds"])
        cols = num + cat
        Xtr = train_df[cols]
    cv = {k: grouped_cv_auc(m, Xtr, ytr, gtr, mc["cv_folds"]) for k, m in candidates(num, cat).items()}
    best = max((k for k in cv if not np.isnan(cv[k])), key=lambda k: cv[k], default="logistic_C1.0")
    model = candidates(num, cat)[best].fit(Xtr, ytr)
    _, oof = grouped_cv_auc(candidates(num, cat)[best], Xtr, ytr, gtr, mc["cv_folds"], return_oof=True)
    cuts = choose_cutoffs(ytr, oof, mc.get("cost_miss_vs_false_alarm", 100))
    tree = manager_tree(num).fit(train_df[num], ytr) if num else None
    aud = {"availability": av_table, "dropped_sources": [r["source"] for r in av_table if r["dropped"]],
           "seed_spread": audit.seed_spread(grouped_cv_auc, candidates(num, cat)[best], Xtr, ytr, gtr,
                                            mc["cv_folds"])["spread"],
           "strong_features": audit.single_feature_scan(train_df, num, ac.get("single_feature_auc", 0.85))}

    result = {"task": name, "features": cols, "cv_auc_by_candidate": cv, "selected": best,
              "layers_dropped_in_training": dropped, "layer_selection_log": sel_log,
              "train": {"n": int(len(ytr)), "positives": int(ytr.sum()), "cutoff": train_df.cutoff.iloc[0]}}

    if test_df is not None and len(test_df):
        Xte, yte = test_df[cols], test_df.label
        p = model.predict_proba(Xte)[:, 1]
        result["test_time_forward"] = evaluate(yte, p, test_df.group, mc["bootstrap_reps"])
        p_tree = tree.predict_proba(test_df[num])[:, 1] if tree is not None else np.full(len(p), np.nan)
        rule = (test_df[RULE_FEATURE].fillna(0).values if RULE_FEATURE in test_df else np.full(len(p), np.nan))
        result["test_predictions"] = [{"imo": i, "group": g, "y": int(a), "p": float(b), "p_tree": float(c),
                                       "rule_watch": float(d)}
                                      for i, g, a, b, c, d in zip(test_df.imo, test_df.group, yte, p, p_tree, rule)]
        result["cutoffs"] = {"train_oof": cuts, "cost_ratio": mc.get("cost_miss_vs_false_alarm", 100),
                             "test": {k: _confusion(yte, p, v) for k, v in cuts.items()}}
        if yte.nunique() == 2:
            if tree is not None:
                from sklearn.tree import export_text
                result["manager_tree"] = {"test": evaluate(yte, p_tree, test_df.group, 200),
                                          "rules": export_text(tree.named_steps["tree"], feature_names=list(num),
                                                               decimals=2)}
            if RULE_FEATURE in test_df:
                result["rule_baseline"] = {"feature": RULE_FEATURE,
                                           "test": evaluate(yte, rule, test_df.group, 200)}
        aud["fetch_timing"] = audit.fetch_timing(test_df, p, ac)
        aud["null_auc"] = [audit.null_test(candidates(num, cat)[best], Xtr, ytr, Xte, yte, train_df.cutoff.values,
                                           ac.get("null_reps", 20))]
        result["missingness_by_label"] = missingness_by_label(pd.concat([train_df, test_df]), cols)
        result["vif_train"] = vif_table(train_df, num)[:8]
        result["test_time_forward"]["cutoff"] = test_df.cutoff.iloc[0]
        # Forward test on owner groups removed from training entirely: a second
        # model is fitted without a deterministic quarter of owner groups, then
        # scored on those groups at the later cutoff.
        hold = {g for g in set(gtr) | set(test_df.group) if (hash_group(g) % 4) == 0}
        keep = ~gtr.isin(hold)
        sel = test_df.group.isin(hold).values
        if ytr[keep].nunique() == 2 and sel.any():
            m_h = clone(model).fit(Xtr[keep], ytr[keep])
            result["test_unseen_owner_groups"] = evaluate(
                yte[sel], m_h.predict_proba(Xte[sel])[:, 1], test_df.group[sel], mc["bootstrap_reps"])
        result["calibration"] = calibration_table(yte.values, p).to_dict("records")
        if yte.nunique() == 2:
            pi = permutation_importance(model, Xte, yte, scoring="roc_auc", n_repeats=5, random_state=0)
            result["permutation_importance"] = sorted(
                ({"feature": c, "auc_drop": float(m)} for c, m in zip(cols, pi.importances_mean)),
                key=lambda d: -d["auc_drop"])
        # Drop-one-source ablations with the selected model type: how much each layer adds.
        base_auc = result["test_time_forward"].get("roc_auc")
        abl = {}
        for src, feats in SOURCE_GROUPS.items():
            keep = [c for c in cols if c not in feats]
            if len(keep) == len(cols) or not keep:
                continue
            n2 = [c for c in keep if c in num]; c2 = [c for c in keep if c in cat]
            m2 = candidates(n2, c2)[best].fit(train_df[keep], ytr)
            r = evaluate(yte, m2.predict_proba(test_df[keep])[:, 1], test_df.group, 200)
            abl[src] = {"roc_auc_without": r.get("roc_auc"),
                        "auc_contribution": (base_auc - r["roc_auc"]) if base_auc and r.get("roc_auc") else None}
        static = [c for c in cols if c in ("age_years", "log_gt", "log_dwt")]
        if static:
            r = evaluate(yte, _logistic(static, [], 1.0).fit(train_df[static], ytr).predict_proba(test_df[static])[:, 1],
                         test_df.group, 200)
            result["baseline_age_size_only_auc"] = r.get("roc_auc")
        result["source_ablation"] = abl
        # India-linked subgroup: vessels with an Indian port visit in the lookback year.
        if "n_india_port_visits" in test_df or "company_india" in test_df:
            ind = np.zeros(len(test_df), dtype=bool)
            for c in ("n_india_port_visits", "company_india"):
                if c in test_df:
                    ind |= (test_df[c].fillna(0) > 0).values
            result["test_india_calling"] = evaluate(yte[ind], p[ind], test_df.group[ind], mc["bootstrap_reps"])
        # Precision in the 50 highest-scored vessels, for comparison with the proposal's precision test.
        k = min(50, len(p))
        result["precision_at_50"] = float(yte.values[np.argsort(-p)[:k]].mean())
        auc = result["test_time_forward"].get("roc_auc")
        result["target_auc"] = mc["target_auc"]
        result["target_met"] = bool(auc is not None and auc >= mc["target_auc"])

    result["audit"] = aud
    # Refit on all labelled data for the demo, score the latest cutoff.
    full = pd.concat([train_df, test_df]) if test_df is not None else train_df
    final = candidates(num, cat)[best].fit(full[cols], full.label)
    scored = score_df.copy()
    scored["score"] = final.predict_proba(score_df[cols])[:, 1]
    scored["percentile"] = scored.score.rank(pct=True) * 100
    return result, final, scored
