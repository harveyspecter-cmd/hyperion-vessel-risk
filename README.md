# HYPERION: vessel risk file for Indian marine underwriters

Author: Sushant Gaurav, BPGP 2025-27, IIM Ahmedabad. Project course with IIMA Ventures (CIIE), Imagining the Future.

HYPERION turns public AIS, sanctions and port state control records into a one-page vessel file for hull and war underwriters: verified history first, plain reasons second, a tested risk ranking last.

## Results

| Model | Test | ROC AUC (95% CI) |
| --- | --- | --- |
| Sanctions designation, 12 months | Sealed lock-box, pre-registered grade GOOD (35 positives) | 0.951 (0.915 to 0.980) |
| Sanctions designation | Forward test, UK, EU and US labels (942 positives) | 0.927 (0.918 to 0.936) |
| Detention within 6 months | Forward test (218 positives) | 0.784 (0.753 to 0.815) |

The app combines both models into a **HYPERION Vessel Score** (0 to 100: 60% sanctions percentile, 40% detention percentile; the weights are a design choice and the composite is not separately validated) and an underwriting action: Refer (85 and above), Review (70 to 84, or any critical screening check) or Standard.

Labels are public proxies (designation, detention), not insured losses. Scores rank vessels; they are not probabilities of loss or underwriting advice.

## Contents

| Path | What it is |
| --- | --- |
| `docs/HYPERION_Project_Report.pdf` | Full project report |
| `docs/submission/HYPERION_Project_Report_Sushant_Gaurav.pdf` | Project Report as submitted to the Program Office (18 Dec 2026) |
| `docs/submission/HYPERION_Two_Page_Abstract_Sushant_Gaurav.pdf` (.docx) | Two-Page Abstract |
| `docs/submission/HYPERION_Project_Meeting_Record_Sushant_Gaurav.pdf` (.docx) | Project Meeting Record |
| `docs/submission/HYPERION_Undertaking_Sushant_Gaurav.pdf` (.docx) | Undertaking |
| `docs/submission/HYPERION_Project_Work_and_Hours.xlsx` | Project work log and hours against the 90-hour plan |
| `docs/submission/Landscaping_Project_HYPERION_Sushant_Gaurav_BPGPE202500261.xlsx` | Final landscaping workbook (8 sheets, 64 sources): sector map, buildable gaps, market sizing, validation plan, proposal corrections; the version the report cites |
| `docs/submission/Hyperion_Landscaping_BPGP2026_v6.xlsx` | Workshop 1 landscaping workbook (3 tabs in the course prompts format, 51 sources, 7 Oct 2026) |
| `docs/HYPERION_CIIE_Defence_Deck.pptx` | Workshop 3 defence deck with speaker notes |
| `docs/HYPERION_One_Page_Summary.pdf` | One-page summary |
| `docs/MODEL_DEVELOPMENT_HISTORY.md` | How the models were developed, including failed runs |
| `docs/TECHNICAL_README.md` | Pipeline, data layers, evaluation and deployment detail |
| `docs/survey/HM_Underwriter_Survey.gs` | Google Apps Script that builds the underwriter survey form (no responses) |
| `run_all.py`, `fetch_open_data.py`, `hyperion/` | Data pipeline, features, models, self-audit |
| `app/demo.py`, `api/main.py` | Streamlit dashboard and FastAPI service |
| `tools/` | Timing against the 60-second target; pilot sample reports |
| `config.toml` | Settings and pre-registered test grades |

## Run

```
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt
export GFW_API_TOKEN=your_token
python run_all.py --skip-news          # builds outputs/ (models, scores, report)
streamlit run app/demo.py              # dashboard at http://localhost:8501
uvicorn api.main:app --port 8000       # API: /vessel?imo=..., /vessel/report.pdf?imo=...
```

`outputs/` holds only the run 22 files the app needs (models, scores, metrics, event and link tables); training feature tables and the data cache are not stored here. scikit-learn is pinned to 1.9.1, the version the models were trained with.

## Data licences

Global Fishing Watch and OpenSanctions data are licensed for non-commercial use. This repository is academic research work; a commercial product needs commercial licences.

## Licence

Copyright (c) 2026 Sushant Gaurav (BPGP 2025-27, IIMA). All rights reserved. The code is publicly visible for academic review and for reproducing the reported results only; see [LICENSE](LICENSE). Third-party data keep their own licences.
