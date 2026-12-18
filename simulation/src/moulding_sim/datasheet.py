"""Issue #9: do the conclusions hold with press power from datasheets?

Public measurements put the average running power of 80-260 t presses at roughly half the model's
busy power (14 / 24 / 38 kW), which matches connected load (docs/PARAMETER_SOURCES.md). This run
halves busy power (7 / 12 / 19 kW; warm-up follows busy power, idle power stays) at base demand and
compares FCFS, SETUP+PM and PRED-MO with their tuned settings frozen, on the 100 held-out seeds.

Usage: python -m moulding_sim.datasheet [--seeds 100-199] [--workers 8]
Writes results/datasheet_runs.csv, results/datasheet.csv and results/datasheet.md.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import pandas as pd

from . import experiments as ex
from .config import SCENARIOS
from .model import simulate

SCALE = 0.5
BASE = SCENARIOS["base"]
DATASHEET = BASE.with_(name="datasheet", power=replace(BASE.power, press_busy_scale=SCALE))
KPIS = ("lead_time_h", "on_time_rate", "kwh_per_1000_good", "eur_per_1000_good", "press_kwh_per_kg",
        "maintenance_h", "escaped_ppm", "oee")


def _run(args) -> dict:
    spec, seed = args
    return {"policy": spec["name"], "scenario": "datasheet", "seed": seed,
            **simulate(ex.build_policy(spec), DATASHEET, seed)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=ex._seeds, default=ex.TEST_SEEDS)
    ap.add_argument("--workers", type=int, default=None)
    a = ap.parse_args()
    specs = [{"name": "FCFS"}, {"name": "SETUP+PM", **ex.load_settings("rule")},
             {"name": "PRED-MO", **ex.load_settings("tuned")}]
    with ProcessPoolExecutor(a.workers, initializer=ex._init_worker) as pool:
        df = pd.DataFrame(list(pool.map(_run, [(sp, s) for sp in specs for s in a.seeds], chunksize=4)))
    df.to_csv(ex.RESULTS / "datasheet_runs.csv", index=False)
    t = pd.concat([ex.paired_vs(df, b, "PRED-MO", k) for b in ("FCFS", "SETUP+PM") for k in KPIS])
    t.to_csv(ex.RESULTS / "datasheet.csv", index=False)
    means = df.groupby("policy", sort=False)[list(KPIS)].mean()
    out = [f"Base demand with press busy power x {SCALE} ({len(a.seeds)} seeds). Means per policy:", "",
           means.round(3).to_markdown(), "",
           "PRED-MO minus baseline (paired over common seeds; * = p < 0.05):", "",
           "| baseline | KPI | change | p |", "|---|---|---|---|"]
    out += [f"| {r.baseline} | {r.kpi} | {r['rel_change_%']:+.2f} %{'*' if r.p_value < 0.05 else ''} | {r.p_value:.3g} |"
            for _, r in t.iterrows()]
    (ex.RESULTS / "datasheet.md").write_text("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
