"""HYPERION vessel risk intelligence: dashboard.

Run from the project folder:  streamlit run app/demo.py
"""
import hashlib
import html
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

st.set_page_config(page_title="HYPERION | Vessel Risk Intelligence", page_icon="⚓", layout="wide",
                   initial_sidebar_state="collapsed")
OUT = Path(os.environ.get("HYPERION_OUTPUTS", str(ROOT / "outputs")))

from hyperion import vessel_story as VS  # noqa: E402
from hyperion.labels import LABELS  # noqa: E402

TASKS = VS.SHOWN_TASKS
NAVY, TEAL, MUTED, LINE = "#0B1D33", "#0E7C72", "#5B6B7D", "#E3E8EF"
STATUS = {"OK": ("#15803D", "#E7F6EC"), "Warning": ("#B45309", "#FDF3E3"), "Critical": ("#B91C1C", "#FDECEC")}
BAND = {"Refer": ("#B91C1C", "#FDECEC"), "Review": ("#B45309", "#FDF3E3"), "Standard": ("#15803D", "#E7F6EC")}
CAVEAT = ("Research preview on public data. Scores rank vessels against public proxies (sanctions designation, port state "
          "detention); they are not loss probabilities, underwriting advice or a sanctions determination. Global Fishing "
          "Watch and OpenSanctions data are licensed for non-commercial use.")

st.markdown(f"""
<style>
  .block-container {{padding-top: 0.6rem; max-width: 1320px;}}
  #MainMenu, footer, header[data-testid="stHeader"] {{visibility: hidden; height: 0;}}
  .topbar {{background: {NAVY}; border-radius: 10px; margin: 0 0 18px; padding: 14px 22px; display: flex;
            align-items: center; justify-content: space-between;}}
  .brand {{display: flex; align-items: center; gap: 12px; color: #fff;}}
  .mark {{width: 30px; height: 30px; border-radius: 7px; background: linear-gradient(135deg, #14B8A6, #0E7C72);
          display: flex; align-items: center; justify-content: center; font-weight: 900; color: #fff; font-size: 15px;}}
  .brand .nm {{font-weight: 800; letter-spacing: .14em; font-size: 15px;}}
  .brand .sub {{color: #9FB2C6; font-size: 13px; border-left: 1px solid #2B4466; padding-left: 12px;}}
  .meta-r {{color: #9FB2C6; font-size: 12px;}}
  .meta-r b {{color: #E8EEF5; font-weight: 600;}}
  .pill-preview {{background: #13294B; color: #7DD3C7; border: 1px solid #1F4E5C; border-radius: 999px;
                  padding: 2px 10px; font-size: 11px; font-weight: 700; letter-spacing: .06em; margin-right: 10px;}}
  .card {{background: #fff; border: 1px solid {LINE}; border-radius: 10px; padding: 18px 20px;
          box-shadow: 0 1px 2px rgba(16,24,40,.04);}}
  .card-h {{font-size: 12px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: {MUTED};
            margin-bottom: 12px;}}
  .vh-name {{font-size: 26px; font-weight: 800; color: {NAVY}; line-height: 1.1;}}
  .chips span {{display: inline-block; background: #F1F4F8; border: 1px solid {LINE}; border-radius: 6px;
                padding: 2px 8px; margin: 8px 6px 0 0; font-size: 12.5px; color: #33445A;}}
  .chips b {{color: {NAVY};}}
  .decision {{text-align: right;}}
  .decision .lab {{font-size: 11px; letter-spacing: .1em; color: {MUTED}; font-weight: 700;}}
  .decision .val {{display: inline-block; margin-top: 4px; padding: 6px 16px; border-radius: 8px; font-weight: 800;
                   font-size: 18px; letter-spacing: .06em;}}
  .decision .ref {{font-size: 11.5px; color: {MUTED}; margin-top: 6px;}}
  .gauge-t {{display: flex; justify-content: space-between; align-items: baseline;}}
  .gauge-t .t {{font-weight: 700; color: {NAVY}; font-size: 14px;}}
  .gauge-t .p {{font-weight: 800; font-size: 26px; color: {NAVY};}}
  .bar {{position: relative; height: 10px; border-radius: 5px; margin: 10px 0 6px;
         background: linear-gradient(90deg, #CDEFD9 0 70%, #FBE3BF 70% 85%, #F8C9C9 85% 100%); border: 1px solid {LINE};}}
  .bar .dot {{position: absolute; top: -5px; width: 4px; height: 18px; background: {NAVY}; border-radius: 2px;}}
  .scale {{display: flex; justify-content: space-between; font-size: 10.5px; color: {MUTED};}}
  .tag {{display: inline-block; padding: 2px 9px; border-radius: 999px; font-weight: 700; font-size: 11.5px;}}
  .small {{font-size: 12px; color: {MUTED};}}
  .sum {{display: flex; gap: 10px; margin-top: 4px;}}
  .sum div {{flex: 1; border-radius: 8px; padding: 10px 12px;}}
  .sum .n {{font-size: 24px; font-weight: 800;}}
  .sum .l {{font-size: 11.5px; font-weight: 600;}}
  table.t {{width: 100%; border-collapse: collapse; font-size: 13px;}}
  table.t th {{text-align: left; font-size: 11px; letter-spacing: .06em; text-transform: uppercase; color: {MUTED};
               font-weight: 700; padding: 6px 8px; border: none; border-bottom: 1px solid {LINE}; background: #FAFBFC;}}
  table.t td {{padding: 8px; border: none; border-bottom: 1px solid #EEF1F5; color: #22324A; vertical-align: top;}}
  table.t tr:last-child td {{border-bottom: none;}}
  table.t td.num {{text-align: right; font-weight: 700; white-space: nowrap;}}
  table.t td.src {{color: {MUTED}; font-size: 11.5px;}}
  .why li {{margin: 6px 0; font-size: 13.5px; color: #22324A;}}
  .tl {{border-left: 2px solid {LINE}; margin-left: 6px; padding-left: 16px;}}
  .tl .e {{position: relative; margin: 0 0 12px;}}
  .tl .e:before {{content: ""; position: absolute; left: -22px; top: 4px; width: 10px; height: 10px; border-radius: 50%;
                  background: #fff; border: 2px solid {TEAL};}}
  .tl .d {{font-size: 11.5px; color: {MUTED}; font-weight: 700;}}
  .tl .x {{font-size: 13px; color: #22324A;}}
  .foot {{color: {MUTED}; font-size: 11.5px; border-top: 1px solid {LINE}; padding-top: 12px; margin-top: 26px;}}
  .gcard {{min-height: 158px;}}
  .kpi {{background: #fff; border: 1px solid {LINE}; border-radius: 10px; padding: 14px 16px;}}
  .kpi .v {{font-size: 24px; font-weight: 800; color: {NAVY};}}
  .kpi .l {{font-size: 12px; color: {MUTED};}}
  div[data-baseweb="tab-list"] {{gap: 2px; border-bottom: 1px solid {LINE};}}
  button[data-baseweb="tab"] {{padding: 10px 18px; font-weight: 600;}}
  div.stButton > button, div.stDownloadButton > button, div.stFormSubmitButton > button {{border-radius: 8px; font-weight: 700;}}
</style>
""", unsafe_allow_html=True)


def esc(x):
    return html.escape("" if x is None else str(x))


def tag(text, palette):
    fg, bg = palette
    return f'<span class="tag" style="color:{fg};background:{bg}">{esc(text)}</span>'


def ordinal(x):
    n = int(round(x))
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


@st.cache_data
def load(out):
    scores = pd.read_csv(out / "scores.csv", dtype={"imo": str})
    events = pd.read_csv(out / "all_events.csv", dtype={"imo": str}) if (out / "all_events.csv").exists() else pd.DataFrame()
    metrics = json.loads((out / "metrics.json").read_text())
    return scores, events, metrics


if not (OUT / "scores.csv").exists():
    st.error("No results found. Run python run_all.py first, or set HYPERION_OUTPUTS to the results folder.")
    st.stop()
scores, events, metrics = load(OUT)

st.markdown(f"""
<div class="topbar">
  <div class="brand"><div class="mark">H</div><div class="nm">HYPERION</div><div class="sub">Vessel Risk Intelligence for marine underwriting</div></div>
  <div class="meta-r"><span class="pill-preview">RESEARCH PREVIEW</span>Model run <b>22</b> &nbsp;|&nbsp; Saved fleet <b>{scores.imo.nunique():,}</b> vessels</div>
</div>""", unsafe_allow_html=True)


def _clean(v):
    return None if v is None or (not isinstance(v, str) and pd.isna(v)) else v


def saved_file(imo):
    """Vessel file from saved run results: no API calls."""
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
           "evidence": evl, "news": [], "sar_checks": [], "weather_at_gaps": [], "data_gaps": [],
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


def decision_of(r):
    order = {"Refer": 3, "Review": 2, "Standard": 1}
    if any(s.get("status") == "already designated" for s in r["scores"].values()):
        return "Refer"
    bands = [(s.get("band") or {}).get("band") for s in r["scores"].values() if "score" in s]
    if any(c["status"] == "Critical" for c in r.get("checks") or []):
        bands.append("Review")
    return max(bands, key=lambda b: order.get(b, 0)) if bands else "Standard"


def render(r):
    from hyperion import pdf as pdfmod
    if "checks" not in r:
        r["checks"] = VS.checks(r.get("features") or {}, r.get("evidence") or [])
    dec = decision_of(r)
    ref = "HYP-" + hashlib.sha1(f"{r['imo']}{r.get('as_of')}".encode()).hexdigest()[:8].upper()
    now = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    chips = [f"<span>IMO <b>{esc(r['imo'])}</b></span>"]
    if r.get("mmsis"):
        chips.append(f"<span>MMSI <b>{esc(', '.join(r['mmsis']))}</b></span>")
    chips.append(f"<span>Flag <b>{esc(r.get('flag') or 'unknown')}</b></span>")
    chips.append(f"<span>{'Scored at' if r.get('mode') == 'Saved screening' else 'Data as of'} <b>{esc(r.get('as_of'))}</b></span>")
    chips.append(f"<span>{esc(r.get('mode', 'Live screening'))}" + (f", built in {esc(r['seconds'])} s" if r.get("seconds") else "") + "</span>")
    fg, bg = BAND[dec]
    c1, c2 = st.columns([3, 1.1])
    c1.markdown(f'<div class="card" style="min-height:132px"><div class="card-h">Vessel</div><div class="vh-name">{esc(r.get("name") or "Unnamed vessel")}</div>'
                f'<div class="chips">{"".join(chips)}</div></div>', unsafe_allow_html=True)
    c2.markdown(f'<div class="card decision"><div class="lab">UNDERWRITING ACTION</div>'
                f'<div class="val" style="color:{fg};background:{bg}">{dec.upper()}</div>'
                f'<div class="ref">Ref {ref}<br>{now}</div></div>', unsafe_allow_html=True)
    c2.download_button("Download vessel file (PDF)", pdfmod.render(r), f"hyperion_{r['imo']}.pdf", "application/pdf",
                       type="primary", width="stretch")
    st.write("")

    chk = r.get("checks") or []
    n = {k: sum(c["status"] == k for c in chk) for k in STATUS}
    g = st.columns(3)
    for col, (t, title) in zip(g[:2], TASKS.items()):
        s = r["scores"].get(t, {})
        if "score" not in s:
            col.markdown(f'<div class="card"><div class="card-h">{esc(title)}</div><div class="small">{esc(s.get("status", "Not scored for this vessel"))}</div></div>',
                         unsafe_allow_html=True)
            continue
        b = (s.get("band") or {}).get("band", "Standard")
        pct = max(0.0, min(100.0, s["percentile"]))
        auc = s.get("heldout_auc")
        col.markdown(f'<div class="card gcard"><div class="gauge-t"><div class="t">{esc(title)}</div>{tag(b.upper(), BAND[b])}</div>'
                     f'<div class="gauge-t" style="margin-top:6px"><div class="p">{ordinal(pct)}</div><div class="small">percentile of scored fleet</div></div>'
                     f'<div class="bar"><div class="dot" style="left:calc({pct:.1f}% - 2px)"></div></div>'
                     f'<div class="scale"><span>Standard</span><span>Review from 70th</span><span>Refer from 85th</span></div>'
                     + (f'<div class="small" style="margin-top:8px">Model held-out AUC {auc:.3f}</div>' if auc else "") + "</div>",
                     unsafe_allow_html=True)
    g[2].markdown('<div class="card gcard"><div class="card-h">Screening checks</div><div class="sum">'
                  + "".join(f'<div style="background:{STATUS[k][1]}"><div class="n" style="color:{STATUS[k][0]}">{n[k]}</div>'
                            f'<div class="l" style="color:{STATUS[k][0]}">{k}</div></div>' for k in ("Critical", "Warning", "OK"))
                  + f'</div><div class="small" style="margin-top:10px">{len(chk)} checks on dated public records</div></div>',
                  unsafe_allow_html=True)
    st.write("")

    a, b = st.columns([1.65, 1])
    rows = "".join(f'<tr><td>{tag(c["status"], STATUS[c["status"]])}</td><td><b>{esc(c["check"])}</b></td>'
                   f'<td>{esc(c["detail"])}</td><td class="src">{esc(c["source"])}</td></tr>' for c in
                   sorted(chk, key=lambda c: {"Critical": 0, "Warning": 1, "OK": 2}[c["status"]]))
    a.markdown(f'<div class="card"><div class="card-h">Screening checks</div><table class="t"><tr><th>Status</th><th>Check</th>'
               f'<th>Finding</th><th>Source</th></tr>{rows}</table></div>', unsafe_allow_html=True)
    why = ""
    for t, title in TASKS.items():
        s = r["scores"].get(t, {})
        if "score" in s:
            why += (f'<div style="font-weight:700;margin-top:6px;color:{NAVY}">{esc(title)}</div><ul class="why">'
                    + "".join(f"<li>{esc(x)}</li>" for x in s.get("reasons") or []) + "</ul>")
    b.markdown(f'<div class="card" style="height:100%"><div class="card-h">Why this vessel is ranked here</div>{why}'
               f'<div class="small">Signals compared with the typical vessel in the scored fleet. Rankings are not loss probabilities.</div></div>',
               unsafe_allow_html=True)
    st.write("")

    h1, h2 = st.columns([1.65, 1])
    hrows = "".join(f'<tr><td class="src">{esc(h["group"])}</td><td>{esc(h["item"])}</td><td class="num">{esc(h["value"])}</td>'
                    f'<td class="src">{esc(h["source"])}</td></tr>' for h in r.get("history") or [])
    h1.markdown(f'<div class="card"><div class="card-h">Verified history</div><table class="t"><tr><th>Area</th><th>Item</th>'
                f'<th style="text-align:right">Value</th><th>Source</th></tr>{hrows}</table></div>', unsafe_allow_html=True)
    kinds = {"detention": "Port state detention", "sanction": "Sanctions designation", "other_list_sanction": "Other sanctions list"}
    evs = [e for e in r.get("evidence") or [] if e.get("kind") in kinds]
    tl = "".join(f'<div class="e"><div class="d">{esc(e["date"])}</div><div class="x"><b>{esc(kinds[e["kind"]])}</b>'
                 + (f"<br>{esc(e.get('authority'))}" if e.get("authority") else "") + "</div></div>"
                 for e in reversed(evs[-12:])) or \
        '<div class="small">No dated detention or sanction record in the sources used. Absence is not proof of a clean record.</div>'
    h2.markdown(f'<div class="card" style="height:100%"><div class="card-h">Event timeline</div><div class="tl">{tl}</div></div>',
                unsafe_allow_html=True)

    pos = pd.DataFrame(r.get("positions") or [])
    if len(pos):
        st.write("")
        st.markdown('<div class="card-h" style="margin-top:6px">Port calls (teal) and AIS gap starts (amber), last 12 months</div>',
                    unsafe_allow_html=True)
        pos["color"] = pos.kind.map({"Port visit": "#0E7C72", "AIS gap start": "#D97706"})
        st.map(pos, latitude="lat", longitude="lon", color="color", size=18000)
    with st.expander("Model signals and data coverage"):
        for t, title in TASKS.items():
            s = r["scores"].get(t, {})
            if s.get("drivers"):
                st.markdown(f"**{title}**")
                st.dataframe(pd.DataFrame([{"Signal": LABELS.get(d["feature"], d["feature"]), "This vessel": d["value"],
                                            "Typical vessel": d["population_median"]} for d in s["drivers"]]).astype(str),
                             hide_index=True, width="stretch")
        if r.get("data_gaps"):
            st.caption("Data gaps: " + ", ".join(LABELS.get(x, x) for x in r["data_gaps"]))


tab_screen, tab_port, tab_method = st.tabs(["Screen a vessel", "Portfolio", "Methodology"])

with tab_screen:
    with st.form("search"):
        c1, c2, c3 = st.columns([3, 2.4, 1])
        q = c1.text_input("Vessel", placeholder="IMO (7 digits), MMSI (9 digits) or vessel name", label_visibility="collapsed")
        mode = c2.radio("Mode", ["Saved screening (instant)", "Live screening (GFW API)"], horizontal=True,
                        label_visibility="collapsed")
        go = c3.form_submit_button("Screen", type="primary", width="stretch")
    if go and q.strip():
        q = q.strip()
        st.session_state.pop("file", None)
        st.session_state.pop("matches", None)
        if mode.startswith("Live") and q.isdigit() and len(q) in (7, 9):
            from hyperion.live import Scorer

            @st.cache_resource
            def get_scorer(root):
                return Scorer(Path(root))

            with st.spinner("Live screening: identity, port calls, AIS gaps, encounters and loitering (about 20 to 40 s)"):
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
        k = st.columns(4)
        for col, (v, l) in zip(k, [("0.951", "Sanctions model, sealed test AUC (grade GOOD)"),
                                   ("0.927", "Sanctions model, forward test with UK, EU and US labels"),
                                   ("0.784", "Detention within 6 months, forward test"),
                                   (f"{scores.imo.nunique():,}", "Vessels in the saved fleet")]):
            col.markdown(f'<div class="kpi"><div class="v">{v}</div><div class="l">{l}</div></div>', unsafe_allow_html=True)
        st.markdown('<div class="small" style="margin-top:14px">Search by name (for example EAGLE) or by IMO from the Portfolio tab. '
                    'Saved screening reads run 22 results with no API calls; live screening refreshes AIS data from Global Fishing Watch.</div>',
                    unsafe_allow_html=True)
    elif not r.get("found"):
        st.info(r.get("message", "No match."))
    else:
        st.write("")
        render(r)

with tab_port:
    c1, c2 = st.columns([1, 2])
    task = c1.selectbox("Model", list(TASKS), format_func=TASKS.get)
    p = scores[scores.task == task].sort_values("score", ascending=False).copy()
    pick = c2.multiselect("Flag", sorted(p.flag_at_t.dropna().unique()))
    if pick:
        p = p[p.flag_at_t.isin(pick)]
    p["Band"] = p.percentile.map(lambda x: (VS.band(x) or {}).get("band"))
    k = st.columns(4)
    k[0].markdown(f'<div class="kpi"><div class="v">{len(p):,}</div><div class="l">Vessels</div></div>', unsafe_allow_html=True)
    for col, b in zip(k[1:], ["Refer", "Review", "Standard"]):
        col.markdown(f'<div class="kpi"><div class="v" style="color:{BAND[b][0]}">{(p.Band == b).sum():,}</div>'
                     f'<div class="l">{b}</div></div>', unsafe_allow_html=True)
    st.write("")
    show = p[["imo", "name", "flag_at_t", "Band", "percentile", "n_watch_port_visits", "n_gaps_24h", "n_flags_3y"]].rename(
        columns={"imo": "IMO", "name": "Vessel", "flag_at_t": "Flag", "percentile": "Percentile",
                 "n_watch_port_visits": "High-risk port calls", "n_gaps_24h": "AIS gaps over 24 h", "n_flags_3y": "Flags in 3 years"})
    st.dataframe(show.head(500), hide_index=True, width="stretch", height=520,
                 column_config={"Percentile": st.column_config.ProgressColumn("Percentile", min_value=0, max_value=100, format="%.0f")})
    st.download_button("Export ranked list (CSV)", p.to_csv(index=False), f"hyperion_{task}_ranked.csv")

with tab_method:
    st.markdown(f"""<div class="card"><div class="card-h">Model performance on data not used in training</div>
    <table class="t"><tr><th>Model</th><th>Test</th><th style="text-align:right">ROC AUC</th><th>95% interval</th><th style="text-align:right">Positives</th></tr>
    <tr><td><b>Sanctions designation, 12 months</b></td><td>Sealed lock-box, pre-registered, opened once (grade GOOD)</td><td class="num">0.951</td><td>0.915 to 0.980</td><td class="num">35</td></tr>
    <tr><td><b>Sanctions designation, 12 months</b></td><td>Rolling forward test, UK, EU and US labels</td><td class="num">0.927</td><td>0.918 to 0.936</td><td class="num">942</td></tr>
    <tr><td><b>Detention, 6 months</b></td><td>Rolling forward test, Tokyo and Black Sea MoU</td><td class="num">0.784</td><td>0.753 to 0.815</td><td class="num">218</td></tr>
    </table><div class="small" style="margin-top:10px">The sanctions model beats a one-rule screen (share of watch-list port calls) by +0.198 AUC; the detention model by +0.167.
    Flagging the top 15% catches 81% of vessels designated later. Every run passes a seven-check self-audit: source balance, label shuffle,
    strong features, design integrity, seed stability, margin over rule and fetch timing.</div></div>""", unsafe_allow_html=True)
    st.write("")
    a, b = st.columns(2)
    a.markdown('<div class="card" style="height:100%"><div class="card-h">Underwriting action</div><table class="t">'
               f'<tr><td>{tag("REFER", BAND["Refer"])}</td><td>Top 15% of the scored fleet on either model, or already designated. Refer to a senior underwriter or ask for a survey.</td></tr>'
               f'<tr><td>{tag("REVIEW", BAND["Review"])}</td><td>Next 15%, or any critical screening check. Check the history before quoting.</td></tr>'
               f'<tr><td>{tag("STANDARD", BAND["Standard"])}</td><td>No elevated ranking. Standard checks apply.</td></tr></table>'
               '<div class="small" style="margin-top:8px">Check thresholds are display rules for readability, not calibrated model outputs.</div></div>',
               unsafe_allow_html=True)
    b.markdown('<div class="card" style="height:100%"><div class="card-h">Data sources</div><table class="t">'
               '<tr><td><b>AIS behaviour and identity</b></td><td class="src">Global Fishing Watch API: port visits, gaps, encounters, loitering, identity history</td></tr>'
               '<tr><td><b>Sanctions</b></td><td class="src">UK sanctions list, EU DMA vessel table, OFAC Recent Actions, OpenSanctions</td></tr>'
               '<tr><td><b>Inspections</b></td><td class="src">Tokyo MoU (via OpenSanctions), Black Sea MoU monthly detention lists</td></tr>'
               '<tr><td><b>Satellite radar</b></td><td class="src">Sentinel-1 detections via GFW, shown as evidence; not used in the score</td></tr></table></div>',
               unsafe_allow_html=True)
    if (OUT / "REPORT.md").exists():
        with st.expander("Full model report (run 22)"):
            st.markdown((OUT / "REPORT.md").read_text())

st.markdown(f'<div class="foot">{esc(CAVEAT)} Built by Sushant Gaurav, IIM Ahmedabad, as an IIMA Ventures (CIIE) project.</div>',
            unsafe_allow_html=True)
