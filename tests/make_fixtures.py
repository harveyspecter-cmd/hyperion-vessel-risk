"""Generate FIXTURE data that only tests that the code runs end to end.

Everything written here is invented. Its metrics mean nothing and must never
be reported. Usage: python tests/make_fixtures.py <folder>; then
python run_all.py --root <folder> --offline --skip-gfw
"""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np

root = Path(sys.argv[1]); rng = np.random.default_rng(1)
raw = root / "data/raw"; cache = root / "data/gfw_cache"; raw.mkdir(parents=True, exist_ok=True)
N = 1500
flags = ["PA", "LR", "MH", "SG", "IN", "CM", "GA", "KM"]


def d(base, days):
    return (base + timedelta(days=int(days))).isoformat()


psc, det, mar = [], [], []
owners = [f"FIXTURE OWNER {i}" for i in range(300)]
for i in range(N):
    imo = str(9000000 + i)
    tanker = rng.random() < 0.5
    age = int(rng.integers(1, 30))
    risky = rng.random() < (0.05 + 0.25 * tanker * (age > 15))
    v = {"id": f"v{i}", "schema": "Vessel", "properties": {
        "imoNumber": [imo], "name": [f"FIXTURE {i}"], "type": ["Oil tanker" if tanker else "Bulk carrier"],
        "buildDate": [str(2024 - age)], "grossRegisteredTonnage": [str(int(rng.integers(5000, 150000)))]}}
    psc.append(v)
    if risky and tanker and rng.random() < 0.7:
        mar.append(dict(v, id=f"m{i}"))
        mar.append({"id": f"s{i}", "schema": "Sanction", "properties": {
            "entity": [f"m{i}"], "startDate": [d(date(2023, 1, 1), rng.integers(0, 1250))], "authority": ["FIXTURE"]}})
    if rng.random() < (0.08 + 0.2 * (age > 20)):
        det.append(dict(v, id=f"d{i}"))
        for k in range(int(rng.integers(1, 3))):
            det.append({"id": f"dt{i}_{k}", "schema": "Sanction", "properties": {
                "entity": [f"d{i}"], "startDate": [d(date(2022, 1, 1), rng.integers(0, 1700))]}})
    o = owners[int(rng.integers(0, 300))]
    gaps = []
    for k in range(int(rng.poisson(6 if risky else 1))):
        st = date(2022, 1, 1) + timedelta(days=int(rng.integers(0, 1700)))
        h = float(rng.exponential(30)); la, lo = float(rng.uniform(-10, 30)), float(rng.uniform(50, 100))
        gaps.append({"id": f"gap{i}_{k}", "start": st.isoformat(), "end": (st + timedelta(hours=h)).isoformat()[:10],
                     "gap": {"duration_hours": h, "intentional_disabling": bool(rng.random() < 0.5),
                             "positions_per_day_sat_reception": float(rng.uniform(5, 200)),
                             "off_position": {"lat": la, "lon": lo}, "on_position": {"lat": la + 0.3, "lon": lo + 0.3}}})
    sar = [{"gap_id": g["id"], "gap_start": g["start"], "gap_end": g["end"], "status": "ok",
            "detections": int(rng.poisson(2 if risky else 0.3))} for g in gaps if g["gap"]["duration_hours"] >= 12]
    news = {"query": "fixture", "n": 0, "truncated": False, "articles": [
        {"date": d(date(2022, 1, 1), rng.integers(0, 1700)).replace("-", ""), "title": "FIXTURE headline",
         "adverse": bool(rng.random() < (0.5 if risky else 0.1))} for _ in range(int(rng.poisson(3 if risky else 0.5)))]}
    pv = [{"start": d(date(2022, 1, 1), rng.integers(0, 1700)), "port_visit": {"intermediate_anchorage": {
          "flag": ("RUS" if risky and rng.random() < 0.4 else rng.choice(["IND", "SGP", "CHN", "ARE"]))}}}
          for _ in range(int(rng.poisson(20)))]
    for p_ in pv:
        p_["port_visit"]["intermediate_anchorage"].update({"lat": float(rng.uniform(0, 25)), "lon": float(rng.uniform(55, 95)),
                                                         "name": "FIXTURE PORT"})
    ident = {"self_reported_info": [{"id": f"g{i}a", "ssvid": str(419000000 + i), "flag": rng.choice(flags), "ship_name": f"FIXTURE {i}",
                                     "transmission_date_from": "2019-01-01", "transmission_date_to": "2023-06-01"},
                                    {"id": f"g{i}b", "flag": rng.choice(flags[5:] if risky else flags[:5]),
                                     "ship_name": f"FIXTURE {i}{' X' if risky else ''}",
                                     "transmission_date_from": "2023-06-02", "transmission_date_to": None}],
             "registry_owners": [{"name": o, "date_from": "2018-01-01", "date_to": None}],
             "combined_sources_info": [{"ship_types": [{"name": "TANKER" if tanker else "CARGO"}]}]}
    vd = cache / imo; vd.mkdir(parents=True, exist_ok=True)
    (vd / "identity.json").write_text(json.dumps(ident))
    (vd / "gaps.json").write_text(json.dumps(gaps))
    (vd / "port_visits.json").write_text(json.dumps(pv))
    (vd / "sar.json").write_text(json.dumps(sar))
    enc = [{"start": d(date(2022, 1, 1), rng.integers(0, 1700)) + "T00:00:00Z"} for _ in range(int(rng.poisson(2 if risky else 0.2)))]
    for e in enc:
        e["end"] = e["start"][:10] + "T08:00:00Z"
    (vd / "encounters.json").write_text(json.dumps(enc))
    (vd / "loitering.json").write_text(json.dumps({"_error": "FixtureNoCoverage"}))
    if rng.random() < 0.9:  # some vessels without news, as in a partial real run
        (vd / "news.json").write_text(json.dumps(news))

# Fixture companies and dated vessel-to-company links, as in the Tokyo MoU exports.
cos = [{"id": f"co{k}", "schema": "Company", "properties": {"name": [f"FIXTURE CO {k}"], "imoNumber": [str(5000000 + k)],
        "mainCountry": ["in" if k % 7 == 0 else "sg"]}} for k in range(120)]
psc += cos; det += cos
for i in range(N):
    k = int(rng.integers(0, 120))
    insp = d(date(2025, 11, 2), rng.integers(0, 365))
    psc.append({"id": f"l{i}", "schema": "UnknownLink", "properties": {"subject": [f"v{i}"], "object": [f"co{k}"],
                "role": ["Company"], "date": [insp]}})
    # Some latest inspections end in detention, more often for old ships and weak companies.
    if rng.random() < 0.04 + 0.08 * (k % 5 == 0) + 0.06 * (psc[i]["properties"]["buildDate"][0] < "2004"):
        det.append(dict(psc[i], id=f"di{i}"))
        det.append({"id": f"dti{i}", "schema": "Sanction", "properties": {"entity": [f"di{i}"], "startDate": [insp]}})
        det.append({"id": f"dl{i}", "schema": "UnknownLink", "properties": {"subject": [f"di{i}"], "object": [f"co{k}"],
                    "role": ["Company"], "date": [insp]}})
mar += [dict(cos[k], id=f"mco{k}") for k in range(0, 120, 15)]
mar += [{"id": f"cs{k}", "schema": "Sanction", "properties": {"entity": [f"mco{k}"], "startDate": ["2024-06-01"]}}
        for k in range(0, 120, 15)]

for name, rows in [("tokyo_mou_psc", psc), ("tokyo_mou_detention", det), ("maritime", mar)]:
    with open(raw / f"{name}.entities.ftm.json", "w") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
# Fixture AIS presence frame: a random 70% of vessels seen each year, plus 200 tankers not in the Tokyo file.
fc = root / "data/fleet_cache"; fc.mkdir(parents=True, exist_ok=True)
import tomllib
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hyperion.fleet import sample_windows
_fc = tomllib.loads((Path(__file__).resolve().parents[1] / "config.toml").read_text())["fleet"]
_area = next(iter(_fc["areas"]))
for y in range(2022, 2027):
    rows = [{"imo": str(9000000 + i), "vessel_type": "cargo", "flag": "PAN", "ship_name": f"FIXTURE {i}", "vessel_id": f"g{i}a"}
            for i in range(N) if rng.random() < 0.7]
    wins = sample_windows(y, _fc["sample_days_per_year"], _fc["window_days"])
    for half, (s_, _) in enumerate((wins[2], wins[14])):
        (fc / f"{y}_{s_}_{_area}.json").write_text(json.dumps(rows if half == 0 else rows[::2]))
    # A stale file from other settings, which a cached run must ignore.
    (fc / f"{y}_{y}-03-01_old_area.json").write_text(json.dumps(rows[:50]))
_areas = list(_fc["areas"])
_new = _areas[6] if len(_areas) > 6 else _areas[-1]
for y in range(2022, 2027):
    wins = sample_windows(y, _fc["sample_days_per_year"], _fc["window_days"])
    rows = [{"imo": str(9800000 + j), "vessel_type": "cargo", "flag": "CMR" if j % 9 == 0 else "LBR",
             "ship_name": f"FRAME ONLY {j}", "vessel_id": f"fo{j}"} for j in range(200) if rng.random() < 0.8]
    (fc / f"{y}_{wins[5][0]}_{_new}__onf.json").write_text(json.dumps(rows))  # seen only through the extra filter
eu_rows = []
for j in range(200):
    vd = cache / str(9800000 + j); vd.mkdir(parents=True, exist_ok=True)
    risky_j = j % 9 == 0
    (vd / "gaps.json").write_text(json.dumps([]))
    (vd / "port_visits.json").write_text(json.dumps([{"start": d(date(2023, 1, 1), rng.integers(0, 1200)),
        "port_visit": {"intermediate_anchorage": {"id": "ANCH_RU" if risky_j else f"ANCH_{j % 20}",
                                                  "flag": "RUS" if risky_j else "TUR", "lat": 44.7, "lon": 37.8}}}
        for _ in range(int(rng.poisson(10)))]))
    (vd / "encounters.json").write_text(json.dumps([]))
    (vd / "loitering.json").write_text(json.dumps([{"start": d(date(2023, 1, 1), rng.integers(0, 1200)) + "T00:00:00Z",
        "end": d(date(2023, 1, 1), 0) + "T00:00:00Z", "position": {"lat": 36.5 if risky_j else 40.0, "lon": 22.8}}
        for _ in range(int(rng.poisson(3 if risky_j else 0.5)))]))
    if risky_j and rng.random() < 0.8:
        eu_rows.append((f"FRAME ONLY {j}", str(9800000 + j), (date(2023, 6, 1) + timedelta(days=int(rng.integers(0, 1200)))).strftime("%d.%m.%Y")))
    (vd / "identity.json").write_text(json.dumps({"self_reported_info": [{"id": f"fo{j}", "flag": "LBR",
        "transmission_date_from": "2020-01-01", "transmission_date_to": None}],
        "registry_info": [{"tonnage_gt": float(rng.integers(5000, 160000))}],
        "combined_sources_info": [{"ship_types": [{"name": "TANKER"}]}]}))
# Fixture UK list: a title row, then the header, then ship rows.
import csv as _csv
with open(raw / "uk_sanctions_list.csv", "w", newline="") as fh:
    w = _csv.writer(fh)
    w.writerow(["Report Date: FIXTURE"])
    w.writerow(["Unique ID", "Name 6", "Regime Name", "Designation Type", "Date Designated", "IMO number"])
    for i in range(N):
        if rng.random() < 0.08:
            w.writerow([f"RUS{i}", f"FIXTURE {i}", "Russia", "Ship",
                        (date(2023, 1, 1) + timedelta(days=int(rng.integers(0, 1300)))).strftime("%d/%m/%Y"), str(9000000 + i)])
html = "<html><body><table><tr><th>Vessel name</th><th>IMO number</th><th>Date of application</th></tr>" + "".join(
    f"<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>" for a, b, c in eu_rows) + "</table></body></html>"
(raw / "eu_dma_vessels.html").write_text(html)
print("FIXTURE data written to", root)
