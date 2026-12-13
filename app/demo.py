"""HYPERION vessel risk intelligence: dashboard.

Run from the project folder:  streamlit run app/demo.py
"""
import base64
import hashlib
import html
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

st.set_page_config(page_title="HYPERION | Vessel Risk Intelligence", page_icon=str(Path(__file__).resolve().parent / "logo_mark.png"), layout="wide",
                   initial_sidebar_state="collapsed")
OUT = Path(os.environ.get("HYPERION_OUTPUTS", str(ROOT / "outputs")))

from hyperion import vessel_story as VS  # noqa: E402
from hyperion.labels import LABELS  # noqa: E402

TASKS = VS.SHOWN_TASKS
BG, LINE, TEXT, MUTED = "#07111F", "#1C3150", "#E6EDF5", "#8FA3B8"
TEAL, AMBER, RED, GREEN = "#6E9BFF", "#FFC857", "#FF8A3D", "#7DD3FC"
STATUS = {"OK": (GREEN, "rgba(125,211,252,.12)"), "Warning": (AMBER, "rgba(255,200,87,.13)"), "Critical": (RED, "rgba(255,138,61,.15)")}
BAND = {"Refer": (RED, "rgba(255,138,61,.15)"), "Review": (AMBER, "rgba(255,200,87,.13)"), "Standard": (GREEN, "rgba(125,211,252,.12)")}
CAVEAT = ("Research preview on public data. Scores rank vessels against public proxies (sanctions designation, port state "
          "detention); they are not loss probabilities, underwriting advice or a sanctions determination. Global Fishing "
          "Watch and OpenSanctions data are licensed for non-commercial use.")

st.markdown(f"""
<style>
  .block-container {{padding-top: .6rem; max-width: 1340px;}}
  #MainMenu, footer, header[data-testid="stHeader"] {{visibility: hidden; height: 0;}}
  .stApp {{background: radial-gradient(1200px 600px at 85% -10%, rgba(110,155,255,.12), transparent 60%),
                       radial-gradient(900px 500px at -10% 10%, rgba(139,124,246,.08), transparent 60%), {BG};}}
  .topbar {{position: relative; overflow: hidden; background: linear-gradient(90deg, #0B1A2E, #0E2A3F);
            border: 1px solid {LINE}; border-radius: 12px; margin: 0 0 16px; padding: 14px 22px; display: flex;
            align-items: center; justify-content: space-between;}}
  .brand {{display: flex; align-items: center; gap: 12px; color: #fff; z-index: 2;}}
  .sonar {{position: relative; margin: 0 10px 0 4px; width: 22px; height: 22px; border-radius: 50%; background: radial-gradient(circle, #6E9BFF 0 22%, #3B5BDB 23% 100%);}}
  .sonar:before, .sonar:after {{content: ""; position: absolute; inset: 0; border-radius: 50%; border: 2px solid #6E9BFF;
                                animation: ping 2.4s cubic-bezier(0,0,.2,1) infinite;}}
  .sonar:after {{animation-delay: 1.2s;}}
  @keyframes ping {{0% {{transform: scale(1); opacity: .8;}} 100% {{transform: scale(1.9); opacity: 0;}}}}
  .brand .nm {{font-weight: 800; letter-spacing: .18em; font-size: 15px;}}
  .brand .sub {{color: {MUTED}; font-size: 13px; border-left: 1px solid {LINE}; padding-left: 12px;}}
  .meta-r {{color: {MUTED}; font-size: 12px; z-index: 2;}}
  .meta-r b {{color: {TEXT}; font-weight: 600;}}
  .pill-preview {{background: rgba(110,155,255,.12); color: {TEAL}; border: 1px solid rgba(110,155,255,.4); border-radius: 999px;
                  padding: 2px 10px; font-size: 11px; font-weight: 700; letter-spacing: .08em; margin-right: 10px;}}
  .track {{position: absolute; inset: 0; z-index: 1; opacity: .45;}}
  .track i {{position: absolute; width: 4px; height: 4px; border-radius: 50%; background: {TEAL}; animation: sail linear infinite;}}
  @keyframes sail {{from {{transform: translateX(-60px);}} to {{transform: translateX(1400px);}}}}
  .card {{background: linear-gradient(180deg, rgba(15,34,56,.92), rgba(11,26,44,.92)); border: 1px solid {LINE};
          border-radius: 12px; padding: 18px 20px; box-shadow: 0 8px 24px rgba(0,0,0,.25);}}
  .card-h {{font-size: 11.5px; font-weight: 700; letter-spacing: .1em; text-transform: uppercase; color: {MUTED}; margin-bottom: 12px;}}
  .vh-name {{font-size: 28px; font-weight: 800; color: #fff; line-height: 1.1;}}
  .chips span {{display: inline-block; background: rgba(255,255,255,.04); border: 1px solid {LINE}; border-radius: 6px;
                padding: 3px 9px; margin: 10px 6px 0 0; font-size: 12.5px; color: #C7D3E0;}}
  .chips b {{color: #fff;}}
  .verdict {{display: inline-block; padding: 7px 18px; border-radius: 9px; font-weight: 800; font-size: 20px; letter-spacing: .08em;}}
  .ref {{font-size: 11.5px; color: {MUTED}; margin-top: 8px;}}
  .tag {{display: inline-block; padding: 2px 10px; border-radius: 999px; font-weight: 700; font-size: 11.5px;}}
  .small {{font-size: 12px; color: {MUTED};}}
  .gauge-t {{display: flex; justify-content: space-between; align-items: baseline;}}
  .gauge-t .t {{font-weight: 700; color: #fff; font-size: 14px;}}
  .gauge-t .p {{font-weight: 800; font-size: 28px; color: #fff;}}
  .bar {{position: relative; height: 8px; border-radius: 4px; margin: 12px 0 6px;
         background: linear-gradient(90deg, rgba(125,211,252,.55) 0 70%, rgba(255,200,87,.7) 70% 85%, rgba(255,138,61,.85) 85% 100%);}}
  .bar .dot {{position: absolute; top: -6px; width: 4px; height: 20px; background: #fff; border-radius: 2px; box-shadow: 0 0 10px #fff;}}
  .scale {{display: flex; justify-content: space-between; font-size: 10.5px; color: {MUTED};}}
  .sum {{display: flex; gap: 10px;}}
  .sum div {{flex: 1; border-radius: 10px; padding: 12px; border: 1px solid {LINE};}}
  .sum .n {{font-size: 26px; font-weight: 800;}}
  .sum .l {{font-size: 11.5px; font-weight: 700; letter-spacing: .04em;}}
  table.t {{width: 100%; border-collapse: collapse; font-size: 13px;}}
  table.t th {{text-align: left; font-size: 10.5px; letter-spacing: .08em; text-transform: uppercase; color: {MUTED};
               font-weight: 700; padding: 7px 8px; border: none; border-bottom: 1px solid {LINE};}}
  table.t td {{padding: 9px 8px; border: none; border-bottom: 1px solid rgba(28,49,80,.6); color: #D5DFEA; vertical-align: top;}}
  table.t tr:last-child td {{border-bottom: none;}}
  table.t td.num {{text-align: right; font-weight: 700; white-space: nowrap; color: #fff;}}
  table.t td.src {{color: {MUTED}; font-size: 11.5px;}}
  .why li {{margin: 7px 0; font-size: 13.5px; color: #D5DFEA;}}
  .tl {{border-left: 2px solid {LINE}; margin-left: 6px; padding-left: 16px;}}
  .tl .e {{position: relative; margin: 0 0 13px;}}
  .tl .e:before {{content: ""; position: absolute; left: -23px; top: 3px; width: 12px; height: 12px; border-radius: 50%;
                  background: {BG}; border: 2px solid {TEAL}; box-shadow: 0 0 8px rgba(110,155,255,.6);}}
  .tl .d {{font-size: 11.5px; color: {MUTED}; font-weight: 700;}}
  .tl .x {{font-size: 13px; color: #D5DFEA;}}
  .kpi {{background: linear-gradient(180deg, rgba(15,34,56,.9), rgba(11,26,44,.9)); border: 1px solid {LINE}; border-radius: 12px; padding: 16px 18px;}}
  .kpi .v {{font-size: 28px; font-weight: 800; background: linear-gradient(90deg, #A5B4FC, #8B7CF6); -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;}}
  .kpi .l {{font-size: 12px; color: {MUTED}; margin-top: 2px;}}
  .foot {{color: {MUTED}; font-size: 11.5px; border-top: 1px solid {LINE}; padding-top: 12px; margin-top: 26px;}}
  div[data-baseweb="tab-list"] {{gap: 4px; border-bottom: 1px solid {LINE};}}
  button[data-baseweb="tab"] {{padding: 10px 18px; font-weight: 600;}}
  div.stButton > button, div.stDownloadButton > button, div.stFormSubmitButton > button {{border-radius: 9px; font-weight: 700;}}
  div[data-testid="stForm"] {{background: rgba(13,29,50,.85); border: 1px solid {LINE}; border-radius: 12px;}}
  .ring-wrap {{display: flex; align-items: center; gap: 22px;}}
  @keyframes draw {{from {{stroke-dashoffset: 440;}}}}
  .ring-arc {{animation: draw 1.4s ease-out;}}
</style>
""", unsafe_allow_html=True)


def esc(x):
    return html.escape("" if x is None else str(x))


def tag(text, palette):
    fg, bg = palette
    return f'<span class="tag" style="color:{fg};background:{bg};border:1px solid {fg}55">{esc(text)}</span>'


def ordinal(x):
    n = int(round(x))
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def score_colour(v):
    return RED if v >= 85 else AMBER if v >= 70 else GREEN


@st.cache_data
def load(out):
    scores = pd.read_csv(out / "scores.csv", dtype={"imo": str})
    events = pd.read_csv(out / "all_events.csv", dtype={"imo": str}) if (out / "all_events.csv").exists() else pd.DataFrame()
    metrics = json.loads((out / "metrics.json").read_text())
    piv = scores.pivot_table(index="imo", columns="task", values="percentile", aggfunc="max")
    comp = pd.Series({i: VS.vessel_score({t: {"percentile": row[t]} for t in VS.SCORE_WEIGHTS if t in row and pd.notna(row[t])})
                      for i, row in piv.iterrows()}, name="vessel_score", dtype="float")
    return scores, events, metrics, comp


if not (OUT / "scores.csv").exists():
    st.error("No results found. Run python run_all.py first, or set HYPERION_OUTPUTS to the results folder.")
    st.stop()
scores, events, metrics, composite = load(OUT)
fleet = scores[scores.task == "sanctions"]

LOGO = base64.b64encode((ROOT / "app" / "logo_mark.png").read_bytes()).decode() if (ROOT / "app" / "logo_mark.png").exists() else ""
dots = "".join(f'<i style="top:{12 + (k * 37) % 46}px;animation-duration:{14 + k * 3}s;animation-delay:-{k * 2.3}s"></i>' for k in range(9))
st.markdown(f"""
<div class="topbar"><div class="track">{dots}</div>
  <div class="brand"><img src="data:image/png;base64,{LOGO}" style="width:34px;height:34px;border-radius:8px"><div class="nm">HYPERION</div><div class="sub">Vessel Risk Intelligence for marine underwriting</div></div>
  <div class="meta-r"><span class="pill-preview">RESEARCH PREVIEW</span>Model run <b>22</b> &nbsp;|&nbsp; Saved fleet <b>{scores.imo.nunique():,}</b> vessels</div>
</div>""", unsafe_allow_html=True)


def ring(value, label):
    v = 0 if value is None else max(0, min(100, value))
    c = score_colour(v)
    off = 440 - 440 * v / 100
    return (f'<svg width="170" height="170" viewBox="0 0 170 170"><defs><linearGradient id="g{v}" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0" stop-color="#A5B4FC"/><stop offset="1" stop-color="{c}"/></linearGradient>'
            '<filter id="glow"><feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>'
            f'<circle cx="85" cy="85" r="70" fill="none" stroke="{LINE}" stroke-width="12"/>'
            f'<circle class="ring-arc" cx="85" cy="85" r="70" fill="none" stroke="url(#g{v})" stroke-width="12" stroke-linecap="round" '
            f'stroke-dasharray="440" stroke-dashoffset="{off:.1f}" transform="rotate(-90 85 85)" filter="url(#glow)"/>'
            f'<text x="85" y="90" text-anchor="middle" fill="#fff" font-size="46" font-weight="800" font-family="sans-serif">{"" if value is None else v}</text>'
            f'<text x="85" y="116" text-anchor="middle" fill="{MUTED}" font-size="12" font-family="sans-serif">{esc(label)}</text></svg>')


def radar(profile):
    cats = list(profile) + [list(profile)[0]]
    vals = list(profile.values()) + [list(profile.values())[0]]
    fig = go.Figure()
    fig.add_trace(go.Scatterpolar(r=[50] * len(cats), theta=cats, mode="lines", line=dict(color="rgba(143,163,184,.6)", dash="dot"),
                                  name="Fleet median", hoverinfo="skip"))
    fig.add_trace(go.Scatterpolar(r=vals, theta=cats, fill="toself", fillcolor="rgba(110,155,255,.25)",
                                  line=dict(color=TEAL, width=2.5), marker=dict(size=7, color=TEAL), name="This vessel",
                                  hovertemplate="%{theta}: %{r:.0f}th percentile<extra></extra>"))
    fig.update_layout(polar=dict(bgcolor="rgba(0,0,0,0)", radialaxis=dict(range=[0, 100], showticklabels=False, gridcolor=LINE, linecolor=LINE),
                                 angularaxis=dict(gridcolor=LINE, linecolor=LINE, tickfont=dict(color="#C7D3E0", size=11))),
                      paper_bgcolor="rgba(0,0,0,0)", showlegend=True,
                      legend=dict(font=dict(color=MUTED, size=11), orientation="h", y=-0.1, x=0.5, xanchor="center"),
                      margin=dict(l=60, r=60, t=24, b=34), height=360)
    return fig


def _clean(v):
    return None if v is None or (not isinstance(v, str) and pd.isna(v)) else v


def saved_file(imo):
    rows = scores[scores.imo == imo]
    if rows.empty:
        return None
    feats = {}
    for _, rr in rows.iterrows():
        for k, v in rr.items():
            if feats.get(k) is None:
                feats[k] = _clean(v)
    ev = events[events.imo == imo].sort_values("date") if len(events) else pd.DataFrame()
    evl = [{"date": str(x.get("date")), "kind": x.get("kind"), "authority": _clean(x.get("authority")),
            "reason": _clean(x.get("reason"))} for x in ev.to_dict("records")]
    res = {"found": True, "imo": imo, "name": rows.iloc[0].get("name"), "mmsis": [], "flag": feats.get("flag_at_t"),
           "as_of": str(rows.cutoff.max()) if "cutoff" in rows else "", "seconds": 0, "scores": {}, "positions": [],
           "evidence": evl, "news": [], "sar_checks": [], "weather_at_gaps": [], "data_gaps": [], "features": feats,
           "mode": "Saved screening", "caveat": CAVEAT}
    for t, title in TASKS.items():
        r2 = rows[rows.task == t]
        if r2.empty:
            continue
        r2 = r2.iloc[0]
        pop = scores[scores.task == t]
        drv = []
        for d in metrics.get(t, {}).get("permutation_importance", [])[:6]:
            f = d["feature"]
            med = None if f == "flag_at_t" or f not in pop else pop[f].median()
            drv.append({"feature": f, "value": _clean(r2.get(f)), "population_median": None if med is None or pd.isna(med) else float(med)})
        res["scores"][t] = {"score": float(r2.score), "percentile": float(r2.percentile), "title": title,
                            "heldout_auc": (metrics.get(t, {}).get("test_time_forward") or {}).get("roc_auc"),
                            "drivers": drv, "band": VS.band(r2.percentile), "reasons": VS.reasons(drv)}
    res["history"] = VS.history(feats, evl)
    res["checks"] = VS.checks(feats, evl)
    return res


def decision_of(score, checks):
    if score is None:
        return "Standard"
    d = "Refer" if score >= 85 else "Review" if score >= 70 else "Standard"
    if d == "Standard" and any(c["status"] == "Critical" for c in checks):
        d = "Review"
    return d


def render(r):
    from hyperion import pdf as pdfmod
    chk = r.get("checks") or VS.checks(r.get("features") or {}, r.get("evidence") or [])
    r["checks"] = chk
    score = VS.vessel_score(r["scores"])
    r["vessel_score"] = score
    dec = decision_of(score, chk)
    ref = "HYP-" + hashlib.sha1(f"{r['imo']}{r.get('as_of')}".encode()).hexdigest()[:8].upper()
    now = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    chips = [f"<span>IMO <b>{esc(r['imo'])}</b></span>"]
    if r.get("mmsis"):
        chips.append(f"<span>MMSI <b>{esc(', '.join(r['mmsis']))}</b></span>")
    chips.append(f"<span>Flag <b>{esc(r.get('flag') or 'unknown')}</b></span>")
    chips.append(f"<span>{'Scored at' if r.get('mode') == 'Saved screening' else 'Data as of'} <b>{esc(r.get('as_of'))}</b></span>")
    chips.append(f"<span>{esc(r.get('mode', 'Live screening'))}" + (f", built in {esc(r['seconds'])} s" if r.get("seconds") else "") + "</span>")
    fg, bg = BAND[dec]

    a, b = st.columns([1.45, 1])
    a.markdown(f'<div class="card" style="min-height:236px"><div class="card-h">Vessel</div>'
               f'<div class="vh-name">{esc(r.get("name") or "Unnamed vessel")}</div><div class="chips">{"".join(chips)}</div>'
               f'<div style="margin-top:22px" class="card-h">Underwriting action</div>'
               f'<span class="verdict" style="color:{fg};background:{bg};border:1px solid {fg}66">{dec.upper()}</span>'
               f'<div class="ref">Screening ref {ref} &nbsp;|&nbsp; {now}</div></div>', unsafe_allow_html=True)
    b.markdown(f'<div class="card" style="min-height:236px"><div class="card-h">HYPERION Vessel Score</div>'
               f'<div class="ring-wrap">{ring(score, "out of 100")}'
               f'<div><div class="small" style="line-height:1.6">Weighted rank in the scored fleet<br>'
               f'<b style="color:#fff">60%</b> sanctions model &nbsp;|&nbsp; <b style="color:#fff">40%</b> detention model</div>'
               f'<div style="margin-top:12px;line-height:2.1">{tag("85 to 100  REFER", BAND["Refer"])}<br>{tag("70 to 84  REVIEW", BAND["Review"])}<br>'
               f'{tag("0 to 69  STANDARD", BAND["Standard"])}</div></div></div></div>', unsafe_allow_html=True)
    st.write("")

    n = {k: sum(c["status"] == k for c in chk) for k in STATUS}
    g = st.columns(3)
    for col, (t, title) in zip(g[:2], TASKS.items()):
        s = r["scores"].get(t, {})
        if "score" not in s:
            col.markdown(f'<div class="card" style="min-height:170px"><div class="card-h">{esc(title)}</div>'
                         f'<div class="small">{esc(s.get("status", "Not scored for this vessel"))}</div></div>', unsafe_allow_html=True)
            continue
        bd = (s.get("band") or {}).get("band", "Standard")
        pct = max(0.0, min(100.0, s["percentile"]))
        auc = s.get("heldout_auc")
        col.markdown(f'<div class="card" style="min-height:170px"><div class="gauge-t"><div class="t">{esc(title)}</div>{tag(bd.upper(), BAND[bd])}</div>'
                     f'<div class="gauge-t" style="margin-top:8px"><div class="p">{ordinal(pct)}</div><div class="small">percentile</div></div>'
                     f'<div class="bar"><div class="dot" style="left:calc({pct:.1f}% - 2px)"></div></div>'
                     f'<div class="scale"><span>0</span><span>70</span><span>85</span><span>100</span></div>'
                     + (f'<div class="small" style="margin-top:8px">Forward-test AUC, latest window {auc:.3f}</div>' if auc else "") + "</div>",
                     unsafe_allow_html=True)
    g[2].markdown('<div class="card" style="min-height:170px"><div class="card-h">Screening checks</div><div class="sum">'
                  + "".join(f'<div style="background:{STATUS[k][1]}"><div class="n" style="color:{STATUS[k][0]}">{n[k]}</div>'
                            f'<div class="l" style="color:{STATUS[k][0]}">{k.upper()}</div></div>' for k in ("Critical", "Warning", "OK"))
                  + "</div></div>", unsafe_allow_html=True)
    st.write("")

    a, b = st.columns([1.35, 1])
    rows = "".join(f'<tr><td>{tag(c["status"], STATUS[c["status"]])}</td><td><b style="color:#fff">{esc(c["check"])}</b></td>'
                   f'<td>{esc(c["detail"])}</td><td class="src">{esc(c["source"])}</td></tr>' for c in
                   sorted(chk, key=lambda c: {"Critical": 0, "Warning": 1, "OK": 2}[c["status"]]))
    a.markdown(f'<div class="card" style="min-height:420px"><div class="card-h">Screening checks</div><table class="t"><tr><th>Status</th><th>Check</th>'
               f'<th>Finding</th><th>Source</th></tr>{rows}</table></div>', unsafe_allow_html=True)
    with b:
        prof = VS.risk_profile(r.get("features") or {}, fleet)
        st.markdown('<div class="card-h" style="margin:4px 0 0 4px">Risk profile against the scored fleet</div>', unsafe_allow_html=True)
        st.plotly_chart(radar(prof), config={"displayModeBar": False}, width="stretch")
    st.write("")

    a, b = st.columns([1.35, 1])
    why = ""
    for t, title in TASKS.items():
        s = r["scores"].get(t, {})
        if "score" in s:
            why += (f'<div style="font-weight:700;margin-top:6px;color:#fff">{esc(title)}</div><ul class="why">'
                    + "".join(f"<li>{esc(x)}</li>" for x in s.get("reasons") or []) + "</ul>")
    a.markdown(f'<div class="card" style="min-height:250px"><div class="card-h">Why this vessel is ranked here</div>{why}'
               f'<div class="small">Signals compared with the typical vessel in the scored fleet. Rankings are not loss probabilities.</div></div>',
               unsafe_allow_html=True)
    kinds = {"detention": "Port state detention", "sanction": "Sanctions designation", "other_list_sanction": "Other sanctions list"}
    evs = [e for e in r.get("evidence") or [] if e.get("kind") in kinds]
    tl = "".join(f'<div class="e"><div class="d">{esc(e["date"])}</div><div class="x"><b>{esc(kinds[e["kind"]])}</b>'
                 + (f"<br>{esc(e.get('authority'))}" if e.get("authority") else "") + "</div></div>"
                 for e in reversed(evs[-10:])) or \
        '<div class="small">No dated detention or sanction record in the sources used. Absence is not proof of a clean record.</div>'
    b.markdown(f'<div class="card" style="min-height:250px"><div class="card-h">Event timeline</div><div class="tl">{tl}</div></div>',
               unsafe_allow_html=True)
    st.write("")

    hrows = "".join(f'<tr><td class="src">{esc(h["group"])}</td><td>{esc(h["item"])}</td><td class="num">{esc(h["value"])}</td>'
                    f'<td class="src">{esc(h["source"])}</td></tr>' for h in r.get("history") or [])
    with st.expander("Verified history: every record behind the checks"):
        st.markdown(f'<table class="t"><tr><th>Area</th><th>Item</th><th style="text-align:right">Value</th><th>Source</th></tr>{hrows}</table>',
                    unsafe_allow_html=True)
    pos = pd.DataFrame(r.get("positions") or [])
    if len(pos):
        st.markdown('<div class="card-h" style="margin-top:10px">Port calls (teal) and AIS gap starts (amber), last 12 months</div>',
                    unsafe_allow_html=True)
        pos["color"] = pos.kind.map({"Port visit": TEAL, "AIS gap start": AMBER})
        st.map(pos, latitude="lat", longitude="lon", color="color", size=18000)
    c1, _ = st.columns([1, 3])
    c1.download_button("Download vessel file (PDF)", pdfmod.render(r), f"hyperion_{r['imo']}.pdf", "application/pdf",
                       type="primary", width="stretch")


def landing():
    blips = "".join(f'<circle cx="{x}" cy="{y}" r="3.5" fill="{c}"><animate attributeName="opacity" values="0;1;0" dur="3s" '
                    f'begin="{d}s" repeatCount="indefinite"/></circle>'
                    for x, y, c, d in [(250, 120, TEAL, 0), (330, 190, AMBER, .8), (190, 230, TEAL, 1.6), (300, 80, RED, 2.2),
                                       (160, 140, TEAL, 1.1), (360, 250, TEAL, 2.6)])
    rings = "".join(f'<circle cx="260" cy="165" r="{r_}" fill="none" stroke="{LINE}" stroke-width="1"/>' for r_ in (40, 80, 120, 140))
    svg = (f'<svg viewBox="0 0 520 320" width="100%" height="300"><defs>'
           '<radialGradient id="rg"><stop offset="0" stop-color="rgba(110,155,255,.18)"/><stop offset="1" stop-color="rgba(110,155,255,0)"/></radialGradient>'
           '<linearGradient id="sw" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="rgba(110,155,255,0)"/>'
           '<stop offset="1" stop-color="rgba(110,155,255,.45)"/></linearGradient></defs>'
           f'<circle cx="260" cy="165" r="140" fill="url(#rg)"/>{rings}'
           f'<line x1="120" y1="165" x2="400" y2="165" stroke="{LINE}"/><line x1="260" y1="25" x2="260" y2="305" stroke="{LINE}"/>'
           '<path d="M260 165 L400 165 A140 140 0 0 0 380 95 Z" fill="url(#sw)">'
           '<animateTransform attributeName="transform" type="rotate" from="0 260 165" to="360 260 165" dur="6s" repeatCount="indefinite"/></path>'
           f'{blips}<ellipse cx="260" cy="165" rx="250" ry="70" fill="none" stroke="rgba(96,165,250,.35)" stroke-dasharray="3 6">'
           '<animateTransform attributeName="transform" type="rotate" from="-12 260 165" to="348 260 165" dur="60s" repeatCount="indefinite"/></ellipse></svg>')
    a, b = st.columns([1.25, 1])
    a.markdown(f'<div style="padding:26px 6px 0"><div style="color:{TEAL};font-weight:700;letter-spacing:.16em;font-size:12px">'
               'VESSEL SCREENING FOR HULL AND WAR UNDERWRITERS</div>'
               '<div style="font-size:40px;font-weight:800;color:#fff;line-height:1.12;margin:10px 0 14px">Know the vessel<br>before you quote.</div>'
               '<div style="color:#C7D3E0;font-size:15.5px;line-height:1.6;max-width:560px">One vessel score, an underwriting action and the '
               'verified record behind it: sanctions, port calls in sanctioned jurisdictions, identity changes, AIS dark periods and '
               'detentions, from public AIS, sanctions and inspection data.</div></div>', unsafe_allow_html=True)
    b.markdown(svg, unsafe_allow_html=True)
    k = st.columns(4)
    for col, (v, l) in zip(k, [("0.951", "Sanctions model, sealed test AUC (grade GOOD)"),
                               ("0.927", "Sanctions model, forward test, UK, EU and US labels"),
                               ("81%", "Of later-designated vessels caught in the top 15%"),
                               (f"{scores.imo.nunique():,}", "Vessels in the saved fleet")]):
        col.markdown(f'<div class="kpi"><div class="v">{v}</div><div class="l">{l}</div></div>', unsafe_allow_html=True)
    st.markdown('<div class="small" style="margin-top:14px">Search by vessel name (for example EAGLE) or by IMO. Saved screening reads run 22 '
                'results instantly; live screening refreshes AIS data from Global Fishing Watch.</div>', unsafe_allow_html=True)


tab_screen, tab_port, tab_method = st.tabs(["Screen a vessel", "Portfolio", "Methodology"])

with tab_screen:
    with st.form("search"):
        c1, c2, c3 = st.columns([3, 2.4, 1])
        q = c1.text_input("Vessel", placeholder="IMO (7 digits), MMSI (9 digits) or vessel name", label_visibility="collapsed")
        mode = c2.radio("Mode", ["Saved screening (instant)", "Live screening (GFW API)"], horizontal=True,
                        label_visibility="collapsed")
        submitted = c3.form_submit_button("Screen", type="primary", width="stretch")
    if submitted and q.strip():
        q = q.strip()
        st.session_state.pop("file", None)
        st.session_state.pop("matches", None)
        if mode.startswith("Live") and q.isdigit() and len(q) in (7, 9):
            from hyperion.live import Scorer

            @st.cache_resource(show_spinner="Loading models")
            def get_scorer(root):
                return Scorer(Path(root))

            with st.spinner("Live screening: identity, port calls, AIS gaps, encounters and loitering"):
                try:
                    res = get_scorer(str(OUT.parent)).lookup(imo=q if len(q) == 7 else None, mmsi=q if len(q) == 9 else None)
                    if res.get("found"):
                        res["mode"] = "Live screening"
                    st.session_state["file"] = res
                except SystemExit as exc:
                    st.error(str(exc))
        elif q.isdigit() and len(q) == 7:
            st.session_state["file"] = saved_file(q) or {"found": False, "message": "Not in the saved fleet. Choose live screening for this IMO."}
        else:
            names = scores.drop_duplicates("imo")[["imo", "name"]]
            st.session_state["matches"] = names[names.imo.str.contains(q, case=False) |
                                                names.name.fillna("").str.contains(q, case=False)].head(50)
    m = st.session_state.get("matches")
    if m is not None:
        if m.empty:
            st.info("No match in the saved fleet. For a vessel outside it, enter its IMO and choose live screening.")
        else:
            pick = st.selectbox(f"{len(m)} match(es) in the saved fleet", m.imo,
                                format_func=lambda i: f"{m.set_index('imo').name.get(i, '')}  |  IMO {i}")
            st.session_state["file"] = saved_file(pick)
    r = st.session_state.get("file")
    if r is None:
        landing()
    elif not r.get("found"):
        st.info(r.get("message", "No match."))
    else:
        st.write("")
        render(r)

with tab_port:
    names = scores.drop_duplicates("imo").set_index("imo")
    p = pd.DataFrame({"imo": composite.index, "vessel_score": composite.values}).dropna()
    p = p.join(names[["name", "flag_at_t"]], on="imo")
    p = p.join(fleet.drop_duplicates("imo").set_index("imo")[["n_watch_port_visits", "n_gaps_24h", "n_flags_3y"]], on="imo")
    p["Action"] = p.vessel_score.map(lambda v: "Refer" if v >= 85 else "Review" if v >= 70 else "Standard")
    pick = st.multiselect("Filter by flag", sorted(p.flag_at_t.dropna().unique()))
    if pick:
        p = p[p.flag_at_t.isin(pick)]
    p = p.sort_values("vessel_score", ascending=False)
    a, b = st.columns([1, 1.6])
    counts = p.Action.value_counts().reindex(["Refer", "Review", "Standard"]).fillna(0)
    donut = go.Figure(go.Pie(labels=counts.index, values=counts.values, hole=.68, sort=False,
                             marker=dict(colors=[RED, AMBER, GREEN], line=dict(color=BG, width=3)),
                             textinfo="none", hovertemplate="%{label}: %{value:,} vessels<extra></extra>"))
    donut.update_layout(paper_bgcolor="rgba(0,0,0,0)", showlegend=True, legend=dict(font=dict(color="#C7D3E0")),
                        margin=dict(l=10, r=10, t=10, b=10), height=270,
                        annotations=[dict(text=f"<b>{len(p):,}</b><br>vessels", showarrow=False, font=dict(color="#fff", size=18))])
    with a:
        st.markdown('<div class="card-h">Underwriting action across the fleet</div>', unsafe_allow_html=True)
        st.plotly_chart(donut, config={"displayModeBar": False}, width="stretch")
    edges = list(range(0, 101, 5))
    cnt = pd.cut(p.vessel_score, bins=edges + [101], right=False).value_counts().sort_index()
    hist = go.Figure(go.Bar(x=[e + 2.5 for e in edges], y=cnt.values, width=4.4,
                            marker=dict(color=[RED if e >= 85 else AMBER if e >= 70 else TEAL for e in edges]),
                            hovertemplate="Score %{x:.0f}: %{y:,} vessels<extra></extra>"))
    hist.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", height=270, margin=dict(l=10, r=10, t=10, b=30),
                       xaxis=dict(title="HYPERION Vessel Score", color=MUTED, gridcolor=LINE, range=[0, 101]),
                       yaxis=dict(title="Vessels", color=MUTED, gridcolor=LINE))
    with b:
        st.markdown('<div class="card-h">Distribution of vessel scores</div>', unsafe_allow_html=True)
        st.plotly_chart(hist, config={"displayModeBar": False}, width="stretch")
    show = p.rename(columns={"imo": "IMO", "name": "Vessel", "flag_at_t": "Flag", "vessel_score": "Vessel Score",
                             "n_watch_port_visits": "High-risk port calls", "n_gaps_24h": "AIS gaps over 24 h", "n_flags_3y": "Flags in 3 years"})
    st.dataframe(show[["IMO", "Vessel", "Flag", "Vessel Score", "Action", "High-risk port calls", "AIS gaps over 24 h", "Flags in 3 years"]].head(500),
                 hide_index=True, width="stretch", height=480,
                 column_config={"Vessel Score": st.column_config.ProgressColumn("Vessel Score", min_value=0, max_value=100, format="%d")})
    st.download_button("Export ranked list (CSV)", p.to_csv(index=False), "hyperion_fleet_scores.csv")

with tab_method:
    st.markdown("""<div class="card"><div class="card-h">Model performance on data not used in training</div>
    <table class="t"><tr><th>Model</th><th>Test</th><th style="text-align:right">ROC AUC</th><th>95% interval</th><th style="text-align:right">Positives</th></tr>
    <tr><td><b>Sanctions designation, 12 months</b></td><td>Sealed lock-box, pre-registered, opened once (grade GOOD)</td><td class="num">0.951</td><td>0.915 to 0.980</td><td class="num">35</td></tr>
    <tr><td><b>Sanctions designation, 12 months</b></td><td>Rolling forward test, UK, EU and US labels</td><td class="num">0.927</td><td>0.918 to 0.936</td><td class="num">942</td></tr>
    <tr><td><b>Detention, 6 months</b></td><td>Rolling forward test, Tokyo and Black Sea MoU</td><td class="num">0.784</td><td>0.753 to 0.815</td><td class="num">218</td></tr>
    </table><div class="small" style="margin-top:10px">The sanctions model beats a one-rule screen (share of watch-list port calls) by +0.198 AUC; the detention model by +0.167.
    Flagging the top 15% catches 81% of vessels designated later. Every run passes a seven-check self-audit: source balance, label shuffle,
    strong features, design integrity, seed stability, margin over rule and fetch timing.</div></div>""", unsafe_allow_html=True)
    st.write("")
    a, b = st.columns(2)
    a.markdown('<div class="card" style="min-height:320px"><div class="card-h">HYPERION Vessel Score and action</div>'
               '<div class="small" style="margin-bottom:10px">0 to 100: each model\'s percentile in the scored fleet, weighted 60% sanctions and '
               '40% detention. Both component models are tested on held-out data; the weights are a design choice and the composite is not '
               'separately validated.</div><table class="t">'
               f'<tr><td>{tag("REFER", BAND["Refer"])}</td><td>Score 85 or above, or already designated. Refer to a senior underwriter or ask for a survey.</td></tr>'
               f'<tr><td>{tag("REVIEW", BAND["Review"])}</td><td>Score 70 to 84, or any critical screening check. Check the history before quoting.</td></tr>'
               f'<tr><td>{tag("STANDARD", BAND["Standard"])}</td><td>Score below 70. Standard checks apply.</td></tr></table>'
               '<div class="small" style="margin-top:8px">Screening check thresholds are display rules for readability, not calibrated model outputs.</div></div>',
               unsafe_allow_html=True)
    b.markdown('<div class="card" style="min-height:320px"><div class="card-h">Data sources</div><table class="t">'
               '<tr><td><b>AIS behaviour and identity</b></td><td class="src">Global Fishing Watch API: port visits, gaps, encounters, loitering, identity history</td></tr>'
               '<tr><td><b>Sanctions</b></td><td class="src">UK sanctions list, EU DMA vessel table, OFAC Recent Actions, OpenSanctions</td></tr>'
               '<tr><td><b>Inspections</b></td><td class="src">Tokyo MoU (via OpenSanctions), Black Sea MoU monthly detention lists</td></tr>'
               '<tr><td><b>Satellite radar</b></td><td class="src">Sentinel-1 detections via GFW, shown as evidence; not used in the score</td></tr></table></div>',
               unsafe_allow_html=True)
    if (OUT / "REPORT.md").exists():
        with st.expander("Full model report (run 22)"):
            st.markdown((OUT / "REPORT.md").read_text())

st.markdown(f'<div class="foot">{esc(CAVEAT)} Built by Sushant Gaurav, IIM Ahmedabad, as an IIMA Ventures (CIIE) project. Code (c) 2026 Sushant Gaurav, all rights reserved; publicly visible for academic review only (see LICENSE).</div>',
            unsafe_allow_html=True)
