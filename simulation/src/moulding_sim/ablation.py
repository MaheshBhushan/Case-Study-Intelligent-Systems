"""Ablation of PRED-MO: which of its parts produce the gains?

Variants, all with PRED-MO's tuned settings, on the held-out seeds of base, high and harsh demand:
  PRED-MO            the full policy
  no-PM              no predictive maintenance (pm_threshold = inf): reactive repairs only
  no-risk-dispatch   w_risk = 0: failure risk left out of the dispatch score
  rule-PM-instead    PRED-MO dispatch, but SETUP+PM's wear rule decides maintenance instead of the risk model

Usage: python -m moulding_sim.ablation [--seeds 100-199] [--workers 8]
Writes results/ablation_runs.csv and results/ablation_summary.csv.
"""

from __future__ import annotations

import argparse
import math
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field

import pandas as pd

from . import experiments as ex
from .config import SCENARIOS
from .model import simulate
from .policies import Predictive, RulePM

VARIANTS = ("PRED-MO", "no-PM", "no-risk-dispatch", "rule-PM-instead")
ABL_SCENARIOS = ("base", "high", "harsh")


@dataclass
class RulePMInstead(Predictive):
    """PRED-MO dispatch and idle shutdown; maintenance by the tuned wear rule."""

    rule: RulePM = field(default_factory=RulePM)

    def wants_pm(self, m, job):
        return self.rule.wants_pm(m, job)


def variant(name: str, tuned: dict, rule: dict):
    risk = ex._risk or ex.RiskModel()
    if name == "no-PM":
        return Predictive(risk, **{**tuned, "pm_threshold": math.inf})
    if name == "no-risk-dispatch":
        return Predictive(risk, **{**tuned, "w_risk": 0.0})
    if name == "rule-PM-instead":
        return RulePMInstead(risk, rule=RulePM(**rule), **tuned)
    return Predictive(risk, **tuned)


def _run(args) -> dict:
    name, sc, seed = args
    pol = variant(name, ex.load_settings("tuned"), ex.load_settings("rule"))
    return {"policy": name, "scenario": sc, "seed": seed, **simulate(pol, SCENARIOS[sc], seed)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=ex._seeds, default=ex.TEST_SEEDS)
    ap.add_argument("--workers", type=int, default=None)
    a = ap.parse_args()
    jobs = [(v, sc, s) for v in VARIANTS for sc in ABL_SCENARIOS for s in a.seeds]
    with ProcessPoolExecutor(a.workers, initializer=ex._init_worker) as pool:
        df = pd.DataFrame(list(pool.map(_run, jobs, chunksize=4)))
    df.to_csv(ex.RESULTS / "ablation_runs.csv", index=False)
    summary = ex.summarise(df)
    summary.to_csv(ex.RESULTS / "ablation_summary.csv")
    print(summary[["lead_time_h", "kwh_per_1000_good", "failures", "pm_events", "maintenance_h"]].round(2))


if __name__ == "__main__":
    main()
