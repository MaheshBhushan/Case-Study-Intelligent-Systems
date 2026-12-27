"""Every number the 22 Dec deck and the READMEs state, computed from simulation/results and config.

The deck builder renders only these strings. tools/verify_numbers.py checks that each number in the
deck, the READMEs, RUN.md and the dashboard is one of them (or a structural number such as a date),
and that the results themselves recompute from the raw runs and reproduce from the code.

Run inside the simulation environment:  cd simulation && uv run python ../tools/claims.py
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from functools import cache
from pathlib import Path

import pandas as pd

WS = Path(__file__).resolve().parents[1]
SIM = WS / "simulation"
RES = SIM / "results"
sys.path.insert(0, str(SIM / "src"))

from moulding_sim import config

SCENARIOS = ("base", "high", "harsh")
MINUS = "\u2212"


def signed(v: float, nd: int = 1) -> str:
    """+2.5 / −2.5 with a typographic minus."""
    s = f"{v:+.{nd}f}"
    return s.replace("-", MINUS)


def p_text(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def span(lo: float, hi: float, nd: int = 1) -> str:
    return f"{lo:.{nd}f}–{hi:.{nd}f}"


@cache
def tables() -> dict[str, pd.DataFrame]:
    t = {n: pd.read_csv(RES / f"{n}.csv") for n in
         ("summary", "paired_tests", "sensitivity", "morris", "ablation_summary", "price_aware", "datasheet")}
    t["summary"] = t["summary"].set_index(["scenario", "policy"])
    t["datasheet_runs"] = pd.read_csv(RES / "datasheet_runs.csv")
    return t


def pair(base: str, kpi: str, sc: str, df: pd.DataFrame | None = None) -> pd.Series:
    df = tables()["paired_tests"] if df is None else df
    return df[(df.baseline == base) & (df.kpi == kpi) & (df.scenario == sc)].iloc[0]


@cache
def risk_metrics() -> dict[str, float]:
    """Held-out AI4I metrics of the risk model, with and without the engineered features.

    Repeats risk.train() (same split and forest) without overwriting the cached model in models/.
    """
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import f1_score, roc_auc_score
    from sklearn.model_selection import train_test_split

    from moulding_sim import risk
    X, y = risk.load_ai4i()
    out = {}
    for tag, cols in (("eng", slice(None)), ("raw", slice(0, len(risk.FEATURES)))):
        Xtr, Xte, ytr, yte = train_test_split(X[:, cols], y, test_size=0.25, stratify=y, random_state=0)
        rf = RandomForestClassifier(n_estimators=150, min_samples_leaf=2, class_weight="balanced_subsample",
                                    random_state=0).fit(Xtr, ytr)
        proba = rf.predict_proba(Xte)[:, 1]
        out[f"f1_{tag}"], out[f"auc_{tag}"] = f1_score(yte, proba >= 0.5), roc_auc_score(yte, proba)
    out["failure_rate"] = float(y.mean())
    return out


@cache
def n_tests() -> int:
    r = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q"], cwd=SIM, capture_output=True,
                       text=True, check=True)
    return sum(1 for line in r.stdout.splitlines() if "::" in line)


@cache
def claims() -> dict[str, str]:
    T = tables()
    S, C = T["summary"], {}
    tuned = json.loads((RES / "tuned.json").read_text())
    rule = json.loads((RES / "rule.json").read_text())
    p = tuned["params"]

    # ---- settings (the weights) ------------------------------------------------------------
    for k in ("w_due", "w_setup", "w_spt", "w_risk", "pm_threshold"):
        C[k] = f"{p[k]:.3f}"
    C["idle_off"] = f"{p['idle_off']:.1f}"
    C["wear_limit"] = f"{rule['params']['wear_limit']:.0f}"
    C["fouling_limit"] = f"{rule['params']['fouling_limit']:.1f}"
    from moulding_sim import optimize, sensitivity
    from moulding_sim.policies import PriceAware

    C["trials"], C["pareto_size"] = str(tuned["trials"]), str(tuned["pareto_size"])
    C["population"] = "16"  # optimize --population default, used for the committed tuned.json
    C["generations"] = str(tuned["trials"] // int(C["population"]))
    C["n_objectives"] = str(len(optimize.OBJECTIVES))
    C["train_seeds"] = f"{tuned['train_seeds'][0]}–{tuned['train_seeds'][-1]}"
    C["pm_vs_base_rate"] = f"{p['pm_threshold'] / risk_metrics()['failure_rate']:.0f}"
    C["score"] = (f"score = {C['w_due']}·slack + {C['w_setup']}·setup/255 + {C['w_spt']}·proc + "
                  f"{C['w_risk']}·risk")

    # ---- plant configuration (config.py) --------------------------------------------------------
    base = config.SCENARIOS["base"]
    C["n_presses"] = str(sum(c.count for c in config.PRESS_CLASSES))
    C["n_moulds"], C["n_products"] = str(len(config.MOULDS)), str(len(config.PRODUCTS))
    C["n_stations"] = str(len(config.STATIONS))
    C["n_policies"] = str(S.index.get_level_values("policy").nunique())
    C["press_classes"] = ", ".join(f"{c.count} × {c.tonnage} t {c.drive}" for c in config.PRESS_CLASSES)
    C["line_clearance"], C["mould_change"] = f"{base.setup.line_clearance:.0f}", f"{base.setup.mould_change:.0f}"
    C["mould_change_total"] = f"{base.setup.mould_change + base.setup.mould_heatup:.0f}"
    C["purge"] = f"{base.setup.purge:.0f}"
    C["setters"] = f"{base.crew.setters_day} per day shift, {base.crew.setters_night} at night"
    C["technicians"] = str(base.crew.technicians)
    C["repair_range_h"] = (f"{min(m for m, _ in config.REPAIR.values()) / 60:.0f}–"
                           f"{max(m for m, _ in config.REPAIR.values()) / 60:.0f}")
    C["camera_miss_pct"] = f"{100 * (1 - base.camera_detect):.0f}"
    C["camera_fr_pct"] = f"{100 * base.camera_false_reject:.1f}"
    C["drying_range"] = (f"{min(m.drying_min for m in config.MATERIALS.values()):.0f}–"
                         f"{max(m.drying_min for m in config.MATERIALS.values()):.0f}")
    C["copies_range"] = f"{min(m.copies for m in config.MOULDS.values())}–{max(m.copies for m in config.MOULDS.values())}"
    C["n_press_classes"] = str(len(config.PRESS_CLASSES))
    C["n_weights"] = "4"  # w_due, w_setup, w_spt, w_risk
    C["n_scenarios"] = str(len(config.SCENARIOS))
    C["qa_hold_h"] = f"{base.qa_hold[0] / 60:.0f}"
    C["hvac_kw"] = f"{base.power.hvac:.0f}"
    C["price_range"] = f"{min(config.PRICE_PROFILE)}–{max(config.PRICE_PROFILE)}"
    pa_pol = PriceAware(None)
    C["peak_price"], C["pm_early_pct"] = f"{pa_pol.peak_price:.0f}", f"{100 * pa_pol.pm_early:.0f}"
    peak = [h for h, v in enumerate(config.PRICE_PROFILE) if v >= pa_pol.peak_price]
    blocks, start = [], peak[0]
    for a, b in zip(peak, peak[1:] + [None]):
        if b != a + 1:
            blocks.append(f"{start:02d}–{a + 1:02d} h")
            start = b
    C["peak_hours"] = " and ".join(blocks)
    for name in ("repair_time", "pm_duration"):
        _, lo, hi, _ = sensitivity.PARAMS[name]
        C[f"sens_{name}_lo"], C[f"sens_{name}_hi"] = f"{lo:g}", f"{hi:g}"
    rows = [ln for ln in (SIM / "docs" / "PARAMETER_SOURCES.md").read_text().splitlines()
            if ln.startswith("| ") and ln.split("|")[1].strip().isdigit()]
    verdicts = [ln.rstrip(" |").rsplit("|", 1)[1].strip() for ln in rows]
    C["ps_rows"], C["ps_no_source"] = str(len(rows)), str(verdicts.count("no source found"))
    C["ps_consistent"], C["ps_high"], C["ps_low"] = (str(verdicts.count(v)) for v in ("consistent", "high", "low"))

    # ---- experiment design ------------------------------------------------------------------
    C["test_seeds"], C["n_seeds"] = "100–199", "100"
    C["n_tests"] = str(n_tests())
    for sc in ("low", "base", "high"):
        C[f"util_{sc}"] = f"{S.xs(sc).press_util.mean() * 100:.0f}"
    C["warmup_wk"], C["horizon_wk"] = (f"{config.SCENARIOS['base'].warmup / config.WEEK:.0f}",
                                       f"{config.SCENARIOS['base'].horizon / config.WEEK:.0f}")
    C["kpi_first_wk"] = str(int(C["warmup_wk"]) + 1)  # KPI window: weeks 4-12 after a 3-week warm-up

    # ---- 100 held-out seeds -----------------------------------------------------------------
    for sc in ("low", *SCENARIOS):
        for pol in S.xs(sc).index:
            r, key = S.loc[(sc, pol)], f"{sc}|{pol}"
            C[f"lead|{key}"] = f"{r.lead_time_h:.0f}"
            C[f"leadci|{key}"] = f"{r.lead_time_h_ci:.0f}"
            C[f"ontime|{key}"] = f"{r.on_time_rate * 100:.1f}"
            C[f"kwh|{key}"] = f"{r.kwh_per_1000_good:.1f}"
            C[f"eur|{key}"] = f"{r.eur_per_1000_good:.2f}"
            C[f"oee|{key}"] = f"{r.oee:.3f}"
            C[f"ppm|{key}"] = f"{r.escaped_ppm:.0f}"
            C[f"maint|{key}"] = f"{r.maintenance_h:.0f}"
            C[f"price|{key}"] = f"{r.press_eur_per_mwh:.0f}"
    kpis = ("lead_time_h", "on_time_rate", "kwh_per_1000_good", "eur_per_1000_good", "maintenance_h", "escaped_ppm")
    for sc in ("low", *SCENARIOS):
        for k in kpis:
            r = pair("SETUP+PM", k, sc)
            C[f"vsrule|{sc}|{k}"] = signed(r["rel_change_%"])
            C[f"vsrule_p|{sc}|{k}"] = p_text(r.p_value)
    # Ranges cover the scenarios the deck and README tables show: base, high, harsh.
    rel = lambda k, base="SETUP+PM", scs=SCENARIOS: [pair(base, k, s)["rel_change_%"] for s in scs]
    C["lead_gain_range"] = span(-max(rel("lead_time_h")), -min(rel("lead_time_h")))
    C["energy_gain_range"] = span(-max(rel("kwh_per_1000_good")), -min(rel("kwh_per_1000_good")))
    C["ppm_gain_range"] = span(-max(rel("escaped_ppm")), -min(rel("escaped_ppm")))
    m = rel("maintenance_h")
    C["maint_vs_rule_range"] = f"{signed(min(m))} % to {signed(max(m))} %"
    shown = list(SCENARIOS)
    sig = T["paired_tests"].query("baseline == 'SETUP+PM' and kpi == 'maintenance_h' and p_value < 0.05 "
                                  "and scenario in @shown")
    C["maint_sig_scenarios"] = ", ".join(sig.scenario)
    C["maint_sig_p"] = p_text(sig.p_value.iloc[0]) if len(sig) == 1 else ""
    others = T["paired_tests"].query("baseline == 'SETUP+PM' and kpi in @kpis and kpi != 'maintenance_h' "
                                     "and scenario in @shown")
    pmax = others.p_value.max()
    # an upper bound must round up
    C["others_p_text"] = "p < 0.001" if pmax < 0.001 else f"p ≤ {math.ceil(pmax * 1000) / 1000:.3f}"
    # Preventive maintenance of any kind vs reactive FCFS: maintenance time cut
    cuts = [100 * (1 - S.loc[(sc, pol)].maintenance_h / S.loc[(sc, "FCFS")].maintenance_h)
            for sc in SCENARIOS for pol in ("SETUP+PM", "PRED-MO")]
    C["pm_cut_range"] = f"{min(cuts):.0f}–{max(cuts):.0f}"
    # SPT is the strongest lead-time rule; paired tests against it are not in paired_tests.csv.
    import moulding_sim.experiments as ex
    runs = pd.read_csv(RES / "runs.csv")
    for sc in SCENARIOS:
        for k in ("lead_time_h", "kwh_per_1000_good", "maintenance_h"):
            r = ex.paired_vs(runs[runs.scenario == sc], "SPT", "PRED-MO", k).iloc[0]
            C[f"vsspt|{sc}|{k}"], C[f"vsspt_p|{sc}|{k}"] = signed(r["rel_change_%"]), p_text(r.p_value)
    for k, tag in (("kwh_per_1000_good", "energy"), ("maintenance_h", "maint")):
        v = [float(C[f"vsspt|{sc}|{k}"].replace(MINUS, "-")) for sc in SCENARIOS]
        C[f"spt_{tag}_range"] = f"{signed(max(v))} % to {signed(min(v))} %"
    C["spt_ns_lead"] = ", ".join(sc for sc in SCENARIOS
                                 if ex.paired_vs(runs[runs.scenario == sc], "SPT", "PRED-MO", "lead_time_h")
                                 .p_value.iloc[0] >= 0.05)

    # ---- ablation (base) --------------------------------------------------------------------
    A = T["ablation_summary"].set_index(["scenario", "policy"])
    pm, ri = A.loc[("base", "PRED-MO")], A.loc[("base", "rule-PM-instead")]
    C["abl_fewer_breakdowns"] = f"{100 * (1 - pm.failures / ri.failures):.0f}"
    ar = pd.read_csv(RES / "ablation_runs.csv")
    for sc in SCENARIOS:
        r = ex.paired_vs(ar[ar.scenario == sc], "rule-PM-instead", "PRED-MO", "maintenance_h").iloc[0]
        C[f"abl_maint|{sc}"], C[f"abl_maint_p|{sc}"] = signed(r["rel_change_%"]), p_text(r.p_value)
    # Share of PRED-MO's gain over SETUP+PM that remains when the wear rule decides PM instead (base)
    rule_b = S.loc[("base", "SETUP+PM")]
    for k, tag in (("lead_time_h", "lead"), ("kwh_per_1000_good", "energy")):
        C[f"abl_share_{tag}"] = f"{100 * (rule_b[k] - ri[k]) / (rule_b[k] - pm[k]):.0f}"
    C["abl_more_pm"] = f"{100 * (pm.pm_events / ri.pm_events - 1):.0f}"

    # ---- sensitivity (OAT, 30 seeds) ----------------------------------------------------------
    sens = T["sensitivity"]
    lv = sens[sens.param != "baseline"]
    C["sens_levels"] = str(sens.groupby(["param", "level"]).ngroups)
    C["sens_params"] = str(lv.param.nunique())
    C["sens_seeds"] = str(pd.read_csv(RES / "sensitivity_runs.csv", usecols=["seed"]).seed.nunique())
    for k, tag in (("lead_time_h", "lead"), ("kwh_per_1000_good", "energy")):
        v = sens[sens.kpi == k]["rel_%"]
        C[f"sens_{tag}_range"] = f"{signed(v.max())} % to {signed(v.min())} %"
        C[f"sens_{tag}_all_better"] = str(bool((v < 0).all()))
    C["sens_ppm_wear_hi"] = signed(sens.query("kpi == 'escaped_ppm' and param == 'wear_rate' and level == 'high'")
                                   ["rel_%"].iloc[0])
    worse_ppm = sens.query("kpi == 'escaped_ppm' and `rel_%` > 0")
    C["sens_ppm_worse_levels"] = ", ".join(f"{r.param} {r.level}" for r in worse_ppm.itertuples())
    oee = sens[sens.kpi == "oee"]["rel_%"]
    C["sens_oee_range"] = f"{signed(oee.max())} % to {signed(oee.min())} %"
    ns = sens.query("kpi in ('lead_time_h', 'kwh_per_1000_good') and p >= 0.05")
    C["sens_not_sig"] = ", ".join(f"{r.kpi} at {r.param} {r.level}" for r in ns.itertuples())
    C["sens_lead_not_sig"] = ", ".join(f"{r.level} {r.param.replace('_', ' ')}" for r in ns.itertuples()
                                       if r.kpi == "lead_time_h")
    mt = sens[sens.kpi == "maintenance_h"].set_index(["param", "level"])["rel_%"]
    for (prm, lvl), tag in ((("repair_time", "low"), "rep_lo"), (("repair_time", "high"), "rep_hi"),
                            (("pm_duration", "low"), "pm_lo"), (("pm_duration", "high"), "pm_hi")):
        C[f"sens_maint_{tag}"] = signed(mt.loc[(prm, lvl)])

    # ---- Morris ---------------------------------------------------------------------------
    mo = T["morris"]
    runs = pd.read_csv(RES / "morris_runs.csv", usecols=["point", "seed"])
    k = mo.param.nunique()
    C["morris_traj"] = str(runs.point.nunique() // (k + 1))
    C["morris_seeds"] = str(runs.seed.nunique())
    C["morris_lead_gap"] = f"{mo[mo.kpi == 'lead_time_h'].base_diff.iloc[0]:.1f}".replace("-", MINUS)
    for kpi, tag in (("lead_time_h", "lead"), ("maintenance_h", "maint")):
        g = mo[mo.kpi == kpi].sort_values("mu_star", ascending=False)
        C[f"morris_top_{tag}"] = g.param.iloc[0]
        C[f"morris_second_{tag}"] = g.param.iloc[1]
        nz = g[g.mu_star > 0]
        C[f"morris_interacting_{tag}"] = f"{int((nz.sigma / nz.mu_star > 1).sum())}"
        C[f"morris_nz_{tag}"] = str(len(nz))

    # ---- price-aware PRED-MO-P ---------------------------------------------------------------
    pa = T["price_aware"]
    for sc in SCENARIOS:
        for kk in ("eur_per_1000_good", "press_eur_per_mwh", "kwh_per_1000_good", "lead_time_h", "maintenance_h",
                   "pm_events", "oee"):
            r = pair("PRED-MO", kk, sc, pa.assign(baseline="PRED-MO"))
            C[f"pa|{sc}|{kk}"] = signed(r["rel_change_%"], 2)
            C[f"pa_p|{sc}|{kk}"] = p_text(r.p_value)

    # ---- datasheet press power ---------------------------------------------------------------
    ds, dr = T["datasheet"], T["datasheet_runs"].groupby("policy").mean(numeric_only=True)
    from moulding_sim import datasheet
    C["ds_scale_kw"] = " / ".join(f"{c.busy_kw * datasheet.SCALE:.0f}" for c in config.PRESS_CLASSES)
    C["model_kw"] = " / ".join(f"{c.busy_kw:.0f}" for c in config.PRESS_CLASSES)
    for kk in ("lead_time_h", "kwh_per_1000_good", "eur_per_1000_good", "maintenance_h", "escaped_ppm"):
        r = pair("SETUP+PM", kk, "datasheet", ds)
        C[f"ds|{kk}"], C[f"ds_p|{kk}"] = signed(r["rel_change_%"]), p_text(r.p_value)
    for pol in ("FCFS", "SETUP+PM", "PRED-MO"):
        C[f"ds_kwh|{pol}"] = f"{dr.loc[pol].kwh_per_1000_good:.1f}"
        C[f"ds_kwhkg|{pol}"] = f"{dr.loc[pol].press_kwh_per_kg:.2f}"
    C["base_kwhkg|PRED-MO"] = f"{S.loc[('base', 'PRED-MO')].press_kwh_per_kg:.2f}"
    base_runs = pd.read_csv(RES / "runs.csv").query("scenario == 'base'").set_index(["policy", "seed"])
    dsr = T["datasheet_runs"].set_index(["policy", "seed"])
    C["ds_timing_identical"] = str(all((dsr[c] == base_runs.loc[dsr.index, c]).all()
                                       for c in ("lead_time_h", "maintenance_h", "failures", "pm_events")))

    # ---- risk model ------------------------------------------------------------------------
    rm = risk_metrics()
    C["f1_eng"], C["f1_raw"], C["auc_eng"] = f"{rm['f1_eng']:.2f}", f"{rm['f1_raw']:.2f}", f"{rm['auc_eng']:.2f}"
    C["failure_rate"] = f"{100 * rm['failure_rate']:.1f}"
    from moulding_sim import risk
    C["ai4i_mb"] = f"{risk.DATA.stat().st_size / 1e6:.1f}"
    return C


if __name__ == "__main__":
    for key, val in claims().items():
        print(f"{key:36} {val}")
