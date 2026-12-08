# HYPERION real-data model report

Labels are public records. They are proxies, not insurer claims or losses. No label was altered to reach a target. Model choice used training-period cross-validation only.

Inspected-fleet population with IMO: 20,469. Vessels sent for AIS history: 13,756.

## Sanctions designation

### Run validity: **VALID WITH CAUTIONS**

Self-audit on every run (hyperion/audit.py). Only a VALID or VALID WITH CAUTIONS result may be quoted, and cautions must be quoted with it.

- Caution: A2 label-shuffle mean AUC 0.582 is +5.1 noise widths from 0.5 (336 positives); with rare outcomes a tree fitted to random labels scores dense and sparse parts of the data differently, so this is read as a caution
- Caution: A1 source 'sar' was removed: its availability differed by outcome in training rows

Label-shuffle test by window: mean 0.520 over 20 shuffles (range 0.399 to 0.616), noise width 0.012 with 606 positives; mean 0.582 over 20 shuffles (range 0.491 to 0.656), noise width 0.016 with 336 positives. A leak shows as a mean well above 0.5.

Fetch timing: fetch time alone gives AUC 0.813 for the outcome. Scoring only vessels fetched on 2026-11-11, 2026-11-27 (6,336 rows, 595 positives): AUC 0.916 against 0.920 on all test rows.

Fetch timing: fetch time alone gives AUC 0.851 for the outcome. Scoring only vessels fetched on 2026-11-11, 2026-11-27 (6,029 rows, 329 positives): AUC 0.938 against 0.943 on all test rows.

| Source | Available, positives | Available, others | Removed |
|---|---|---|---|
| gaps | 1.000 | 1.000 | no |
| port_visits | 1.000 | 1.000 | no |
| encounters | 1.000 | 1.000 | no |
| loitering | 1.000 | 1.000 | no |
| sar | 0.150 | 0.286 | yes |
| news | 0.003 | 0.009 | no |
| presence | 1.000 | 1.000 | no |
| sar_sts | 0.903 | 0.892 | no |

Margin over the one-feature rule (share of watch-list port calls): +0.198 AUC (95% interval +0.177 to +0.220).

Lock-box kept closed (outcome window not yet complete); it can still be opened for a first look.

Outcome: first designation of the vessel on a published sanctions list within the horizon after the cutoff (proxy for war-risk and P&I cover exposure).

Test design: rolling forward in time over half-year cutoffs (primary result: pooled folds). Train cutoff 2023-07-01, test cutoff 2025-01-01, horizon 365 days, event dates span 2017-10-03 to 2026-11-05.

Selected model: hgb_lr0.03_leaf60 (grouped CV AUC on training data 0.951).

| Measure | Held-out (forward) | Forward, owner groups held out of training |
|---|---|---|
| Vessels | 7779 | 1909 |
| Positives | 336 | 79 |
| Base rate | 0.043 | 0.041 |
| ROC AUC | 0.943 | 0.951 |
| 95% CI (owner-group bootstrap) | 0.931, 0.954 | 0.933, 0.967 |
| PR AUC | 0.497 | 0.501 |
| Top-decile lift | 7.48 | 7.63 |

**Primary result: all rolling test windows pooled.** The table above is the last window only.

| Test window | Trained on cutoffs | Model | Layers dropped in training | Vessels | Positives | ROC AUC | 95% CI |
|---|---|---|---|---|---|---|---|
| 2025-01-01 | 2023-07-01, 2024-01-01 | hgb_lr0.08_leaf20 | Satellite: dark vessels at transfer hubs | 8051 | 606 | 0.920 | 0.909, 0.931 |
| 2025-07-01 | 2023-07-01, 2024-01-01, 2024-07-01 | hgb_lr0.03_leaf60 | none | 7779 | 336 | 0.943 | 0.931, 0.954 |
| **Pooled** | | | | 15830 | 942 | **0.927** | 0.918, 0.936 |

Pooled figures use each vessel's rank within its own test window, because windows can select different models. Raw pooled AUC for comparison: 0.922.

Pooled PR AUC 0.524, top-decile lift 6.88. A vessel can appear in both windows; the interval resamples owner groups to allow for that.

### From score to decision

Cutoffs are chosen on out-of-fold training predictions only, then applied to the test windows. Youden maximises recall plus specificity. The cost cutoff assumes one missed vessel costs 100 false referrals; that ratio is my assumption, not an insurer's figure.

| Cutoff | Value | TP | FP | FN | TN | Precision | Recall | F1 | Share flagged |
|---|---|---|---|---|---|---|---|---|---|
| youden | per fold | 765 | 1556 | 177 | 13332 | 0.330 | 0.812 | 0.469 | 0.147 |
| cost | per fold | 855 | 3080 | 87 | 11808 | 0.217 | 0.908 | 0.351 | 0.249 |

Counts are pooled over the rolling test windows.

| Model | ROC AUC on the same test rows | PR AUC |
|---|---|---|
| Selected model | 0.927 | 0.524 |
| Depth-3 tree (readable rules) | 0.872 | 0.258 |
| Rule: share of port calls in watch-list countries | 0.729 | 0.150 |

If the rule comes close to the model, the model adds little beyond a screen an underwriter can run by hand.

Depth-3 tree, last window (values are class-balanced, so leaf scores rank vessels and are not probabilities):

```
|--- n_flags_3y <= 1.50
|   |--- n_russia_port_visits <= 0.50
|   |   |--- loitering_hours <= 384.83
|   |   |   |--- class: 0
|   |   |--- loitering_hours >  384.83
|   |   |   |--- class: 0
|   |--- n_russia_port_visits >  0.50
|   |   |--- n_port_countries <= 9.50
|   |   |   |--- class: 1
|   |   |--- n_port_countries >  9.50
|   |   |   |--- class: 0
|--- n_flags_3y >  1.50
|   |--- n_port_visits <= 57.50
|   |   |--- imo_number_era <= 9437022.00
|   |   |   |--- class: 1
|   |   |--- imo_number_era >  9437022.00
|   |   |   |--- class: 1
|   |--- n_port_visits >  57.50
|   |   |--- n_loitering <= 10.50
|   |   |   |--- class: 0
|   |   |--- n_loitering >  10.50
|   |   |   |--- class: 1
```

Highest variance inflation factors on training rows (above 10 means the coefficients overlap and should not be read one by one): n_watch_port_visits 866.6, n_russia_port_visits 474.2, n_iran_port_visits 402.9, company_fleet 230.6, company_detentions_other 222.5, encounters_hours 126.6.

### Leak check: does a feature's availability differ by outcome?

| Feature | Missing, positives | Missing, others | Zero, positives | Zero, others |
|---|---|---|---|---|
| days_since_identity_change | 0.363 | 0.847 | 0.000 | 0.000 |
| n_russia_port_visits | 0.000 | 0.000 | 0.399 | 0.834 |
| n_watch_port_visits | 0.000 | 0.000 | 0.379 | 0.801 |
| share_watch_port_visits | 0.000 | 0.000 | 0.379 | 0.801 |
| n_russia_port_visits_90d | 0.000 | 0.000 | 0.542 | 0.893 |
| share_watch_port_visits_90d | 0.000 | 0.000 | 0.533 | 0.870 |
| port_copresence_designated | 0.000 | 0.000 | 0.154 | 0.408 |
| flag_changes_12m | 0.000 | 0.002 | 0.708 | 0.937 |

A gap of 0.2 or more is flagged. A flagged feature that is also a top driver needs a reason in the real world (for example, designated vessels really do call at Russian ports more often) before the result can be trusted.

Flag and name history taken from: AIS presence frame.

Layer selection on training data (last window): all layers CV AUC 0.916.

Target AUC 0.8: **met** on the pooled held-out test. The lower confidence bound is also above the target.

India-linked vessels in the test set (an Indian port visit in the lookback year, or a linked India-based company): 1879 vessels, 108 positives, ROC AUC 0.953.

Precision in the 50 highest-scored test vessels: 0.760 (base rate 0.060). The proposal's precision test used a hand-picked 50-vessel set; this one uses the model's own top 50 on unseen future outcomes.

| Data layer removed | AUC without it | AUC it adds |
|---|---|---|
| AIS behaviour (GFW) | 0.912 | 0.031 |
| Encounters and loitering (GFW) | 0.935 | 0.008 |
| Other sanctions lists (OpenSanctions) | 0.943 | 0.000 |
| Identity history (GFW) | 0.934 | 0.009 |
| Ownership network | 0.945 | -0.002 |
| Company performance (PSC links) | 0.943 | -0.000 |
| Inspection and sanction history | 0.943 | 0.000 |
| Vessel facts (IMO number era) | 0.927 | 0.016 |
| Co-location with designated vessels | 0.945 | -0.002 |
| Satellite: dark vessels at transfer hubs | 0.945 | -0.002 |

A layer adding less than about 0.01 is not shown to help on this outcome.

Top drivers on the test set (AUC drop when shuffled): flag_at_t 0.116, imo_number_era 0.037, n_port_countries 0.018, loitering_hours 0.012, n_port_visits 0.010, share_watch_port_visits 0.008, port_stay_hours_median 0.007, days_since_identity_change 0.005.

GFW identity match rate in training rows: 1.000.

AIS vessel IDs seen before the cutoffs but missing from today's identity record: designated vessels 0.838, other vessels 0.636. Events are fetched for these IDs too, so a later change of MMSI does not hide earlier activity.

Vessels scored: 11,333 of 11,333 chosen, only those with a complete AIS event fetch (designated 1.000, others 1.000).

Excluded as not time-safe (today's registry snapshot): log_gt, log_dwt, age_years, owner_fleet_size, owner_peers_sanctioned, owner_peers_other_list.

Population: non-fishing vessels (GFW cargo, bunker, other non-fishing and insufficient-data classes; GFW has no tanker class) seen in AIS presence in the configured areas (arabian_sea_north, arabian_sea_south, bay_of_bengal, persian_gulf, red_sea_gulf_of_aden, malacca_singapore, baltic_gulf_of_finland, black_sea_east, east_med_greece, gibraltar_ceuta, gulf_of_guinea_lome, yellow_sea_shandong) on any sample day in the 12 months before each cutoff.

First-seen date check: 215 vessels have both a published designation date (from 2024-01-01) and a first-seen date; median lag 1 days; share within 30 days 0.35. First-seen dates used for undated vessels: no. The validation start date was moved from 2023 to 2024 after the 2023-based check failed; the change rests on label quality, not on model results.

Dropped for short history: log_gt, log_dwt, age_years, owner_fleet_size, owner_peers_sanctioned, owner_peers_other_list, sar_gaps_checked, sar_dark_detections, sar_any_dark.

## Port State Control detention

### Run validity: **VALID WITH CAUTIONS**

Self-audit on every run (hyperion/audit.py). Only a VALID or VALID WITH CAUTIONS result may be quoted, and cautions must be quoted with it.

- Caution: A6 the model's margin over the one-feature rule is 0.101 (95% interval -0.019 to 0.217), not shown to be above zero
- Caution: A1 source 'sar_sts' was removed: its availability differed by outcome in training rows

Label-shuffle test by window: mean 0.530 over 20 shuffles (range 0.426 to 0.614), noise width 0.053 with 31 positives. A leak shows as a mean well above 0.5.

Fetch timing: fetch time alone gives AUC 0.475 for the outcome. Scoring only vessels fetched on 2026-11-11, 2026-11-09, 2026-11-10 (994 rows, 31 positives): AUC 0.606 against 0.606 on all test rows.

| Source | Available, positives | Available, others | Removed |
|---|---|---|---|
| gaps | 1.000 | 1.000 | no |
| port_visits | 1.000 | 1.000 | no |
| encounters | 1.000 | 1.000 | no |
| loitering | 1.000 | 1.000 | no |
| sar | 0.660 | 0.664 | no |
| news | 0.021 | 0.018 | no |
| sar_sts | 0.234 | 0.175 | yes |

Margin over the one-feature rule (share of watch-list port calls): +0.101 AUC (95% interval -0.019 to +0.217).

Outcome: detention at a Tokyo MoU inspection, or within the horizon after the cutoff in cutoff mode (proxy for hull and machinery condition).

Test design: per inspection, forward in time: train on inspections before 2026-07-24, test on inspections from 2026-07-24. Train cutoff 2025-11-02, test cutoff 2026-07-24, horizon 0 days, event dates span 2019-01-02 to 2026-11-06.

Selected model: hgb_balanced_lr0.03_leaf20 (grouped CV AUC on training data 0.667).

| Measure | Held-out (forward) | Forward, owner groups held out of training |
|---|---|---|
| Vessels | 994 | 241 |
| Positives | 31 | 7 |
| Base rate | 0.031 | 0.029 |
| ROC AUC | 0.606 | 0.753 |
| 95% CI (owner-group bootstrap) | 0.493, 0.713 | 0.543, 0.930 |
| PR AUC | 0.083 | 0.110 |
| Top-decile lift | 1.62 | 2.87 |

### From score to decision

Cutoffs are chosen on out-of-fold training predictions only, then applied to the test windows. Youden maximises recall plus specificity. The cost cutoff assumes one missed vessel costs 100 false referrals; that ratio is my assumption, not an insurer's figure.

| Cutoff | Value | TP | FP | FN | TN | Precision | Recall | F1 | Share flagged |
|---|---|---|---|---|---|---|---|---|---|
| youden | 0.014 | 12 | 253 | 19 | 710 | 0.045 | 0.387 | 0.081 | 0.267 |
| cost | 0.001 | 27 | 836 | 4 | 127 | 0.031 | 0.871 | 0.060 | 0.868 |



| Model | ROC AUC on the same test rows | PR AUC |
|---|---|---|
| Selected model | 0.606 | 0.083 |
| Depth-3 tree (readable rules) | 0.611 | 0.047 |
| Rule: share of port calls in watch-list countries | 0.505 | 0.037 |

If the rule comes close to the model, the model adds little beyond a screen an underwriter can run by hand.

Depth-3 tree, last window (values are class-balanced, so leaf scores rank vessels and are not probabilities):

```
|--- imo_number_era <= 9623693.50
|   |--- log_dwt <= 12.08
|   |   |--- days_since_identity_change <= 4293.00
|   |   |   |--- class: 1
|   |   |--- days_since_identity_change >  4293.00
|   |   |   |--- class: 0
|   |--- log_dwt >  12.08
|   |   |--- imo_number_era <= 9430271.00
|   |   |   |--- class: 0
|   |   |--- imo_number_era >  9430271.00
|   |   |   |--- class: 0
|--- imo_number_era >  9623693.50
|   |--- log_gt <= 8.67
|   |   |--- class: 1
|   |--- log_gt >  8.67
|   |   |--- imo_number_era <= 9870302.50
|   |   |   |--- class: 0
|   |   |--- imo_number_era >  9870302.50
|   |   |   |--- class: 0
```

Highest variance inflation factors on training rows (above 10 means the coefficients overlap and should not be read one by one): sar_any_dark 384.3, sar_dark_detections 382.6, n_flags_3y 9.9, n_names_3y 9.3, detentions_3y 6.6, prior_detentions 6.0.

### Leak check: does a feature's availability differ by outcome?

No feature shows a gap of 0.2 or more in missing or zero values between outcomes.

Layer selection on training data (last window): all layers CV AUC 0.549; drop AIS behaviour (GFW) CV AUC 0.575; drop Company performance (PSC links) CV AUC 0.601.

Target AUC 0.8: **not met** on the held-out test.

India-linked vessels in the test set (an Indian port visit in the lookback year, or a linked India-based company): 290 vessels, 8 positives, ROC AUC 0.625.

Precision in the 50 highest-scored test vessels: 0.080 (base rate 0.031). The proposal's precision test used a hand-picked 50-vessel set; this one uses the model's own top 50 on unseen future outcomes.

Baseline using only age and size: ROC AUC 0.597.

| Data layer removed | AUC without it | AUC it adds |
|---|---|---|
| Encounters and loitering (GFW) | 0.603 | 0.003 |
| Other sanctions lists (OpenSanctions) | 0.606 | 0.000 |
| Satellite SAR (GFW) | 0.617 | -0.011 |
| Identity history (GFW) | 0.557 | 0.048 |
| Ownership network | 0.629 | -0.023 |
| Inspection and sanction history | 0.640 | -0.034 |
| Vessel facts (IMO number era) | 0.591 | 0.015 |

A layer adding less than about 0.01 is not shown to help on this outcome.

Top drivers on the test set (AUC drop when shuffled): flag_at_t 0.074, n_loitering 0.026, log_gt 0.013, prior_detentions 0.004, n_flags_3y 0.002, sar_gaps_checked 0.001, sar_dark_detections 0.000, sar_any_dark 0.000.

GFW identity match rate in training rows: 1.000.

Vessels scored: 2,993 of 3,000 chosen, only those with a complete AIS event fetch (designated 1.000, others 0.998).

Inspections: 20,469. Detentions in the inspection window: 1,915, of which 468 fall on a recorded inspection date. A low share means the link date is not the inspection date and this design needs review.

## Detention within 6 months, AIS fleet (v1.3)

### Run validity: **VALID WITH CAUTIONS**

Self-audit on every run (hyperion/audit.py). Only a VALID or VALID WITH CAUTIONS result may be quoted, and cautions must be quoted with it.

- Caution: A1 source 'sar' was removed: its availability differed by outcome in training rows

Label-shuffle test by window: mean 0.510 over 20 shuffles (range 0.437 to 0.597), noise width 0.027 with 115 positives; mean 0.520 over 20 shuffles (range 0.413 to 0.591), noise width 0.029 with 103 positives. A leak shows as a mean well above 0.5.

Fetch timing: fetch time alone gives AUC 0.419 for the outcome. Scoring only vessels fetched on 2026-11-11, 2026-11-10, 2026-11-09 (5,967 rows, 115 positives): AUC 0.775 against 0.775 on all test rows.

Fetch timing: fetch time alone gives AUC 0.465 for the outcome. Scoring only vessels fetched on 2026-11-11, 2026-11-10 (5,327 rows, 98 positives): AUC 0.794 against 0.793 on all test rows.

| Source | Available, positives | Available, others | Removed |
|---|---|---|---|
| gaps | 1.000 | 1.000 | no |
| port_visits | 1.000 | 1.000 | no |
| encounters | 1.000 | 1.000 | no |
| loitering | 1.000 | 1.000 | no |
| sar | 0.453 | 0.346 | yes |
| news | 0.034 | 0.010 | no |
| presence | 1.000 | 1.000 | no |
| sar_sts | 0.868 | 0.891 | no |

Margin over the one-feature rule (share of watch-list port calls): +0.167 AUC (95% interval +0.131 to +0.204).

Lock-box kept closed (only 15 positives among 1,562 lock-box vessels, below the pre-registered 30); it can still be opened for a first look.

Outcome: any Tokyo MoU detention dated within 180 days after the cutoff, for vessels in the AIS frame (proxy for hull and machinery condition; only vessels calling at Tokyo MoU ports can be detained under this label).

Test design: rolling forward in time over half-year cutoffs (primary result: pooled folds). Train cutoff 2023-07-01, test cutoff 2025-01-01, horizon 180 days, event dates span 2019-01-02 to 2026-11-06.

Selected model: hgb_lr0.03_leaf60 (grouped CV AUC on training data 0.786).

| Measure | Held-out (forward) | Forward, owner groups held out of training |
|---|---|---|
| Vessels | 6066 | 1728 |
| Positives | 103 | 30 |
| Base rate | 0.017 | 0.017 |
| ROC AUC | 0.793 | 0.805 |
| 95% CI (owner-group bootstrap) | 0.748, 0.834 | 0.740, 0.863 |
| PR AUC | 0.084 | 0.065 |
| Top-decile lift | 4.08 | 4.02 |

**Primary result: all rolling test windows pooled.** The table above is the last window only.

| Test window | Trained on cutoffs | Model | Layers dropped in training | Vessels | Positives | ROC AUC | 95% CI |
|---|---|---|---|---|---|---|---|
| 2025-01-01 | 2023-07-01, 2024-01-01, 2024-07-01 | hgb_lr0.03_leaf60 | none | 5992 | 115 | 0.775 | 0.733, 0.821 |
| 2025-07-01 | 2023-07-01, 2024-01-01, 2024-07-01, 2025-01-01 | hgb_lr0.03_leaf60 | none | 6066 | 103 | 0.793 | 0.748, 0.834 |
| **Pooled** | | | | 12058 | 218 | **0.784** | 0.753, 0.815 |

Pooled figures use each vessel's rank within its own test window, because windows can select different models. Raw pooled AUC for comparison: 0.774.

Pooled PR AUC 0.107, top-decile lift 4.41. A vessel can appear in both windows; the interval resamples owner groups to allow for that.

### From score to decision

Cutoffs are chosen on out-of-fold training predictions only, then applied to the test windows. Youden maximises recall plus specificity. The cost cutoff assumes one missed vessel costs 100 false referrals; that ratio is my assumption, not an insurer's figure.

| Cutoff | Value | TP | FP | FN | TN | Precision | Recall | F1 | Share flagged |
|---|---|---|---|---|---|---|---|---|---|
| youden | per fold | 142 | 2855 | 76 | 8985 | 0.047 | 0.651 | 0.088 | 0.249 |
| cost | per fold | 173 | 4855 | 45 | 6985 | 0.034 | 0.794 | 0.066 | 0.417 |

Counts are pooled over the rolling test windows.

| Model | ROC AUC on the same test rows | PR AUC |
|---|---|---|
| Selected model | 0.784 | 0.107 |
| Depth-3 tree (readable rules) | 0.691 | 0.060 |
| Rule: share of port calls in watch-list countries | 0.617 | 0.025 |

If the rule comes close to the model, the model adds little beyond a screen an underwriter can run by hand.

Depth-3 tree, last window (values are class-balanced, so leaf scores rank vessels and are not probabilities):

```
|--- prior_detentions <= 0.50
|   |--- n_port_countries <= 1.50
|   |   |--- log_gt <= 10.30
|   |   |   |--- class: 0
|   |   |--- log_gt >  10.30
|   |   |   |--- class: 0
|   |--- n_port_countries >  1.50
|   |   |--- imo_number_era <= 9530488.50
|   |   |   |--- class: 1
|   |   |--- imo_number_era >  9530488.50
|   |   |   |--- class: 0
|--- prior_detentions >  0.50
|   |--- days_since_last_detention <= 588.50
|   |   |--- port_stay_hours_median <= 117.78
|   |   |   |--- class: 1
|   |   |--- port_stay_hours_median >  117.78
|   |   |   |--- class: 0
|   |--- days_since_last_detention >  588.50
|   |   |--- loitering_hours <= 13.97
|   |   |   |--- class: 0
|   |   |--- loitering_hours >  13.97
|   |   |   |--- class: 1
```

Highest variance inflation factors on training rows (above 10 means the coefficients overlap and should not be read one by one): n_watch_port_visits 479.0, n_russia_port_visits 322.3, company_fleet 228.6, company_detentions_other 225.2, owner_peers_sanctioned 196.1, owner_peers_other_list 195.9.

### Leak check: does a feature's availability differ by outcome?

| Feature | Missing, positives | Missing, others | Zero, positives | Zero, others |
|---|---|---|---|---|
| prior_detentions | 0.000 | 0.000 | 0.619 | 0.906 |
| days_since_last_detention | 0.619 | 0.906 | 0.000 | 0.000 |
| detentions_3y | 0.000 | 0.000 | 0.671 | 0.936 |
| n_russia_port_visits | 0.000 | 0.000 | 0.612 | 0.848 |
| company_fleet | 0.694 | 0.915 | 0.000 | 0.000 |
| company_detentions_other | 0.694 | 0.915 | 0.008 | 0.000 |
| n_watch_port_visits | 0.000 | 0.000 | 0.598 | 0.813 |
| share_watch_port_visits | 0.000 | 0.000 | 0.598 | 0.813 |
| company_detention_rate | 0.702 | 0.915 | 0.000 | 0.000 |

A gap of 0.2 or more is flagged. A flagged feature that is also a top driver needs a reason in the real world (for example, designated vessels really do call at Russian ports more often) before the result can be trusted.

Flag and name history taken from: AIS presence frame.

Layer selection on training data (last window): all layers CV AUC 0.779.

Target AUC 0.8: **not met** on the pooled held-out test.

India-linked vessels in the test set (an Indian port visit in the lookback year, or a linked India-based company): 1471 vessels, 26 positives, ROC AUC 0.741.

Precision in the 50 highest-scored test vessels: 0.180 (base rate 0.018). The proposal's precision test used a hand-picked 50-vessel set; this one uses the model's own top 50 on unseen future outcomes.

Baseline using only age and size: ROC AUC 0.563.

| Data layer removed | AUC without it | AUC it adds |
|---|---|---|
| AIS behaviour (GFW) | 0.779 | 0.014 |
| Encounters and loitering (GFW) | 0.793 | 0.000 |
| Other sanctions lists (OpenSanctions) | 0.793 | 0.000 |
| Identity history (GFW) | 0.771 | 0.023 |
| Ownership network | 0.789 | 0.004 |
| Company performance (PSC links) | 0.791 | 0.002 |
| Inspection and sanction history | 0.778 | 0.015 |
| Vessel facts (IMO number era) | 0.786 | 0.007 |
| Satellite: dark vessels at transfer hubs | 0.789 | 0.004 |

A layer adding less than about 0.01 is not shown to help on this outcome.

Top drivers on the test set (AUC drop when shuffled): flag_at_t 0.162, imo_number_era 0.042, days_since_last_detention 0.029, log_gt 0.012, port_stay_hours_median 0.009, n_port_visits 0.008, n_port_countries 0.006, n_russia_port_visits 0.003.

GFW identity match rate in training rows: 1.000.

Vessels scored: 10,276 of 10,276 chosen, only those with a complete AIS event fetch (designated 1.000, others 1.000).

Population: non-fishing vessels (GFW cargo, bunker, other non-fishing and insufficient-data classes; GFW has no tanker class) seen in AIS presence in the configured areas (arabian_sea_north, arabian_sea_south, bay_of_bengal, persian_gulf, red_sea_gulf_of_aden, malacca_singapore, baltic_gulf_of_finland, black_sea_east, east_med_greece, gibraltar_ceuta, gulf_of_guinea_lome, yellow_sea_shandong) on any sample day in the 12 months before each cutoff.

Dropped for short history: sar_gaps_checked, sar_dark_detections, sar_any_dark.

## Layer coverage in training rows

| Model | AIS identity matched | SAR gaps checked | News fetched |
|---|---|---|---|
| sanctions | 1.000 | 0.281 | 0.008 |
| detention | 1.000 | 0.664 | 0.019 |
| detention_ais | 1.000 | 0.348 | 0.010 |

## Vessel to company links

Company sanction records parsed: 27,038.

| Dataset | Role | Used as feature | Links | Vessels | Share dated | First date | Last date |
|---|---|---|---|---|---|---|---|
| tokyo_mou_psc | Company | yes | 23446 | 20469 | 1.00 | 2025-11-02 | 2026-11-02 |
| tokyo_mou_psc | Classification society | yes | 21409 | 20371 | 1.00 | 2025-11-02 | 2026-11-02 |
| tokyo_mou_detention | Related Recognised Organization | yes | 9222 | 5579 | 1.00 | 2019-01-02 | 2026-11-06 |
| tokyo_mou_detention | Company | yes | 6977 | 5568 | 1.00 | 2019-01-02 | 2026-11-06 |
| tokyo_mou_detention | Classification society | yes | 6349 | 5643 | 1.00 | 2019-01-02 | 2026-11-06 |
| maritime | Commercial ship manager | no | 746 | 746 | 0.98 | 1970-01-01 | 2025-06-15 |
| maritime | Shipowner | no | 746 | 746 | 0.98 | 1970-01-01 | 2025-06-15 |
| maritime | Property in the interest of | no | 650 | 644 | 0.00 | None | None |
| maritime | Ship Safety Management Manager | no | 623 | 623 | 1.00 | 1998-11-16 | 2025-02-28 |
| maritime | Owned or Controlled By | no | 551 | 534 | 0.00 | None | None |
| maritime | Registered vessel (operated or managed) | no | 145 | 140 | 0.11 | 2006-07 | 2013-01 |
| maritime | Owner | no | 132 | 111 | 0.27 | 2007-06 | 2022-04 |
| maritime | P&I Club | no | 36 | 36 | 0.00 | None | None |
| maritime | Registered owner | no | 24 | 23 | 0.38 | 2009-01-06 | 2023-02 |
| maritime | Crew member | no | 19 | 7 | 0.00 | None | None |
| maritime | Extensively involved in the operation of the vessel | no | 18 | 6 | 0.00 | None | None |
| maritime | Operator | no | 18 | 18 | 0.06 | 2013-01 | 2013-01 |
| maritime | nan | no | 18 | 18 | 0.00 | None | None |
| maritime | Former owner | no | 16 | 15 | 0.12 | 2011-03 | 2013-12 |
| maritime | Owner and operator | no | 15 | 15 | 0.13 | 2004-06 | 2009-04 |
| maritime | Owner and manager | no | 13 | 11 | 0.46 | 2017-07-05 | 2019-10 |
| maritime | Former registered owner | no | 12 | 12 | 0.17 | 2006-10-15 | 2008-10-24 |
| maritime | ISM manager and operator | no | 12 | 12 | 0.33 | 2014-09-10 | 2014-10 |
| maritime | Ship manager | no | 12 | 12 | 0.00 | None | None |
| maritime | Manager | no | 11 | 10 | 0.18 | 2011-06 | 2023-02 |

Only links from the inspection datasets, dated in or after 1990 and before a cutoff, are used at that cutoff. Links in the sanctions collection are excluded because they exist mostly for vessels later investigated or designated. Full table in link_profile.csv.

## Event date sources

| Kind | Date source | Count |
|---|---|---|
| detention | bsmou_line_date | 599 |
| detention | bsmou_list_month | 413 |
| detention | startDate | 8043 |
| other_list_sanction | date | 66 |
| other_list_sanction | first_seen | 2108 |
| other_list_sanction | listingDate | 109 |
| other_list_sanction | startDate | 604 |
| sanction | eu_date_of_application | 671 |
| sanction | ofac_recent_action | 1141 |
| sanction | uk_date_designated | 682 |

## Limits that apply to every result above

- Proxies only. Detention and designation are not insured losses, and no insurer exposure or claim data is used.
- Detention population: vessels inspected under the Tokyo MoU in the source's latest year, which conditions on survival to that year. Sanctions population: as stated in its section.
- GFW gaps and port visits are algorithmic estimates labelled apparent by GFW, and AIS coverage varies by region.
- Owner names are matched as text without entity resolution.
- SAR dark detections near a gap are consistent with dark activity but do not identify the vessel; radar coverage is mostly coastal.
- News matching uses the IMO number and distinctive names only, so it misses coverage and can include unrelated articles.
- OpenSanctions and GFW data are licensed for non-commercial use. A commercial product needs licences.
- Scores rank vessels within this population. They are not probabilities of loss and not underwriting advice.
