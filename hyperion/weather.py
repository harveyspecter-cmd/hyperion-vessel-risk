"""Weather context for the live vessel file.

ERA5 reanalysis via the free Open-Meteo archive API: maximum 10 m wind speed on
the day each recent AIS gap began, at the gap's switch-off position. It helps
a reviewer judge whether a gap coincided with heavy weather. It is shown in the
vessel file only and is not a model input, because fetching it for every gap of
every training vessel would exceed the free daily call limit.
"""
from __future__ import annotations

import requests

API = "https://archive-api.open-meteo.com/v1/archive"


def gap_wind(gaps, limit=3, timeout=20):
    out = []
    ranked = sorted(gaps, key=lambda g: -((g.get("gap") or {}).get("duration_hours") or 0))[:limit]
    for g in ranked:
        pos = (g.get("gap") or {}).get("off_position") or g.get("position") or {}
        if pos.get("lat") is None or not g.get("start"):
            continue
        d = str(g["start"])[:10]
        rec = {"gap_start": d, "lat": pos["lat"], "lon": pos["lon"],
               "hours": (g.get("gap") or {}).get("duration_hours"), "wind_max_ms": None}
        try:
            r = requests.get(API, params={"latitude": pos["lat"], "longitude": pos["lon"], "start_date": d,
                                          "end_date": d, "daily": "wind_speed_10m_max", "wind_speed_unit": "ms"},
                             timeout=timeout)
            r.raise_for_status()
            rec["wind_max_ms"] = (r.json().get("daily", {}).get("wind_speed_10m_max") or [None])[0]
        except Exception:
            pass
        out.append(rec)
    return out
