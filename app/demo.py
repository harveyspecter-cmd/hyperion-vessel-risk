"""HYPERION MVP demo: vessel risk file built from public data.

Run from the project folder after run_all.py:  streamlit run app/demo.py
"""
import html
import json
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

st.set_page_config(page_title="HYPERION vessel risk file", page_icon="⚓", layout="wide",
                   initial_sidebar_state="collapsed")
OUT = Path(os.environ.get("HYPERION_OUTPUTS", str(Path(__file__).resolve().parents[1] / "outputs")))

from hyperion.vessel_story import SHOWN_TASKS as TASKS  # noqa: E402  sanctions and 6-month detention
from hyperion.vessel_story import band as band_of  # noqa: E402
from hyperion.labels import LABELS  # noqa: E402

TEAL, AMBER, ROSE, BLUE, MUTED = "#2BB3A3", "#D0841F", "#E0708A", "#6C9BF2", "#9FB2C6"
BAND_COLOUR = {"Refer": ROSE, "Review": AMBER, "Standard": TEAL}

st.markdown(f"""
<style>
  .block-container {{padding-top: 1.6rem; max-width: 1280px;}}
  #MainMenu, footer {{visibility: hidden;}}
  .hero {{background: linear-gradient(120deg, #0E2440 0%, #0F3A4A 60%, #136062 100%);
          border: 1px solid #22385A; border-radius: 14px; padding: 26px 30px 22px; margin-bottom: 18px;}}
  .hero .kicker {{color: {TEAL}; font-weight: 700; letter-spacing: .18em; font-size: .78rem;}}
  .hero h1 {{color: #FFFFFF; font-size: 2.05rem; margin: 6px 0 4px; line-height: 1.15;}}
  .hero p {{color: #C7D3E0; margin: 0 0 16px; font-size: .98rem;}}
  .kpis {{display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px;}}
  .kpi {{background: rgba(11,29,51,.55); border: 1px solid #22385A; border-radius: 10px; padding: 12px 14px;}}
  .kpi .v {{font-size: 1.55rem; font-weight: 800; color: {TEAL}; line-height: 1.1;}}
  .kpi .v.amber {{color: {AMBER};}}
  .kpi .l {{font-size: .78rem; color: #C7D3E0; margin-top: 4px;}}
  .card {{background: #112A47; border: 1px solid #22385A; border-radius: 12px; padding: 16px 18px; height: 100%;}}
  .card h4 {{margin: 0 0 10px; font-size: .95rem; color: {TEAL}; letter-spacing: .02em;}}
  .card table {{width: 100%; border-collapse: collapse; font-size: .86rem;}}
  .card td {{padding: 5px 4px; border-bottom: 1px solid #1B3557; color: #E8EEF5; vertical-align: top;}}
  .card td.val {{text-align: right; font-weight: 700; white-space: nowrap;}}
  .card .src {{color: {MUTED}; font-size: .74rem; margin-top: 1px;}}
  .card table, .card td, .card th {{border-left: none !important; border-right: none !important; border-top: none !important;}}
  .card tr:last-child td {{border-bottom: none;}}
  .flag {{color: {AMBER} !important;}}
  .badge {{display: inline-block; padding: 3px 12px; border-radius: 999px; font-weight: 800; font-size: .82rem;
           letter-spacing: .04em; color: #0B1D33;}}
  .vessel-head {{display: flex; justify-content: space-between; align-items: flex-end; flex-wrap: wrap;
                 border-bottom: 1px solid #22385A; padding-bottom: 10px; margin: 8px 0 16px;}}
  .vessel-head .name {{font-size: 1.6rem; font-weight: 800; color: #FFFFFF;}}
  .vessel-head .meta {{color: {MUTED}; font-size: .86rem;}}
  .section {{color: #FFFFFF; font-weight: 800; font-size: 1.12rem; margin: 18px 0 10px;}}
  .section span {{color: {TEAL}; margin-right: 8px;}}
  .reason {{margin: 4px 0; color: #E8EEF5; font-size: .92rem;}}
  .pct {{font-size: 2.1rem; font-weight: 800; color: #FFFFFF;}}
  .small {{color: {MUTED}; font-size: .78rem;}}
  .caveat {{color: {MUTED}; font-size: .76rem; border-top: 1px solid #22385A; padding-top: 10px; margin-top: 28px;}}
  div[data-baseweb="tab-list"] {{gap: 6px;}}
  button[data-baseweb="tab"] {{background: #112A47; border-radius: 8px 8px 0 0; padding: 8px 16px;}}
  div.stButton > button[kind="primary"], div.stDownloadButton > button {{border-radius: 8px; font-weight: 700;}}
</style>
""", unsafe_allow_html=True)

CAVEAT = ("Research demo on public data. Scores rank vessels against two public proxies, sanctions designation and "
          "port state detention. They are not loss probabilities, not underwriting advice and not a sanctions "
          "determination. Global Fishing Watch and OpenSanctions data are licensed for non-commercial use.")


def esc(x):
    return html.escape("" if x is None else str(x))


def ordinal(x):
    n = int(round(x))
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def badge(name):
    return f'<span class="badge" style="background:{BAND_COLOUR.get(name, MUTED)}">{esc(name).upper()}</span>' if name else ""


def section(num, text):
    st.markdown(f'<div class="section"><span>{num}</span>{esc(text)}</div>', unsafe_allow_html=True)


@st.cache_data
def load(out):
    scores = pd.read_csv(out / "scores.csv", dtype={"imo": str})
    ev = pd.read_csv(out / "evidence_events.csv", dtype={"imo": str}) if (out / "evidence_events.csv").exists() else pd.DataFrame()
    metrics = json.loads((out / "metrics.json").read_text())
    return scores, ev, metrics


if not (OUT / "scores.csv").exists():
    st.error("No results found. Run python run_all.py first, or set HYPERION_OUTPUTS to the results folder.")
    st.stop()
scores, events, metrics = load(OUT)
n_scored = scores.imo.nunique()

st.markdown(f"""
<div class="hero">
  <div class="kicker">PROJECT HYPERION</div>
  <h1>Vessel risk file for marine underwriters</h1>
  <p>Enter a vessel. Get its verified history, plain reasons and a tested risk band, built from public AIS, sanctions and inspection records.</p>
  <div class="kpis">
    <div class="kpi"><div class="v">0.951</div><div class="l">Sanctions model, sealed test AUC (grade GOOD)</div></div>
    <div class="kpi"><div class="v">0.927</div><div class="l">Sanctions model, forward test with UK, EU and US labels</div></div>
    <div class="kpi"><div class="v amber">0.784</div><div class="l">Detention within 6 months, forward test</div></div>
    <div class="kpi"><div class="v">{n_scored:,}</div><div class="l">Vessels scored in the latest run</div></div>
  </div>
</div>
""", unsafe_allow_html=True)

tab_live, tab_file, tab_port, tab_card = st.tabs(["Vessel file", "Scored fleet lookup", "Portfolio screen", "Model card"])


def history_cards(hist):
    groups = {}
    for h in hist:
        groups.setdefault(h["group"], []).append(h)
    names = list(groups)
    for i in range(0, len(names), 3):
        cols = st.columns(3)
        for col, g in zip(cols, names[i:i + 3]):
            rows = ""
            for h in groups[g]:
                v = str(h["value"])
                hot = v not in ("0", "none on record", "no data", "0 h") and (g in ("Inspections", "Sanctions") or any(w in h["item"] for w in ("sanctioned", "Russian", "Iranian")))
                rows += (f'<tr><td>{esc(h["item"])}<div class="src">{esc(h["source"])}</div></td>'
                         f'<td class="val{" flag" if hot else ""}">{esc(v)}</td></tr>')
            col.markdown(f'<div class="card"><h4>{esc(g)}</h4><table>{rows}</table></div>', unsafe_allow_html=True)
        st.write("")


with tab_live:
    from hyperion import pdf as pdfmod
    from hyperion.live import Scorer

    @st.cache_resource
    def get_scorer(root):
        return Scorer(Path(root))

    with st.form("lookup"):
        c1, c2, c3, c4 = st.columns([2, 2, 1.3, 1.2])
        imo_q = c1.text_input("IMO number (7 digits)", placeholder="e.g. 9123456")
        mmsi = c2.text_input("or MMSI (9 digits)", placeholder="e.g. 419000123")
        offline = c3.checkbox("Cached data only", value=os.environ.get("HYPERION_OFFLINE") == "1",
                              help="Use data already downloaded; no new Global Fishing Watch calls.")
        go = c4.form_submit_button("Build vessel file", type="primary", width="stretch")
    if go and (mmsi or imo_q):
        with st.spinner("Fetching AIS events, radar checks and records, then scoring"):
            try:
                st.session_state["live"] = get_scorer(str(OUT.parent)).lookup(
                    imo=imo_q.strip() or None, mmsi=mmsi.strip() or None, offline=offline)
            except SystemExit as exc:
                st.error(str(exc))
    r = st.session_state.get("live")
    if not r:
        st.markdown('<p class="small">Tip: find IMO numbers in the Scored fleet lookup tab, or on any public ship tracker.</p>',
                    unsafe_allow_html=True)
    elif not r.get("found"):
        st.info(r["message"])
    else:
        st.markdown(f"""<div class="vessel-head"><div><div class="name">{esc(r.get('name') or 'Unnamed vessel')}</div>
            <div class="meta">IMO {esc(r['imo'])} &nbsp;|&nbsp; MMSI {esc(', '.join(r.get('mmsis') or []) or 'unknown')}
            &nbsp;|&nbsp; Flag {esc(r.get('flag') or 'unknown')}</div></div>
            <div class="meta">As of {esc(r['as_of'])} &nbsp;|&nbsp; built in {esc(r['seconds'])} s</div></div>""",
                    unsafe_allow_html=True)

        section("1", "Verified history")
        history_cards(r.get("history") or [])

        section("2", "Why the models rank this vessel here")
        cols = st.columns(2)
        for col, (task, title) in zip(cols, TASKS.items()):
            s = r["scores"].get(task, {})
            with col:
                if "score" not in s:
                    body = esc(s.get("status", "not scored")) + (f", first designation {esc(s['first_designation'])}" if s.get("first_designation") else "")
                    st.markdown(f'<div class="card"><h4>{esc(title)}</h4><div class="reason">{body}</div></div>', unsafe_allow_html=True)
                    continue
                b = s.get("band") or {}
                reasons = "".join(f'<div class="reason">&bull; {esc(x)}</div>' for x in s.get("reasons") or [])
                st.markdown(f'<div class="card"><h4>{esc(title)}</h4>{badge(b.get("band"))}'
                            f'<div class="small" style="margin:6px 0 10px">{esc(b.get("note", ""))}</div>{reasons}</div>',
                            unsafe_allow_html=True)

        section("3", "Scores")
        cols = st.columns(2)
        for col, (task, title) in zip(cols, TASKS.items()):
            s = r["scores"].get(task, {})
            if "score" not in s:
                continue
            with col:
                auc = s.get("heldout_auc")
                st.markdown(f'<div class="card"><h4>{esc(title)}</h4><div class="pct">{ordinal(s["percentile"])} percentile</div>'
                            f'<div class="small">of the scored fleet. Model held-out AUC {auc:.3f}.</div></div>' if auc else
                            f'<div class="card"><h4>{esc(title)}</h4><div class="pct">{ordinal(s["percentile"])} percentile</div></div>',
                            unsafe_allow_html=True)
                with st.expander("Model signals for this vessel"):
                    st.dataframe(pd.DataFrame([{"Signal": LABELS.get(d["feature"], d["feature"]), "This vessel": d["value"],
                                                "Typical vessel": d["population_median"]} for d in s["drivers"]]).astype(str),
                                 hide_index=True, width="stretch")

        section("4", "Supporting evidence")
        pos = pd.DataFrame(r["positions"])
        if len(pos):
            pos["color"] = pos.kind.map({"Port visit": TEAL, "AIS gap start": AMBER})
            st.markdown('<p class="small">Port calls (teal) and AIS gap starts (amber), last 12 months</p>', unsafe_allow_html=True)
            st.map(pos, latitude="lat", longitude="lon", color="color", size=18000)
        e1, e2 = st.columns(2)
        with e1:
            st.markdown("**Dated detention and sanction records**")
            ev = pd.DataFrame(r.get("evidence") or [])
            if len(ev):
                st.dataframe(ev, hide_index=True, width="stretch")
            else:
                st.caption("None on record. Absence is not proof of a clean record.")
            st.markdown("**Radar checks at AIS gaps**")
            sar = [x for x in r.get("sar_checks") or [] if x.get("detections") is not None]
            if sar:
                st.dataframe(pd.DataFrame(sar)[["gap_start", "gap_end", "detections"]], hide_index=True, width="stretch")
            else:
                st.caption("No gap could be checked against radar.")
        with e2:
            st.markdown("**News mentions (GDELT)**")
            nw = pd.DataFrame(r.get("news") or [])
            if len(nw):
                st.dataframe(nw, hide_index=True, width="stretch")
            else:
                st.caption("No matching articles.")
            st.markdown("**Wind at the longest gaps (ERA5)**")
            wd = pd.DataFrame(r.get("weather_at_gaps") or [])
            if len(wd):
                st.dataframe(wd, hide_index=True, width="stretch")
            else:
                st.caption("Not available.")
        if r.get("data_gaps"):
            st.caption("Data gaps: " + ", ".join(LABELS.get(g, g) for g in r["data_gaps"]))
        st.download_button("Download vessel file (PDF)", pdfmod.render(r), f"hyperion_{r['imo']}.pdf", "application/pdf",
                           type="primary")

with tab_file:
    q = st.text_input("Search by IMO number or vessel name", placeholder="e.g. 9123456 or part of a name")
    names = scores.drop_duplicates("imo")[["imo", "name"]]
    hits = names[names.imo.str.contains(q, case=False) | names.name.fillna("").str.contains(q, case=False)] if q else names.head(0)
    if q and hits.empty:
        st.info("Not in the scored fleet. An absent vessel has no score, which is not a clean record.")
    if len(hits):
        imo = st.selectbox("Vessel", hits.imo, format_func=lambda i: f"{i}  {names.set_index('imo').name.get(i, '')}")
        rows = scores[scores.imo == imo]
        cols = st.columns(2)
        for col, (task, title) in zip(cols, TASKS.items()):
            rr = rows[rows.task == task]
            with col:
                if rr.empty:
                    st.markdown(f'<div class="card"><h4>{esc(title)}</h4><div class="small">Not in this model\'s scored population.</div></div>',
                                unsafe_allow_html=True)
                    continue
                rr = rr.iloc[0]
                pop = scores[scores.task == task]
                b = band_of(rr.percentile) or {}
                auc = (metrics.get(task, {}).get("test_time_forward") or {}).get("roc_auc")
                st.markdown(f'<div class="card"><h4>{esc(title)}</h4>{badge(b.get("band"))}'
                            f'<div class="pct" style="margin-top:6px">{ordinal(rr.percentile)} percentile</div>'
                            f'<div class="small">Scored at {esc(rr.cutoff)}.{f" Held-out AUC {auc:.3f}." if auc else ""}</div></div>',
                            unsafe_allow_html=True)
                lines = []
                for f in [d["feature"] for d in metrics[task].get("permutation_importance", [])[:8]]:
                    if f not in rr or pd.isna(rr[f]):
                        lines.append({"Signal": LABELS.get(f, f), "This vessel": "no data", "Typical vessel": ""})
                    elif f == "flag_at_t":
                        lines.append({"Signal": LABELS[f], "This vessel": rr[f], "Typical vessel": ""})
                    else:
                        med = pop[f].median()
                        lines.append({"Signal": LABELS.get(f, f), "This vessel": round(float(rr[f]), 2),
                                      "Typical vessel": round(float(med), 2) if pd.notna(med) else ""})
                st.dataframe(pd.DataFrame(lines).astype(str), hide_index=True, width="stretch")
        st.markdown("**Dated detention and sanction records**")
        e = events[events.imo == imo] if len(events) else events
        if e.empty:
            st.caption("No dated detention or sanction record in the sources used. Absence is not proof of a clean record.")
        else:
            st.dataframe(e.sort_values("date"), hide_index=True, width="stretch")

with tab_port:
    c1, c2 = st.columns([1, 2])
    task = c1.radio("Model", list(TASKS), format_func=TASKS.get)
    p = scores[scores.task == task].sort_values("score", ascending=False).copy()
    flags = sorted(p.flag_at_t.dropna().unique())
    pick = c2.multiselect("Filter by flag at scoring date", flags)
    if pick:
        p = p[p.flag_at_t.isin(pick)]
    p["Band"] = p.percentile.map(lambda x: (band_of(x) or {}).get("band"))
    show = p[["imo", "name", "flag_at_t", "Band", "percentile", "n_gaps_24h", "n_watch_port_visits"]].rename(
        columns={"imo": "IMO", "name": "Vessel", "flag_at_t": "Flag", "percentile": "Percentile",
                 "n_gaps_24h": "AIS gaps over 24 h", "n_watch_port_visits": "Sanctioned-jurisdiction port calls"})
    k = st.columns(3)
    for col, name in zip(k, ["Refer", "Review", "Standard"]):
        col.markdown(f'<div class="card">{badge(name)}<div class="pct" style="margin-top:6px">{(p.Band == name).sum():,}</div>'
                     f'<div class="small">vessels</div></div>', unsafe_allow_html=True)
    st.write("")
    st.dataframe(show.head(300), hide_index=True, width="stretch",
                 column_config={"Percentile": st.column_config.ProgressColumn("Percentile", min_value=0, max_value=100, format="%.0f")})
    st.download_button("Download ranked list (CSV)", p.to_csv(index=False), f"hyperion_{task}_ranked.csv")

with tab_card:
    for task, title in TASKS.items():
        m = metrics.get(task)
        if not m:
            continue
        st.markdown(f'<div class="section">{esc(title)}</div>', unsafe_allow_html=True)
        tf = m.get("test_time_forward") or {}
        uo = m.get("test_unseen_owner_groups") or {}
        c = st.columns(4)
        c[0].metric("Held-out AUC", f"{tf.get('roc_auc', float('nan')):.3f}")
        ci = tf.get("roc_auc_ci95") or [float("nan")] * 2
        c[1].metric("95% interval", f"{ci[0]:.3f} to {ci[1]:.3f}")
        c[2].metric("Unseen owners AUC", f"{uo.get('roc_auc') or float('nan'):.3f}")
        c[3].metric("Target 0.80", "met" if m.get("target_met") else "not met")
        st.caption(f"Test design: {m['settings'].get('test_kind')}. Train cutoff {m['settings']['train_cutoff']}, "
                   f"test cutoff {m['settings'].get('test_cutoff')}. Selected model {m['selected']} by training-period "
                   f"cross-validation. Positives in test: {tf.get('positives')} of {tf.get('n')}.")
    if (OUT / "REPORT.md").exists():
        with st.expander("Full model report (run 22)"):
            st.markdown((OUT / "REPORT.md").read_text())

st.markdown(f'<div class="caveat">{esc(CAVEAT)} Sushant Gaurav, IIM Ahmedabad, IIMA Ventures (CIIE) project course.</div>',
            unsafe_allow_html=True)
