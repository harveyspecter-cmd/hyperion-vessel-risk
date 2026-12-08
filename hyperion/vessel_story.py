"""Vessel file content in the order underwriters asked for (H&M survey, Dec 2026, n = 8):
verified history first, then plain-word reasons, then the score.

Survey basis: past detentions, sanctioned-port calls and flag or ownership changes were rated
very useful or essential by 7 of 8 respondents; plain reasons were a trust condition for 7 of 8;
known sources and dates for 8 of 8.
"""
from __future__ import annotations

import math

from hyperion.labels import LABELS

# Display names for the shown models. The per-inspection detention model ("detention") is parked
# (held-out AUC about 0.61) and is not shown in the vessel file.
SHOWN_TASKS = {
    "sanctions": "Sanctions designation risk (12 months)",
    "detention_ais": "Detention risk (6 months, condition proxy)",
}

# Referral bands. "Refer" is the top 15% of the scored population, close to the share flagged by the
# Youden cutoff chosen on training data in run 22 (14.7% flagged, 81% of later-designated vessels caught,
# precision 0.33). "Review" is the next 15%. Bands rank vessels; they are not loss probabilities.
BANDS = [(85.0, "Refer", "Top 15% of scored vessels: refer to a senior underwriter or ask for a survey"),
         (70.0, "Review", "Next 15%: check the history items below before quoting"),
         (0.0, "Standard", "No elevated ranking; standard checks apply")]


def _num(x):
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) else v


def _fmt(v, unit=""):
    if v is None:
        return "no data"
    if float(v).is_integer():
        return f"{int(v)}{unit}"
    return f"{v:.2f}{unit}" if abs(v) < 10 else f"{v:.0f}{unit}"


def band(percentile):
    p = _num(percentile)
    if p is None:
        return None
    for lo, name, note in BANDS:
        if p >= lo:
            return {"band": name, "note": note}


def history(features: dict, evidence: list) -> list[dict]:
    """Verified, dated facts first. Each row: group, item, value, source."""
    f = {k: _num(v) if not isinstance(v, str) else v for k, v in (features or {}).items()}
    det = [e for e in evidence or [] if e.get("kind") == "detention"]
    san = [e for e in evidence or [] if e.get("kind") == "sanction"]
    oth = [e for e in evidence or [] if e.get("kind") == "other_list_sanction"]
    rows = [
        ("Inspections", "Detentions on record (all dates)", _fmt(len(det)), "Tokyo MoU, Black Sea MoU"),
        ("Inspections", "Most recent detention", det[-1]["date"] if det else "none on record", "Tokyo MoU, Black Sea MoU"),
        ("Inspections", "Detentions of the linked company's other vessels", _fmt(f.get("company_detentions_other")), "Tokyo MoU company links"),
        ("Sanctions", "Designations on UK, EU or US lists", _fmt(len(san)) if san else "none on record", "UK, EU DMA, OFAC"),
        ("Sanctions", "Listings on other sanctions lists", _fmt(len(oth)) if oth else "none on record", "OpenSanctions"),
        ("Sanctions", "Owner's other vessels already sanctioned", _fmt(f.get("owner_peers_sanctioned")), "GFW registry, sanctions lists"),
        ("Identity", "Flags used in the last 3 years", _fmt(f.get("n_flags_3y")), "GFW AIS identity"),
        ("Identity", "Names used in the last 3 years", _fmt(f.get("n_names_3y")), "GFW AIS identity"),
        ("Identity", "Flag changes in the last 12 months", _fmt(f.get("flag_changes_12m")), "GFW AIS identity"),
        ("Identity", "Current flag", f.get("flag_at_t") or "no data", "GFW AIS identity"),
        ("Port calls (12 months)", "Port calls in total", _fmt(f.get("n_port_visits")), "GFW port visits"),
        ("Port calls (12 months)", "Calls in sanctioned or high-risk jurisdictions", _fmt(f.get("n_watch_port_visits")), "GFW port visits"),
        ("Port calls (12 months)", "Of which Russian ports", _fmt(f.get("n_russia_port_visits")), "GFW port visits"),
        ("Port calls (12 months)", "Of which Iranian ports", _fmt(f.get("n_iran_port_visits")), "GFW port visits"),
        ("Behaviour (12 months)", "AIS gaps over 24 hours", _fmt(f.get("n_gaps_24h")), "GFW gap events (apparent)"),
        ("Behaviour (12 months)", "Longest AIS gap", _fmt(f.get("gap_hours_max"), " h"), "GFW gap events (apparent)"),
        ("Behaviour (12 months)", "Loitering in ship-to-ship transfer areas", _fmt(f.get("sts_loitering_hours"), " h"), "GFW loitering events"),
        ("Behaviour (12 months)", "Encounters with other vessels", _fmt(f.get("n_encounters")), "GFW encounter events"),
    ]
    return [{"group": g, "item": i, "value": v, "source": s} for g, i, v, s in rows]


def reasons(drivers: list[dict], max_n: int = 4) -> list[str]:
    """Plain-word sentences for the model signals where this vessel differs from the typical scored vessel."""
    out = []
    for d in drivers or []:
        f = d.get("feature")
        label = LABELS.get(f, f).lower()
        v, med = d.get("value"), _num(d.get("population_median"))
        if f == "flag_at_t":
            if v:
                out.append(f"Flag at scoring date is {v}; flag is the model's strongest single signal across the fleet.")
            continue
        vn = _num(v)
        if vn is None or med is None:
            continue
        if vn > med * 1.5 + 0.5:
            out.append(f"Higher than typical: {label} is {_fmt(vn)} against a typical {_fmt(med)}.")
        elif vn < med / 1.5 - 0.5:
            out.append(f"Lower than typical: {label} is {_fmt(vn)} against a typical {_fmt(med)}.")
        if len(out) >= max_n:
            break
    if not out:
        out.append("No signal differs strongly from the typical scored vessel.")
    return out
