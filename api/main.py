"""HYPERION vessel risk API.

Run from the project folder:  uvicorn api.main:app --host 0.0.0.0 --port 8000
  GET /health
  GET /vessel?mmsi=419000123      or  /vessel?imo=9432672
  GET /vessel/report.pdf?mmsi=...  downloadable vessel risk file
Set HYPERION_OFFLINE=1 to serve cached data only.
"""
import os
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hyperion import pdf  # noqa: E402
from hyperion.live import Scorer  # noqa: E402

app = FastAPI(title="HYPERION vessel risk API", version="0.2",
              description="Research demo. Scores are public-data proxies, not loss probabilities or underwriting advice.")
_scorer = None


def scorer():
    global _scorer
    if _scorer is None:
        _scorer = Scorer(Path(os.environ.get("HYPERION_ROOT", Path(__file__).resolve().parents[1])))
    return _scorer


def _lookup(imo, mmsi):
    if not imo and not mmsi:
        raise HTTPException(400, "Give imo or mmsi.")
    if imo and not (imo.isdigit() and len(imo) == 7):
        raise HTTPException(400, "IMO must be 7 digits.")
    if mmsi and not (mmsi.isdigit() and len(mmsi) == 9):
        raise HTTPException(400, "MMSI must be 9 digits.")
    return scorer().lookup(imo=imo, mmsi=mmsi, offline=os.environ.get("HYPERION_OFFLINE") == "1")


@app.get("/health")
def health():
    s = scorer()
    return {"status": "ok", "models": list(s.models),
            "heldout_auc": {t: (m.get("test_time_forward") or {}).get("roc_auc") for t, m in s.metrics.items()}}


@app.get("/vessel")
def vessel(imo: str | None = Query(None), mmsi: str | None = Query(None)):
    return _lookup(imo, mmsi)


@app.get("/vessel/report.pdf")
def vessel_pdf(imo: str | None = Query(None), mmsi: str | None = Query(None)):
    r = _lookup(imo, mmsi)
    if not r.get("found"):
        raise HTTPException(404, r["message"])
    return Response(pdf.render(r), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="hyperion_{r["imo"]}.pdf"'})
