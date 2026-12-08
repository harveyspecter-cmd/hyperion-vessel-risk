"""HYPERION MVP demo: vessel risk file built from public data.

Run from the project folder after run_all.py:  streamlit run app/demo.py
"""
import json
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

st.set_page_config(page_title="HYPERION vessel risk file", layout="wide")
OUT = Path(st.sidebar.text_input("Results folder", str(Path(__file__).resolve().parents[1] / "outputs")))

CAVEAT = ("Research demo on public data. Scores rank vessels against two public proxies, sanctions designation and "
          "Port State Control detention. They are not loss probabilities, not underwriting advice and not a "
          "sanctions determination. Non-commercial data licences apply.")
from hyperion.vessel_story import SHOWN_TASKS as TASKS  # noqa: E402  sanctions and 6-month detention
from hyperion.labels import LABELS  # noqa: E402


def ordinal(x):
    n = int(round(x))
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


@st.cache_data
def load(out):
    scores = pd.read_csv(out / "scores.csv", dtype={"imo": str})
    ev = pd.read_csv(out / "evidence_events.csv", dtype={"imo": str}) if (out / "evidence_events.csv").exists() else pd.DataFrame()
    metrics = json.loads((out / "metrics.json").read_text())
    return scores, ev, metrics


if not (OUT / "scores.csv").exists():
    st.error("No results found. Run python run_all.py first, or point the sidebar to the results folder.")
    st.stop()
scores, events, metrics = load(OUT)
st.title("HYPERION vessel risk file")
st.warning(CAVEAT)
tab_live, tab_file, tab_port, tab_card = st.tabs(["Live lookup (MMSI or IMO)", "Scored population", "Portfolio screen", "Model card"])

with tab_live:
    from hyperion import pdf as pdfmod
    from hyperion.live import Scorer

    @st.cache_resource
    def get_scorer(root):
        return Scorer(Path(root))

    c1, c2, c3 = st.columns([2, 2, 1])
    mmsi = c1.text_input("MMSI (9 digits)", "")
    imo_q = c2.text_input("or IMO (7 digits)", "")
    offline = c3.checkbox("Cached data only", value=os.environ.get("HYPERION_OFFLINE") == "1")
    if st.button("Build vessel file", type="primary") and (mmsi or imo_q):
        with st.spinner("Fetching AIS, radar, news and weather, then scoring"):
            try:
                st.session_state["live"] = get_scorer(str(OUT.parent)).lookup(
                    imo=imo_q or None, mmsi=mmsi or None, offline=offline)
            except SystemExit as exc:
                st.error(str(exc))
    r = st.session_state.get("live")
    if r and not r.get("found"):
        st.info(r["message"])
    elif r:
        st.subheader(f"{r.get('name') or ''}  IMO {r['imo']}  flag {r.get('flag') or 'unknown'}")
        st.caption(f"MMSI {', '.join(r.get('mmsis') or [])}. As of {r['as_of']}. Built in {r['seconds']} s.")
        st.markdown("### 1. Verified history")
        hist = pd.DataFrame(r.get("history") or [])
        if len(hist):
            st.dataframe(hist.rename(columns={"group": "Area", "item": "Item", "value": "This vessel", "source": "Source"}),
                         hide_index=True, use_container_width=True)
        st.markdown("### 2. Why the models rank this vessel here")
        for task, title in TASKS.items():
            s = r["scores"].get(task, {})
            if "score" in s:
                b = s.get("band") or {}
                st.markdown(f"**{title}: {b.get('band', '')}.** {b.get('note', '')}")
                for line in s.get("reasons") or []:
                    st.markdown(f"- {line}")
        st.markdown("### 3. Scores")
        cols = st.columns(2)
        for col, (task, title) in zip(cols, TASKS.items()):
            s = r["scores"].get(task, {})
            with col:
                st.markdown(f"**{title}**")
                if "score" not in s:
                    st.write(s.get("status", "not scored") + (f", first designation {s['first_designation']}" if s.get("first_designation") else ""))
                    continue
                st.metric("Rank in population", f"{ordinal(s['percentile'])} percentile")
                st.table(pd.DataFrame([{"Signal": LABELS.get(d["feature"], d["feature"]), "This vessel": d["value"],
                                        "Population median": d["population_median"]} for d in s["drivers"]]).astype(str))
        pos = pd.DataFrame(r["positions"])
        if len(pos):
            pos["color"] = pos.kind.map({"Port visit": "#2b6cb0", "AIS gap start": "#c05621"})
            st.markdown("**Port visits (blue) and AIS gap starts (orange), last 12 months**")
            st.map(pos, latitude="lat", longitude="lon", color="color", size=20000)
        e1, e2 = st.columns(2)
        with e1:
            st.markdown("**Radar checks at AIS gaps**")
            sar = [x for x in r.get("sar_checks") or [] if x.get("detections") is not None]
            st.dataframe(pd.DataFrame(sar)[["gap_start", "gap_end", "detections"]] if sar else pd.DataFrame(), hide_index=True)
            st.markdown("**Wind at the longest gaps (ERA5)**")
            st.dataframe(pd.DataFrame(r.get("weather_at_gaps") or []), hide_index=True)
        with e2:
            st.markdown("**Dated evidence**")
            st.dataframe(pd.DataFrame(r.get("evidence") or []), hide_index=True)
            st.markdown("**News mentions (GDELT)**")
            st.dataframe(pd.DataFrame(r.get("news") or []), hide_index=True)
        if r.get("data_gaps"):
            st.caption("Data gaps: " + ", ".join(LABELS.get(g, g) for g in r["data_gaps"]))
        st.download_button("Download vessel risk file (PDF)", pdfmod.render(r), f"hyperion_{r['imo']}.pdf", "application/pdf")

with tab_file:
    q = st.text_input("IMO number or vessel name", "")
    names = scores.drop_duplicates("imo")[["imo", "name"]]
    hits = names[names.imo.str.contains(q, case=False) | names.name.fillna("").str.contains(q, case=False)] if q else names.head(0)
    if q and hits.empty:
        st.info("Not in the scored population. An absent vessel has no score, which is not a clean record.")
    if len(hits):
        imo = st.selectbox("Vessel", hits.imo, format_func=lambda i: f"{i}  {names.set_index('imo').name.get(i, '')}")
        rows = scores[scores.imo == imo]
        cols = st.columns(2)
        for col, (task, title) in zip(cols, TASKS.items()):
            r = rows[rows.task == task]
            with col:
                st.subheader(title)
                if r.empty:
                    st.write("Not in this model's population (sanctions model covers tankers only).")
                    continue
                r = r.iloc[0]
                pop = scores[scores.task == task]
                st.metric("Rank in population", f"{ordinal(r.percentile)} percentile",
                          help="Share of scored vessels with a lower model score.")
                st.caption(f"Model score {r.score:.3f} at {r.cutoff}. Held-out AUC "
                           f"{(metrics[task].get('test_time_forward') or {}).get('roc_auc', float('nan')):.3f}.")
                drivers = [d["feature"] for d in metrics[task].get("permutation_importance", [])[:8]]
                lines = []
                for f in drivers:
                    if f not in r or pd.isna(r[f]):
                        lines.append({"Signal": LABELS.get(f, f), "This vessel": "no data", "Population median": ""})
                        continue
                    if f == "flag_at_t":
                        lines.append({"Signal": LABELS[f], "This vessel": r[f], "Population median": ""})
                        continue
                    med = pop[f].median()
                    lines.append({"Signal": LABELS.get(f, f), "This vessel": round(float(r[f]), 2),
                                  "Population median": round(float(med), 2) if pd.notna(med) else ""})
                st.table(pd.DataFrame(lines).astype(str))
        st.subheader("Dated evidence")
        e = events[events.imo == imo] if len(events) else events
        if e.empty:
            st.write("No dated detention or sanction record found in the sources used. Absence is not proof of a clean record.")
        else:
            st.dataframe(e.sort_values("date"), hide_index=True)
        r0 = rows.iloc[0]
        missing = [LABELS.get(c, c) for c in LABELS if c in r0 and pd.isna(r0[c])]
        if missing:
            st.caption("Data gaps for this vessel: " + ", ".join(missing))
        if not int(r0.get("gfw_matched", 0)):
            st.caption("No AIS identity match in Global Fishing Watch, so movement signals are missing.")

with tab_port:
    task = st.radio("Model", list(TASKS), format_func=TASKS.get, horizontal=True)
    p = scores[scores.task == task].sort_values("score", ascending=False)
    flags = sorted(p.flag_at_t.dropna().unique())
    pick = st.multiselect("Flag at scoring date", flags)
    if pick:
        p = p[p.flag_at_t.isin(pick)]
    show = p[["imo", "name", "flag_at_t", "age_years", "percentile", "score", "n_gaps_24h", "n_watch_port_visits",
              "owner_peers_sanctioned"]].rename(columns=LABELS)
    st.dataframe(show.head(200), hide_index=True)
    st.download_button("Download ranked list (CSV)", p.to_csv(index=False), f"hyperion_{task}_ranked.csv")

with tab_card:
    for task, title in TASKS.items():
        m = metrics.get(task)
        if not m:
            continue
        st.subheader(title)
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
        abl = {k.replace("ablation_", ""): v.get("roc_auc") for k, v in m.items() if k.startswith("ablation_")}
        if abl:
            st.caption("Ablation AUCs: " + ", ".join(f"{k} {v:.3f}" for k, v in abl.items() if v is not None))
    if (OUT / "REPORT.md").exists():
        with st.expander("Full report"):
            st.markdown((OUT / "REPORT.md").read_text())
