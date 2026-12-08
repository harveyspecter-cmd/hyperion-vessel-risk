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


# Screening checks, shown as OK / Warning / Critical in the style used by commercial vessel screening tools.
# Thresholds are display rules chosen for readability, not calibrated model outputs.
def _n(x):
    v = _num(x)
    return 0.0 if v is None else v


def checks(features: dict, evidence: list) -> list[dict]:
    f = features or {}
    ev = evidence or []
    det = [e for e in ev if e.get("kind") == "detention"]
    san = [e for e in ev if e.get("kind") == "sanction"]
    oth = [e for e in ev if e.get("kind") == "other_list_sanction"]

    def row(name, status, detail, source):
        return {"check": name, "status": status, "detail": detail, "source": source}

    out = []
    out.append(row("Sanctions lists (UK, EU, US)", "Critical" if san else "OK",
                   f"Designated {san[-1]['date']}" if san else "No designation on record", "UK, EU DMA, OFAC"))
    out.append(row("Other sanctions lists", "Warning" if oth else "OK",
                   f"{len(oth)} listing(s)" if oth else "No listing on record", "OpenSanctions"))
    w = _n(f.get("n_watch_port_visits"))
    out.append(row("Calls at sanctioned or high-risk ports", "Critical" if w >= 5 else "Warning" if w > 0 else "OK",
                   f"{int(w)} in 12 months" + (f", {int(_n(f.get('n_russia_port_visits')))} Russian" if _n(f.get('n_russia_port_visits')) else ""),
                   "GFW port visits"))
    d = len(det)
    out.append(row("Port state detentions", "Critical" if d >= 2 else "Warning" if d == 1 else "OK",
                   f"{d} on record" + (f", latest {det[-1]['date']}" if det else ""), "Tokyo MoU, Black Sea MoU"))
    fl = _n(f.get("n_flags_3y"))
    out.append(row("Flag and identity changes", "Critical" if fl >= 3 else "Warning" if fl == 2 else "OK",
                   f"{int(fl)} flag(s), {int(_n(f.get('n_names_3y')))} name(s) in 3 years", "GFW AIS identity"))
    g = _n(f.get("n_gaps_24h"))
    out.append(row("AIS transmission gaps", "Critical" if g >= 3 else "Warning" if g >= 1 else "OK",
                   f"{int(g)} gap(s) over 24 h; longest {_fmt(_num(f.get('gap_hours_max')), ' h')}", "GFW gap events"))
    s = _n(f.get("sts_loitering_hours"))
    out.append(row("Loitering in transfer areas", "Critical" if s >= 48 else "Warning" if s > 0 else "OK",
                   f"{_fmt(s, ' h')} in 12 months", "GFW loitering events"))
    o = _n(f.get("owner_peers_sanctioned"))
    out.append(row("Owner network", "Warning" if o > 0 else "OK",
                   f"{int(o)} sanctioned vessel(s) under the same owner" if o else "No sanctioned peer found", "GFW registry, sanctions lists"))
    return out


# HYPERION Vessel Score: one 0 to 100 number that combines the two tested models.
# Each model's percentile in the scored fleet is weighted (sanctions 60%, detention 40%). The component models are
# tested on held-out data; the weights are a design choice and the composite itself has not been separately validated.
SCORE_WEIGHTS = {"sanctions": 0.6, "detention_ais": 0.4}


def vessel_score(scores: dict):
    parts = {t: s["percentile"] for t, s in (scores or {}).items() if t in SCORE_WEIGHTS and "percentile" in s}
    if any(s.get("status") == "already designated" for s in (scores or {}).values()):
        return 100
    if not parts:
        return None
    w = sum(SCORE_WEIGHTS[t] for t in parts)
    return int(round(sum(SCORE_WEIGHTS[t] * p for t, p in parts.items()) / w))


# Risk profile: where the vessel sits in the scored fleet on six verified-behaviour dimensions (0 = lowest, 100 = highest).
PROFILE = {
    "Sanctioned-port calls": ["n_watch_port_visits"],
    "Identity changes": ["n_flags_3y", "n_names_3y"],
    "AIS dark periods": ["n_gaps_24h", "gap_hours_max"],
    "Loitering and transfers": ["loitering_hours", "n_encounters"],
    "Inspection record": ["detentions_3y", "prior_detentions"],
    "Owner network": ["owner_peers_sanctioned", "company_detentions_other"],
}


def risk_profile(features: dict, fleet) -> dict:
    """fleet: a DataFrame of scored vessels with the same feature columns."""
    out = {}
    for dim, cols in PROFILE.items():
        vals = []
        for c in cols:
            v = _num((features or {}).get(c))
            if v is None or c not in fleet:
                continue
            col = fleet[c].dropna()
            if len(col) == 0:
                continue
            vals.append(0.0 if v <= 0 else float((col < v).mean() * 100 + (col == v).mean() * 50))
        out[dim] = round(max(vals), 0) if vals else 0.0
    return out
