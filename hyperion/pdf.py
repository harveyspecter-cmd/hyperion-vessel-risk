"""Vessel risk file as a PDF, from a live.Scorer.lookup() result."""
from __future__ import annotations

import io

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.lib import colors

from .labels import LABELS
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

TASKS = {"sanctions": "Sanctions designation risk (12 months)", "detention_ais": "Detention risk (6 months)",
         "detention": "Detention at inspection (parked)"}


def _map_png(positions):
    fig, ax = plt.subplots(figsize=(6.5, 3.4), dpi=150)
    for kind, color, marker in (("Port visit", "#2b6cb0", "o"), ("AIS gap start", "#c05621", "x")):
        pts = [p for p in positions if p["kind"] == kind]
        if pts:
            ax.scatter([p["lon"] for p in pts], [p["lat"] for p in pts], s=18, c=color, marker=marker, label=kind)
    ax.set_xlabel("Longitude"); ax.set_ylabel("Latitude"); ax.grid(alpha=0.3)
    ax.set_title("Positions in the last 12 months (no basemap)", fontsize=9)
    if positions:
        ax.legend(fontsize=7, loc="best")
    fig.tight_layout()
    buf = io.BytesIO(); fig.savefig(buf, format="png"); plt.close(fig); buf.seek(0)
    return buf


def _tbl(rows, widths=None):
    t = Table(rows, colWidths=widths, hAlign="LEFT")
    t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                           ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#a0aec0")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


def _v(x):
    if x is None:
        return "no data"
    return f"{x:.2f}" if isinstance(x, float) else str(x)


def render(r) -> bytes:
    ss = getSampleStyleSheet(); small = ss["BodyText"]; small.fontSize = 8; small.leading = 10
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=14 * mm)
    el = [Paragraph(f"HYPERION vessel risk file: {r.get('name') or ''} (IMO {r['imo']})", ss["Title"]),
          Paragraph(f"As of {r['as_of']}. MMSI {', '.join(r.get('mmsis') or []) or 'unknown'}. Flag {r.get('flag') or 'unknown'}. "
                    f"Generated in {r['seconds']} s.", small),
          Paragraph(r["caveat"], small), Spacer(1, 4 * mm)]
    # 1. Verified history first (survey: 7 of 8 rate past detentions, sanctioned-port calls and flag changes 4 or 5).
    el.append(Paragraph("1. Verified history", ss["Heading3"]))
    hist = r.get("history") or []
    el.append(_tbl([["Area", "Item", "This vessel", "Source"]] +
                   [[h["group"], Paragraph(h["item"], small), h["value"], Paragraph(h["source"], small)] for h in hist],
                   [32 * mm, 70 * mm, 28 * mm, 50 * mm]) if hist else Paragraph("No history could be assembled.", small))
    # 2. Plain-word reasons.
    el.append(Paragraph("2. Why the models rank this vessel where they do", ss["Heading3"]))
    for task, s in r["scores"].items():
        title = s.get("title") or TASKS.get(task, task)
        if "score" not in s:
            el.append(Paragraph(f"<b>{title}</b>: {s['status']}" + (f" ({s['first_designation']})" if s.get("first_designation") else ""), small))
            continue
        b = s.get("band") or {}
        el.append(Paragraph(f"<b>{title}</b>: <b>{b.get('band', '')}</b>. {b.get('note', '')}", small))
        for line in s.get("reasons") or []:
            el.append(Paragraph("&bull; " + line, small))
    # 3. Scores last.
    el.append(Paragraph("3. Scores", ss["Heading3"]))
    if r.get("vessel_score") is not None:
        el.append(Paragraph(f"<b>HYPERION Vessel Score: {r['vessel_score']} / 100</b> (weighted rank across both models: "
                            "sanctions 60%, detention 40%; the weights are a design choice).", small))
    rows = [["Model", "Band", "Percentile in scored fleet", "Held-out AUC"]]
    for task, s in r["scores"].items():
        if "score" in s:
            rows.append([Paragraph(s.get("title") or TASKS.get(task, task), small), (s.get("band") or {}).get("band", ""),
                         f"{s['percentile']:.0f}", _v(s.get("heldout_auc"))])
    el += [_tbl(rows, [70 * mm, 25 * mm, 45 * mm, 30 * mm]), Spacer(1, 2 * mm),
           Paragraph("Scores rank vessels against public proxies. They are not loss probabilities.", small)]
    for task, s in r["scores"].items():
        if s.get("drivers"):
            el.append(Paragraph(f"Model signals: {s.get('title') or TASKS.get(task, task)}", ss["Heading4"]))
            el.append(_tbl([["Signal", "This vessel", "Population median"]] +
                           [[LABELS.get(d["feature"], d["feature"]), _v(d["value"]), "" if d["population_median"] is None else _v(d["population_median"])] for d in s["drivers"]],
                           [70 * mm, 40 * mm, 40 * mm]))
    el += [Spacer(1, 3 * mm), Image(_map_png(r["positions"]), width=170 * mm, height=89 * mm)]
    el.append(Paragraph("4. Supporting evidence: dated detention and sanction records", ss["Heading4"]))
    ev = r["evidence"] or []
    el.append(_tbl([["Date", "Kind", "Authority", "Detail"]] +
                   [[e["date"], e["kind"], _v(e.get("authority")), Paragraph(str(e.get("reason") or "")[:200], small)] for e in ev],
                   [25 * mm, 22 * mm, 45 * mm, 85 * mm]) if ev else
              Paragraph("No dated record in the sources used. Absence is not proof of a clean record.", small))
    sar = [x for x in r.get("sar_checks") or [] if x.get("detections") is not None]
    el.append(Paragraph("Satellite radar checks at AIS gaps", ss["Heading4"]))
    el.append(_tbl([["Gap start", "Gap end", "Dark radar detections nearby"]] +
                   [[str(x["gap_start"])[:10], str(x.get("gap_end") or "")[:10], str(x["detections"])] for x in sar])
              if sar else Paragraph("No gap could be checked against radar imagery.", small))
    w = r.get("weather_at_gaps") or []
    if w:
        el.append(Paragraph("Wind at the longest recent gaps (ERA5)", ss["Heading4"]))
        el.append(_tbl([["Gap start", "Hours", "Lat", "Lon", "Max wind m/s"]] +
                       [[x["gap_start"], _v(x["hours"]), f"{x['lat']:.2f}", f"{x['lon']:.2f}", _v(x["wind_max_ms"])] for x in w]))
    n = r.get("news") or []
    el.append(Paragraph("News mentions (GDELT, last 12 months)", ss["Heading4"]))
    el.append(_tbl([["Date", "Adverse", "Title"]] + [[a["date"], "yes" if a.get("adverse") else "", Paragraph(str(a.get("title"))[:160], small)]
                                                      for a in n], [20 * mm, 15 * mm, 140 * mm])
              if n else Paragraph("No matching articles found. Name matching is noisy and coverage is partial.", small))
    if r.get("data_gaps"):
        el += [Spacer(1, 3 * mm), Paragraph("Data gaps for this vessel: " + ", ".join(r["data_gaps"]), small)]
    el += [Spacer(1, 3 * mm), Paragraph("Sources: OpenSanctions (CC BY-NC 4.0), Tokyo MoU via OpenSanctions, Global Fishing Watch "
                                        "(AIS events and SAR detections, non-commercial terms), GDELT, ERA5 via Open-Meteo.", small)]
    doc.build(el)
    return buf.getvalue()
