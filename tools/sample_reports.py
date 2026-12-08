"""Build PDF vessel files for a pilot sample (5 to 10 vessels chosen by the underwriter).

Usage:  python tools/sample_reports.py 9123456 9234567 ...
Writes outputs/sample_reports/hyperion_<IMO>.pdf and an index CSV with band and timing per vessel.
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hyperion import pdf  # noqa: E402
from hyperion.live import Scorer  # noqa: E402

out = ROOT / "outputs/sample_reports"; out.mkdir(parents=True, exist_ok=True)
sc = Scorer(ROOT); idx = []
for imo in sys.argv[1:]:
    r = sc.lookup(imo=imo)
    if not r.get("found"):
        idx.append({"imo": imo, "found": False}); print(imo, "no identity match"); continue
    (out / f"hyperion_{r['imo']}.pdf").write_bytes(pdf.render(r))
    row = {"imo": r["imo"], "name": r.get("name"), "found": True, "seconds": r["seconds"]}
    for t, s in r["scores"].items():
        row[f"{t}_band"] = (s.get("band") or {}).get("band", s.get("status"))
    idx.append(row); print(imo, "done", r["seconds"], "s")
pd.DataFrame(idx).to_csv(out / "index.csv", index=False)
print("Files in", out)
