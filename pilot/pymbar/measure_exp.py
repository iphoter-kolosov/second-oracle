"""Uncertainty of exp(..., is_timeseries=True) on correlated work values: released code vs a copy with one change.

    python measure_exp.py <dir with original pymbar> <dir with changed pymbar>
"""

import json
import subprocess
import sys

CHILD = """
import sys, json, numpy as np
sys.path.insert(0, sys.argv[1])
from pymbar import other_estimators as oe, testsystems
def work(seed):
    return testsystems.correlated_timeseries_example(N=10000, tau=10.0, seed=seed).astype(np.float64)
one = oe.exp(work(1), is_timeseries=True)
row = {"Delta_f": float(one["Delta_f"]), "dDelta_f": float(one["dDelta_f"])}
if sys.argv[2] == "spread":
    row["spread_of_Delta_f_over_200_series"] = float(np.std([oe.exp(work(s), compute_uncertainty=False)["Delta_f"] for s in range(200)], ddof=1))
print(json.dumps(row))
"""


def run(package_dir: str, mode: str) -> dict:
    done = subprocess.run([sys.executable, "-B", "-c", CHILD, package_dir, mode], capture_output=True, text=True, check=True)
    return json.loads(done.stdout.strip().splitlines()[-1])


released, changed = run(sys.argv[1], "spread"), run(sys.argv[2], "one")
print("released code :", released)
print("changed copy  :", changed)
print(f"reported uncertainty is {released['dDelta_f'] / changed['dDelta_f']:.1f} times smaller in the changed copy")
