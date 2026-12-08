"""Time live vessel-file builds against the 60-second target (proposal O3).

Usage:  python tools/time_lookup.py --n 10          (random scored vessels, live GFW calls)
        python tools/time_lookup.py --imo 9123456 9234567
Writes outputs/timing.csv and prints median, 90th percentile and share under 60 s.
Each lookup makes about 10 to 15 GFW calls through the shared rate limiter.
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hyperion.live import Scorer  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--n", type=int, default=10)
ap.add_argument("--imo", nargs="*")
ap.add_argument("--offline", action="store_true", help="cached data only (times the scoring, not the fetch)")
a = ap.parse_args()
sc = Scorer(ROOT)
imos = a.imo or pd.read_csv(ROOT / "outputs/scores.csv", dtype={"imo": str}).imo.drop_duplicates().sample(a.n, random_state=7).tolist()
rows = []
for i in imos:
    r = sc.lookup(imo=i, offline=a.offline)
    rows.append({"imo": i, "found": r.get("found"), "seconds": r.get("seconds")})
    print(i, r.get("found"), r.get("seconds"), "s", flush=True)
df = pd.DataFrame(rows)
df.to_csv(ROOT / "outputs/timing.csv", index=False)
t = df.seconds.dropna()
print(f"\nVessel files built: {len(t)}. Median {t.median():.1f} s, 90th percentile {t.quantile(.9):.1f} s, "
      f"under 60 s: {(t < 60).mean():.0%}. Mode: {'cached' if a.offline else 'live'}.")
