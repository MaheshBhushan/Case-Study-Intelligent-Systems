"""Live demo: one randomised 12-week scenario, all five policies, KPI table in under a minute.

  python -m moulding_sim.demo                      # base demand, seed 100
  python -m moulding_sim.demo --scenario high --seed 123 --trace 5

--trace N prints the first N press dispatch decisions of PRED-MO with every candidate's score
terms, so the weighted multi-objective rule can be explained on real numbers.
"""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter

from .config import FAILURE_LABEL, SCENARIOS
from .experiments import RESULTS, build_policy
from .model import Factory
from .policies import Predictive

COLS = [("lead_time_h", "lead time h", "{:.1f}"), ("on_time_rate", "on time", "{:.1%}"),
        ("kwh_per_1000_good", "kWh/1k good", "{:.2f}"), ("eur_per_1000_good", "EUR/1k good", "{:.3f}"),
        ("oee", "OEE", "{:.3f}"), ("escaped_ppm", "escaped ppm", "{:.0f}"),
        ("failures", "failures", "{:.0f}"), ("pm_events", "PM stops", "{:.0f}"),
        ("maintenance_h", "maint. h", "{:.0f}")]


class TracedPredictive(Predictive):
    """PRED-MO that records its first `limit` press dispatch decisions from minute `start` on.

    Each decision is a dict: day, press, mould, and one row per candidate order with its score terms.
    """

    def __init__(self, *a, limit: int = 0, start: float = 0.0, **kw):
        super().__init__(*a, **kw)
        self.limit, self.start = limit, start
        self.decisions: list[dict] = []

    def select(self, queue, m, now):
        job = super().select(queue, m, now)
        if len(self.decisions) < self.limit and now >= self.start and m.moulding and len(queue) > 1:
            st = m.st.name
            risk = self.risks(m, queue) if self.w_risk else [0.0] * len(queue)
            rows = []
            for j, r in zip(queue, risk):
                slack = (j.due - now - j.remaining_work(st)) / 1440
                setup = m.setup_time(j.product)
                score = (self.w_due * slack + self.w_setup * setup / 255
                         + self.w_spt * j.proc[st] / 1440 + self.w_risk * r)
                rows.append({"product": j.product.name, "slack_d": slack, "setup_min": setup,
                             "proc_d": j.proc[st] / 1440, "risk": float(r), "score": score,
                             "chosen": j is job})
            self.decisions.append({"day": now / 1440, "press": m.name,
                                   "mould": m.mould.name if m.mould else "none", "candidates": rows})
        return job


def print_decision(d: dict) -> None:
    print(f"\nday {d['day']:5.1f}  {d['press']} (mould {d['mould']}) chooses among "
          f"{len(d['candidates'])} orders:")
    print(f"  {'product':<16}{'slack d':>9}{'setup min':>11}{'proc d':>8}{'risk':>7}{'score':>8}")
    for c in d["candidates"]:
        mark = "  <- chosen" if c["chosen"] else ""
        print(f"  {c['product']:<16}{c['slack_d']:9.1f}{c['setup_min']:11.0f}{c['proc_d']:8.2f}"
              f"{c['risk']:7.3f}{c['score']:8.3f}{mark}")


def run_all(sc, seed: int, predmo=None, factory_cls=Factory) -> list[tuple]:
    """Run the five policies on one scenario (common random numbers).

    `predmo(risk_model, tuned_params)` builds the PRED-MO policy, e.g. a TracedPredictive.
    Returns [(name, kpis, failure-mode Counter, run seconds, factory)].
    """
    rule = json.loads((RESULTS / "rule.json").read_text())["params"]
    tuned = json.loads((RESULTS / "tuned.json").read_text())["params"]
    specs = [{"name": "FCFS"}, {"name": "SPT"}, {"name": "SETUP"}, {"name": "SETUP+PM", **rule},
             {"name": "PRED-MO", **tuned}]
    out = []
    for spec in specs:
        t = time.perf_counter()
        pol = build_policy(spec)
        if spec["name"] == "PRED-MO" and predmo is not None:
            pol = predmo(pol.risk_model, tuned)
        f = factory_cls(sc, pol, seed)
        k = f.run()
        modes = Counter(x.mode for x in f.failures if sc.warmup <= x.time <= sc.horizon)
        out.append((spec["name"], k, modes, time.perf_counter() - t, f))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="base", choices=list(SCENARIOS))
    ap.add_argument("--seed", type=int, default=100)
    ap.add_argument("--trace", type=int, default=0)
    a = ap.parse_args()
    sc = SCENARIOS[a.scenario]
    tuned = json.loads((RESULTS / "tuned.json").read_text())["params"]
    print(f"Scenario '{a.scenario}', seed {a.seed}: orders every {sc.interarrival:.0f} min on average, "
          f"KPIs from week {sc.warmup / 10080:.0f} to week {sc.horizon / 10080:.0f}.")
    print("PRED-MO tuned settings: " + ", ".join(f"{k}={v:.3g}" for k, v in tuned.items()))

    results = run_all(sc, a.seed, lambda risk, p: TracedPredictive(risk, limit=a.trace, **p))
    for d in results[-1][4].policy.decisions:
        print_decision(d)

    w = 11
    print("\n" + f"{'policy':<10}" + "".join(f"{h:>{w + 2}}" for _, h, _ in COLS) + f"{'run s':>8}")
    for name, k, _, secs, _ in results:
        print(f"{name:<10}" + "".join(f"{fmt.format(k[c]):>{w + 2}}" for c, _, fmt in COLS) + f"{secs:8.1f}")

    print("\nBreakdowns by failure mode (KPI window):")
    for name, _, modes, _, _ in results:
        print(f"  {name:<10}" + ", ".join(f"{FAILURE_LABEL[m]} {n}" for m, n in modes.most_common()))
    print("\nOne seed is one scenario; the claims in results/summary.md use 100 held-out seeds and paired tests.")


if __name__ == "__main__":
    main()
