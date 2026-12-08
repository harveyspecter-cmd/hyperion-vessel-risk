"""Write outputs/REPORT.md from the run's metrics. Every number comes from the run."""
from __future__ import annotations

TASK_TEXT = {
    "sanctions": ("Sanctions designation", "first designation of the vessel on a published sanctions list "
                  "within the horizon after the cutoff (proxy for war-risk and P&I cover exposure)"),
    "detention": ("Port State Control detention", "detention at a Tokyo MoU inspection, or within the horizon after "
                  "the cutoff in cutoff mode (proxy for hull and machinery condition)"),
    "detention_ais": ("Detention within 6 months, AIS fleet (v1.3)", "any Tokyo MoU detention dated within 180 days "
                      "after the cutoff, for vessels in the AIS frame (proxy for hull and machinery condition; only "
                      "vessels calling at Tokyo MoU ports can be detained under this label)"),
}


def _f(x, nd=3):
    return "n/a" if x is None else (f"{x:.{nd}f}" if isinstance(x, float) else str(x))


def write(path, results, date_sources, n_population, n_chosen, coverage=None):
    L = ["# HYPERION real-data model report", "",
         "Labels are public records. They are proxies, not insurer claims or losses. "
         "No label was altered to reach a target. Model choice used training-period cross-validation only.", "",
         f"Inspected-fleet population with IMO: {n_population:,}. Vessels sent for AIS history: {n_chosen:,}.", ""]
    for name, r in results.items():
        title, meaning = TASK_TEXT[name]
        s = r["settings"]
        tf = r.get("test_time_forward") or {}
        uo = r.get("test_unseen_owner_groups") or {}
        L += [f"## {title}", ""] + _audit_lines(r) + [f"Outcome: {meaning}.", "",
              f"Test design: {s.get('test_kind')}. Train cutoff {s['train_cutoff']}, test cutoff {s.get('test_cutoff')}, "
              f"horizon {s['horizon_days']} days, event dates span {s['event_span'][0]} to {s['event_span'][1]}.", "",
              f"Selected model: {r['selected']} (grouped CV AUC on training data "
              f"{_f(r['cv_auc_by_candidate'].get(r['selected']))}).", "",
              "| Measure | Held-out (forward) | Forward, owner groups held out of training |", "|---|---|---|",
              f"| Vessels | {tf.get('n')} | {uo.get('n')} |",
              f"| Positives | {tf.get('positives')} | {uo.get('positives')} |",
              f"| Base rate | {_f(tf.get('base_rate'))} | {_f(uo.get('base_rate'))} |",
              f"| ROC AUC | {_f(tf.get('roc_auc'))} | {_f(uo.get('roc_auc'))} |",
              f"| 95% CI (owner-group bootstrap) | {', '.join(_f(x) for x in tf.get('roc_auc_ci95', []) )} | "
              f"{', '.join(_f(x) for x in uo.get('roc_auc_ci95', []))} |",
              f"| PR AUC | {_f(tf.get('pr_auc'))} | {_f(uo.get('pr_auc'))} |",
              f"| Top-decile lift | {_f(tf.get('top_decile_lift'), 2)} | {_f(uo.get('top_decile_lift'), 2)} |", ""]
        pooled = r.get("test_pooled")
        if pooled:
            L += ["**Primary result: all rolling test windows pooled.** The table above is the last window only.", "",
                  "| Test window | Trained on cutoffs | Model | Layers dropped in training | Vessels | Positives | ROC AUC | 95% CI |",
                  "|---|---|---|---|---|---|---|---|"]
            for f in r.get("rolling_folds", []):
                t = f.get("test") or {}
                L.append(f"| {f['test_cutoff']} | {', '.join(f['train_cutoffs'])} | {f['selected']} | "
                         f"{', '.join(f.get('dropped') or []) or 'none'} | {t.get('n')} | {t.get('positives')} | "
                         f"{_f(t.get('roc_auc'))} | {', '.join(_f(x) for x in t.get('roc_auc_ci95', []))} |")
            L.append(f"| **Pooled** | | | | {pooled.get('n')} | {pooled.get('positives')} | **{_f(pooled.get('roc_auc'))}** | "
                     f"{', '.join(_f(x) for x in pooled.get('roc_auc_ci95', []))} |")
            if r.get("test_pooled_raw"):
                L += ["", f"Pooled figures use each vessel's rank within its own test window, because windows can "
                          f"select different models. Raw pooled AUC for comparison: {_f(r['test_pooled_raw'].get('roc_auc'))}."]
            L += ["", f"Pooled PR AUC {_f(pooled.get('pr_auc'))}, top-decile lift {_f(pooled.get('top_decile_lift'), 2)}. "
                  "A vessel can appear in both windows; the interval resamples owner groups to allow for that.", ""]
            tf = pooled
        L += _decision_lines(r)
        if r.get("layer_selection_log"):
            L += ["Layer selection on training data (last window): " + "; ".join(
                f"{x['step']} CV AUC {_f(x['cv_auc'])}" for x in r["layer_selection_log"]) + ".", ""]
        met = r.get("target_met")
        ci = tf.get("roc_auc_ci95") or [None, None]
        if met is not None:
            verdict = "met" if met else "not met"
            sure = (" The lower confidence bound is also above the target." if met and ci[0] and ci[0] >= r["target_auc"]
                    else " The confidence interval includes values below the target." if met else "")
            L += [f"Target AUC {r['target_auc']}: **{verdict}** on the {'pooled ' if pooled else ''}held-out test.{sure}", ""]
        ind = r.get("test_india_calling") or {}
        if ind:
            L += [f"India-linked vessels in the test set (an Indian port visit in the lookback year, or a linked India-based company): "
                  f"{ind.get('n')} vessels, {ind.get('positives')} positives, ROC AUC {_f(ind.get('roc_auc'))}.", ""]
        if r.get("precision_at_50") is not None:
            L += [f"Precision in the 50 highest-scored test vessels: {_f(r['precision_at_50'])} "
                  f"(base rate {_f(tf.get('base_rate'))}). The proposal's precision test used a hand-picked 50-vessel set; "
                  f"this one uses the model's own top 50 on unseen future outcomes.", ""]
        if r.get("baseline_age_size_only_auc") is not None:
            L += [f"Baseline using only age and size: ROC AUC {_f(r['baseline_age_size_only_auc'])}.", ""]
        abl = r.get("source_ablation") or {}
        if abl:
            L += ["| Data layer removed | AUC without it | AUC it adds |", "|---|---|---|"]
            L += [f"| {k} | {_f(v.get('roc_auc_without'))} | {_f(v.get('auc_contribution'))} |" for k, v in abl.items()]
            L += ["", "A layer adding less than about 0.01 is not shown to help on this outcome.", ""]
        pi = r.get("permutation_importance") or []
        if pi:
            L += ["Top drivers on the test set (AUC drop when shuffled): "
                  + ", ".join(f"{d['feature']} {d['auc_drop']:.3f}" for d in pi[:8]) + ".", ""]
        L += [f"GFW identity match rate in training rows: {_f(r.get('gfw_match_rate_train'))}.", ""]
        if s.get("id_check"):
            c = s["id_check"]
            L += [f"AIS vessel IDs seen before the cutoffs but missing from today's identity record: designated vessels "
                  f"{_f(c['designated_share_missing_ids'])}, other vessels {_f(c['other_share_missing_ids'])}. "
                  "Events are fetched for these IDs too, so a later change of MMSI does not hide earlier activity.", ""]
        if s.get("fetch_check"):
            c = s["fetch_check"]
            L += [f"Vessels scored: {c['complete']:,} of {c['chosen']:,} chosen, only those with a complete AIS event fetch "
                  f"(designated {_f(c['complete_share_designated'])}, others {_f(c['complete_share_other'])}).", ""]
        if s.get("excluded_features"):
            L += ["Excluded as not time-safe (today's registry snapshot): " + ", ".join(s["excluded_features"]) + ".", ""]
        if s.get("population"):
            L += [f"Population: {s['population']}.", ""]
        if s.get("designations_per_year"):
            L += ["Dated first designations per year (vessels): " + ", ".join(f"{y} {n}" for y, n in s["designations_per_year"].items())
                  + ". Test year chosen by label completeness, not by model results.", ""]
        if s.get("first_seen_check"):
            c = s["first_seen_check"]
            L += [f"First-seen date check: {c['vessels_with_both']} vessels have both a published designation date "
                  f"(from {c.get('since', '2023-01-01')}) "
                  f"and a first-seen date; median lag {_f(c['median_lag_days'], 0)} days; share within {c['window_days']} days "
                  f"{_f(c['share_within_days'], 2)}. First-seen dates used for undated vessels: "
                  f"{'yes, for designations from ' + c.get('since', '') if s.get('first_seen_dates_used') else 'no'}. "
                  "The validation start date was moved from 2023 to 2024 after the 2023-based check failed; "
                  "the change rests on label quality, not on model results.", ""]
        if s.get("inspections"):
            L += [f"Inspections: {s['inspections']:,}. Detentions in the inspection window: {s['detentions_in_window']:,}, "
                  f"of which {s['detentions_matching_inspection_date']:,} fall on a recorded inspection date. "
                  "A low share means the link date is not the inspection date and this design needs review.", ""]
        if s.get("drop"):
            L += [f"Dropped for short history: {', '.join(s['drop'])}.", ""]
    if coverage:
        L += ["## Layer coverage in training rows", "", "| Model | AIS identity matched | SAR gaps checked | News fetched |",
              "|---|---|---|---|"]
        for t, c in coverage.items():
            if t.startswith("_"):
                continue
            L.append(f"| {t} | {_f(c.get('gfw_matched'))} | {_f(c.get('sar_gaps_checked'))} | {_f(c.get('news_articles'))} |")
        L.append("")
    if coverage and coverage.get("_links"):
        L += ["## Vessel to company links", "", f"Company sanction records parsed: {coverage.get('_company_events', 0):,}.", "",
              "| Dataset | Role | Used as feature | Links | Vessels | Share dated | First date | Last date |",
              "|---|---|---|---|---|---|---|---|"]
        for r in coverage["_links"][:25]:
            L.append(f"| {r['dataset']} | {str(r['role'])[:60]} | {'yes' if r.get('used_as_feature') else 'no'} | {r['links']} | "
                     f"{r['vessels']} | {r['dated']:.2f} | {r['first']} | {r['last']} |")
        L += ["", "Only links from the inspection datasets, dated in or after 1990 and before a cutoff, are used at that cutoff. "
                  "Links in the sanctions collection are excluded because they exist mostly for vessels later investigated "
                  "or designated. Full table in link_profile.csv.", ""]
    L += ["## Event date sources", "", "| Kind | Date source | Count |", "|---|---|---|"]
    for row in date_sources.itertuples():
        L.append(f"| {row.kind} | {row.date_source} | {row.n} |")
    L += ["", "## Limits that apply to every result above", "",
          "- Proxies only. Detention and designation are not insured losses, and no insurer exposure or claim data is used.",
          "- Detention population: vessels inspected under the Tokyo MoU in the source's latest year, which conditions on survival to that year. "
          "Sanctions population: as stated in its section.",
          "- GFW gaps and port visits are algorithmic estimates labelled apparent by GFW, and AIS coverage varies by region.",
          "- Owner names are matched as text without entity resolution.",
          "- SAR dark detections near a gap are consistent with dark activity but do not identify the vessel; radar coverage is mostly coastal.",
          "- News matching uses the IMO number and distinctive names only, so it misses coverage and can include unrelated articles.",
          "- OpenSanctions and GFW data are licensed for non-commercial use. A commercial product needs licences.",
          "- Scores rank vessels within this population. They are not probabilities of loss and not underwriting advice."]
    path.write_text("\n".join(L) + "\n")


def _cm_row(name, c):
    return (f"| {name} | {_f(c.get('cutoff')) if 'cutoff' in c else 'per fold'} | {c['tp']} | {c['fp']} | {c['fn']} | "
            f"{c['tn']} | {_f(c.get('precision'))} | {_f(c.get('recall'))} | {_f(c.get('f1'))} | "
            f"{_f(c.get('flagged_share'))} |")


def _decision_lines(r):
    """Cutoffs, confusion matrix, simple baselines, the manager tree, VIF and the missingness check."""
    L = []
    cm = r.get("pooled_confusion") or {k: v for k, v in ((r.get("cutoffs") or {}).get("test") or {}).items()}
    if cm:
        ratio = (r.get("cutoffs") or {}).get("cost_ratio")
        L += ["### From score to decision", "",
              "Cutoffs are chosen on out-of-fold training predictions only, then applied to the test windows. "
              f"Youden maximises recall plus specificity. The cost cutoff assumes one missed vessel costs {ratio} false "
              "referrals; that ratio is my assumption, not an insurer's figure.", "",
              "| Cutoff | Value | TP | FP | FN | TN | Precision | Recall | F1 | Share flagged |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        L += [_cm_row(k, v) for k, v in cm.items()]
        L += ["", "Counts are pooled over the rolling test windows." if r.get("pooled_confusion") else "", ""]
    base = []
    tp, rp = r.get("test_pooled_tree") or (r.get("manager_tree") or {}).get("test"), \
        r.get("test_pooled_rule") or (r.get("rule_baseline") or {}).get("test")
    main = (r.get("test_pooled") or r.get("test_time_forward") or {}).get("roc_auc")
    if tp or rp:
        L += ["| Model | ROC AUC on the same test rows | PR AUC |", "|---|---|---|",
              f"| Selected model | {_f(main)} | {_f((r.get('test_pooled') or r.get('test_time_forward') or {}).get('pr_auc'))} |"]
        if tp:
            L.append(f"| Depth-3 tree (readable rules) | {_f(tp.get('roc_auc'))} | {_f(tp.get('pr_auc'))} |")
        if rp:
            L.append(f"| Rule: share of port calls in watch-list countries | {_f(rp.get('roc_auc'))} | {_f(rp.get('pr_auc'))} |")
        L += ["", "If the rule comes close to the model, the model adds little beyond a screen an underwriter can run by hand.", ""]
    mt = r.get("manager_tree")
    if mt and mt.get("rules"):
        L += ["Depth-3 tree, last window (values are class-balanced, so leaf scores rank vessels and are not probabilities):",
              "", "```", mt["rules"].rstrip(), "```", ""]
    v = r.get("vif_train") or []
    if v:
        L += ["Highest variance inflation factors on training rows (above 10 means the coefficients overlap and "
              "should not be read one by one): " + ", ".join(f"{d['feature']} {d['vif']:.1f}" for d in v[:6]) + ".", ""]
    mb = [d for d in (r.get("missingness_by_label") or []) if d["flag"]]
    L += ["### Leak check: does a feature's availability differ by outcome?", ""]
    if mb:
        L += ["| Feature | Missing, positives | Missing, others | Zero, positives | Zero, others |", "|---|---|---|---|---|"]
        L += [f"| {d['feature']} | {_f(d['missing_pos'])} | {_f(d['missing_neg'])} | {_f(d['zero_pos'])} | "
              f"{_f(d['zero_neg'])} |" for d in mb[:12]]
        L += ["", "A gap of 0.2 or more is flagged. A flagged feature that is also a top driver needs a reason in the "
              "real world (for example, designated vessels really do call at Russian ports more often) before the "
              "result can be trusted.", ""]
    else:
        L += ["No feature shows a gap of 0.2 or more in missing or zero values between outcomes.", ""]
    if (r.get("settings") or {}).get("identity_source"):
        L += [f"Flag and name history taken from: {r['settings']['identity_source']}.", ""]
    return L


def _audit_lines(r):
    a = r.get("audit_summary") or {}
    v = a.get("verdict")
    if not v:
        return []
    L = [f"### Run validity: **{v['status']}**", "",
         "Self-audit on every run (hyperion/audit.py). Only a VALID or VALID WITH CAUTIONS result may be quoted, "
         "and cautions must be quoted with it.", ""]
    L += [f"- Fail: {x}" for x in v["fails"]] + [f"- Caution: {x}" for x in v["cautions"]]
    if not v["fails"] and not v["cautions"]:
        L.append("- All checks passed.")
    L.append("")
    if a.get("null_auc"):
        L += ["Label-shuffle test by window: " + "; ".join(
            f"mean {x['mean']:.3f} over {x['reps']} shuffles (range {x['min']:.3f} to {x['max']:.3f}), "
            f"noise width {x['sd0']:.3f} with {x['positives']} positives" for x in a["null_auc"] if x)
              + ". A leak shows as a mean well above 0.5.", ""]
    for ft in a.get("fetch_timing") or []:
        L += [f"Fetch timing: fetch time alone gives AUC {ft['fetch_time_auc']:.3f} for the outcome. Scoring only "
              f"vessels fetched on {', '.join(ft['core_days'])} ({ft['core_rows']:,} rows, {ft['core_positives']} "
              f"positives): AUC {_f(ft.get('core_auc'))} against {ft['full_auc']:.3f} on all test rows.", ""]
    av = a.get("availability") or []
    if av:
        L += ["| Source | Available, positives | Available, others | Removed |", "|---|---|---|---|"]
        L += [f"| {x['source']} | {_f(x['available_positives'])} | {_f(x['available_others'])} | "
              f"{'yes' if x['dropped'] else 'no'} |" for x in av]
        L.append("")
    sf = a.get("strong_features") or []
    if sf:
        L += ["Strong single features on training rows: " + ", ".join(f"{x['feature']} {x['auc_alone']:.3f}" for x in sf[:8]) + ".", ""]
    m = a.get("rule_margin")
    if m:
        L += [f"Margin over the one-feature rule (share of watch-list port calls): {m['margin']:+.3f} AUC "
              f"(95% interval {m['ci95'][0]:+.3f} to {m['ci95'][1]:+.3f}).", ""]
    if r.get("lockbox_closed_reason"):
        L += [f"Lock-box kept closed ({r['lockbox_closed_reason']}); it can still be opened for a first look.", ""]
    lb = r.get("lockbox")
    if lb:
        t = lb.get("test") or {}
        L += [f"**Lock-box test** at {lb['test_cutoff']}, trained on {', '.join(lb['train_cutoffs'])}, outcomes observed "
              f"to {lb['outcomes_observed_to']} (a shorter window than 12 months): ROC AUC {_f(t.get('roc_auc'))} "
              f"(95% CI {', '.join(_f(x) for x in t.get('roc_auc_ci95', []))}), {t.get('positives')} positives in "
              f"{t.get('n')} vessels. Verdict {lb['audit']['verdict']['status']}. "
              + (f"Population: {lb.get('population')}. " if lb.get("population") else "")
              + (f"Pre-registered grade: **{lb['grade']}**. " if lb.get("grade") else "")
              + ("First look." if lb["first_look"] else f"NOT a first look: first opened {lb['first_opened']}, so this "
                 "number has been seen before and is no longer an untouched test."), ""]
    return L
