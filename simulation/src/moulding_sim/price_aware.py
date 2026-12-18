"""Does price-aware timing lower the energy bill? PRED-MO against PRED-MO-P on held-out scenarios.

PRED-MO-P reuses PRED-MO's tuned settings and adds two untuned rules for peak-price hours
(price >= 120 EUR/MWh): an idle press switches off at once, and PM is brought forward when the
predicted risk reaches 70 % of the PM threshold. Both policies run on the same seeds (common random
numbers); the table reports PRED-MO-P minus PRED-MO.

Usage: python -m moulding_sim.price_aware [--seeds 100-199] [--scenarios base,high,harsh] [--workers 8]
Writes results/price_aware_runs.csv, results/price_aware.csv and results/price_aware.md.
"""

from __future__ import annotations

import argparse

import pandas as pd

from . import experiments as ex

KPIS = ("eur_per_1000_good", "press_eur_per_mwh", "kwh_per_1000_good", "lead_time_h", "on_time_rate",
        "maintenance_h", "pm_events", "oee")


def markdown(t: pd.DataFrame, means: pd.DataFrame) -> str:
    out = ["PRED-MO-P minus PRED-MO (paired over common seeds; * = p < 0.05).", "",
           "| scenario | KPI | PRED-MO | PRED-MO-P | change | 95 % CI | p |", "|---|---|---|---|---|---|---|"]
    for _, r in t.iterrows():
        a, b = means.loc[(r.scenario, "PRED-MO"), r.kpi], means.loc[(r.scenario, "PRED-MO-P"), r.kpi]
        star = "*" if r.p_value < 0.05 else ""
        out.append(f"| {r.scenario} | {r.kpi} | {a:.4g} | {b:.4g} | {r['rel_change_%']:+.2f} %{star} | "
                   f"±{r.ci:.3g} | {r.p_value:.3g} |")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=ex._seeds, default=ex.TEST_SEEDS)
    ap.add_argument("--scenarios", default="base,high,harsh")
    ap.add_argument("--workers", type=int, default=None)
    a = ap.parse_args()
    tuned = ex.load_settings("tuned")
    specs = [{"name": "PRED-MO", **tuned}, {"name": "PRED-MO-P", **tuned}]
    df = ex.run_grid(specs, a.scenarios.split(","), a.seeds, a.workers)
    df.to_csv(ex.RESULTS / "price_aware_runs.csv", index=False)
    order = {sc: i for i, sc in enumerate(a.scenarios.split(","))}
    t = pd.concat([ex.paired_vs(df, "PRED-MO", "PRED-MO-P", k) for k in KPIS])
    t = t.sort_values("scenario", key=lambda s: s.map(order), kind="stable").reset_index(drop=True)
    t.to_csv(ex.RESULTS / "price_aware.csv", index=False)
    md = markdown(t, df.groupby(["scenario", "policy"])[list(KPIS)].mean())
    (ex.RESULTS / "price_aware.md").write_text(md + "\n")
    print(md)


if __name__ == "__main__":
    main()
