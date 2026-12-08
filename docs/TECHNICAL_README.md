# HYPERION real-data MVP v1.5: vessel file, pipeline, models, API and demo

## What changed in v1.5 (9 Dec 2026)

- The vessel file now follows the order underwriters asked for in the H&M survey (n = 8): **1. verified history** (detentions, designations, flag and name changes, port calls in sanctioned jurisdictions, AIS gaps, transfer-area loitering, each with its source), **2. plain-word reasons**, **3. scores** with a referral band (Refer = top 15% of the scored fleet, close to the 14.7% flagged by the run 22 Youden cutoff; Review = next 15%; Standard).
- The file shows the two models that pass the audit: sanctions designation in 12 months (run 22 pooled AUC 0.927) and detention in 6 months (0.784). The per-inspection detention model (about 0.61) is parked and hidden.
- `tools/time_lookup.py` times live builds against the 60-second target; `tools/sample_reports.py` builds PDF files for a pilot sample.
- New module `hyperion/vessel_story.py`. No model, label or audit code changed, so run 22 results and the sealed lock-boxes are unaffected.

After run 22 outputs exist:  `streamlit run app/demo.py`, then `python tools/time_lookup.py --n 10`.


This package trains two vessel risk models on real public records and serves them through an MMSI or IMO lookup. Each lookup returns both scores with an evidence trail, a map, radar checks, news and weather, and a downloadable PDF vessel file. Nothing in it is synthetic except the fixtures in `tests/`, which only check that the code runs.

## What the models predict

| Model | Outcome (label) | Why it matters for marine underwriting |
|---|---|---|
| Sanctions exposure | The vessel's first designation on a published sanctions list falls within 12 months after the cutoff (tankers) | War-risk, P&I and BMIP cover exposure |
| Detention risk | At least one Tokyo MoU detention within 180 days after the cutoff (all ship types) | Hull and machinery condition |

Both are proxies. Neither is an insured loss. No insurer exposure or claims data is used.

## Data layers and joins

All layers are joined on IMO number. GFW identity records link each IMO to its MMSIs and GFW vessel IDs, and those IDs pull the AIS and radar events. Every feature at cutoff T uses only data dated before T.

| Layer | Source | Features | Terms |
|---|---|---|---|
| Identity and vessel facts | OpenSanctions export of Tokyo MoU inspected vessels; GFW identity | Age, tonnage, flag, flag and name changes in 3 years | CC BY-NC 4.0; GFW non-commercial |
| Inspections | Tokyo MoU detention list via OpenSanctions | Detention label, prior detentions | CC BY-NC 4.0 |
| Sanctions | OpenSanctions maritime collection | Designation label, prior designation | CC BY-NC 4.0 |
| Ownership network | GFW registry owners valid at T; OpenSanctions company links dated before T | Owner fleet size, owner peers already sanctioned, linked-company peers sanctioned | as above |
| AIS behaviour | GFW AIS-off (gap) and port-visit events | Gap counts and hours, likely-intentional gaps, satellite reception before gaps, port countries, visits to sanctioned-jurisdiction ports, Indian port visits | GFW non-commercial |
| Satellite radar (downstream) | GFW Sentinel-1 SAR vessel detections | Radar detections not matched to any AIS track, in a box around the vessel's longest gaps, over the gap dates | GFW non-commercial |
| News (OSINT) | GDELT DOC 2.0 API | Mentions and adverse-term mentions in the lookback year | GDELT terms |
| Weather | ERA5 via Open-Meteo | Wind at the longest recent gaps, shown in the vessel file only, not a model input (free call limits) | Open-Meteo non-commercial |

The satellite layer applies analytics to free satellite data, in line with the IIMA Ventures Spacetech Playbook's downstream guidance (pg 43 to 44). It uses no imagery below 30 cm resolution and builds no upstream capability.

## Model and evaluation

- Candidates: two logistic regressions with different regularisation strengths (baseline) and four histogram gradient boosting settings (non-linear). Selection uses 5-fold cross-validation on the training period only, grouped by owner.
- Test: forward in time (later cutoff, later outcomes), plus a second forward test on owner groups removed from training.
- Reported: ROC AUC with an owner-group bootstrap 95% interval, PR AUC, top-decile lift, precision in the top 50, the India-calling subgroup, calibration, permutation importance, a drop-one-layer table showing what each source adds, and an age-and-size-only baseline.
- Labels are never reshaped to reach the 0.80 target. The report states whether it was met.
- OpenSanctions "first seen" dates are excluded as event dates, and undated company links are dropped, to stop present-day knowledge leaking into the past.

## Proposal O3 requirements and status

| Proposal requirement (30 Jul 2026) | Status in this package |
|---|---|
| Accepts a vessel MMSI | Yes, MMSI or IMO |
| Risk score with evidence trail | Two scores, top drivers against population medians, dated evidence, radar checks, news, data gaps |
| Within 60 seconds | Live lookup makes about 10 to 15 API calls; the time is printed on each file |
| AIS, sanctions and OSINT layers | Yes, plus ownership network, inspections and satellite radar |
| FastAPI backend, Streamlit dashboard, map, PDF report | Yes (`api/main.py`, `app/demo.py`, map in both, PDF via `/vessel/report.pdf`) |
| Publicly accessible endpoint | Deployment files included; needs your hosting account |
| Precision above 0.75 on 50 vessels | Replaced by held-out AUC target 0.80 on real outcomes; precision in the top 50 is still reported |

## Run it (Python 3.11 or newer)

```
pip install -r requirements.txt
export GFW_API_TOKEN=your_token         (Windows PowerShell: $env:GFW_API_TOKEN="your_token")
python run_all.py                       full run: download, AIS, radar, news, features, models, report
streamlit run app/demo.py               demo dashboard
uvicorn api.main:app --port 8000        API: /vessel?mmsi=..., /vessel/report.pdf?mmsi=...
```

The full run makes roughly 10 GFW calls per vessel (identity, two event types, up to two radar checks per year) and one GDELT call per vessel, spaced 5.5 seconds apart. With the default 6,000 vessels, plan for an overnight run. Everything is cached in `data/gfw_cache`, so a stopped run resumes. For a quicker first pass, set `max_vessels = 1500` in `config.toml`. All label-positive vessels are always kept.

Outputs in `outputs/`: `REPORT.md` (read this first), `metrics.json`, `scores.csv`, fitted models, feature tables, and the files the live lookup needs.

## Deploy a public endpoint

The app needs the `outputs/` folder from a real run and the `GFW_API_TOKEN` secret. The data cache is not needed.

- Streamlit Community Cloud: push the folder, including `outputs/`, to a private GitHub repository, create an app pointing to `app/demo.py`, and add `GFW_API_TOKEN` under Secrets.
- Railway or Render: the `Procfile` starts the API; the `Dockerfile` runs the API on port 8000 and the dashboard on port 8501.

Keep the deployment private or access-controlled while the data licences are non-commercial.

## Known limits

- Proxies only. Detention and designation are not insured losses, so the scores cannot support pricing or claims-ratio statements. Insurer claims data remains the missing layer.
- The population is vessels inspected in the Tokyo MoU's latest year, which favours vessels that survived to that year. Indian Ocean MoU data has no bulk download. Paris MoU bulk data needs an application.
- Radar coverage is mostly coastal, and a dark detection near a gap does not identify the vessel.
- News matching uses the IMO number and distinctive names only.
- Owner names are matched as text without entity resolution.
- Incident history (IMO GISIS) is not included because it has no bulk download.
- The licences used are non-commercial. A paid pilot needs commercial licences or licensed alternatives.

## Pipeline test

`python tests/make_fixtures.py <folder>` then `python run_all.py --root <folder> --offline --skip-gfw`, then `HYPERION_ROOT=<folder> HYPERION_OFFLINE=1 uvicorn api.main:app`. Fixture metrics are meaningless and must not be quoted.
