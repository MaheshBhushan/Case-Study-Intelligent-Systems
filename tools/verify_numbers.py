"""Check every presented number, from the code to the slides.

  code ──(1 reproduce)──▶ raw runs ──(2 recompute)──▶ statistics ──(claims.py)──▶ deck, READMEs, dashboard
                                                                       (3 text check) ◀─┘   (4 dashboard check)

1. Reproduce: re-simulate a sample of the committed raw runs with the current code; values must match exactly.
   Also re-evaluates the tuned settings on their training seeds and the cached risk model against a fresh fit.
2. Recompute: every summary, paired test, sensitivity, Morris, price-aware and datasheet table from its raw runs;
   tuned.json must be the compromise point of pareto.csv and rule.json the best grid row.
3. Text: every number in the deck, README.md, simulation/README.md and simulation/RUN.md must be a value from
   tools/claims.py or a listed structural number (date, issue number, version, ...).
4. Dashboard: rebuilds the four pages from the current code; the settings and evidence panels must equal the
   results files, and the live site must equal the fresh build apart from the footer.

Usage (from simulation/):
  uv run --with python-pptx python ../tools/verify_numbers.py [--deck PPTX] [--video MP4] [--live URL] [--quick]
Exit code 0 only if every check passes. A plain-text report goes to stdout.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from claims import RES, SIM, WS, claims, risk_metrics  # noqa: E402

from moulding_sim import ablation, datasheet, morris, optimize, sensitivity  # noqa: E402
from moulding_sim import experiments as ex  # noqa: E402
from moulding_sim.config import SCENARIOS  # noqa: E402
from moulding_sim.model import simulate  # noqa: E402

FAILS: list[str] = []
TOL = 1e-9


def check(ok: bool, what: str, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'}  {what}" + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        FAILS.append(f"{what}: {detail}")


def check_close(what: str, a, b, tol: float = TOL) -> None:
    check(*close(a, b, tol)[:1], what, close(a, b, tol)[1])


def close(a: pd.DataFrame | pd.Series, b, tol: float = TOL) -> tuple[bool, str]:
    a, b = np.asarray(a, float), np.asarray(b, float)
    if a.shape != b.shape:
        return False, f"shape {a.shape} vs {b.shape}"
    both_nan = np.isnan(a) & np.isnan(b)
    d = np.where(both_nan, 0.0, np.abs(a - b) / np.maximum(np.abs(b), 1e-12))
    return bool((d <= tol).all()), f"max relative difference {np.nanmax(d):.3g}"


# ---- 1 reproduce ---------------------------------------------------------------------------------
def _sim(job):
    _, spec, sc, seed, _ = job
    if "ablation" in spec:
        pol = ablation.variant(spec["ablation"], ex.load_settings("tuned"), ex.load_settings("rule"))
    else:
        pol = ex.build_policy(spec)
    return simulate(pol, sc, seed)


def reproduce(quick: bool) -> None:
    print("\n1  Reproduce committed raw runs with the current code")
    tuned, rule = ex.load_settings("tuned"), ex.load_settings("rule")
    specs = {"FCFS": {"name": "FCFS"}, "SPT": {"name": "SPT"}, "SETUP": {"name": "SETUP"},
             "SETUP+PM": {"name": "SETUP+PM", **rule}, "PRED-MO": {"name": "PRED-MO", **tuned},
             "PRED-MO-P": {"name": "PRED-MO-P", **tuned}}
    seeds = (100, 199) if quick else (100, 150, 199)
    jobs = []  # (group, spec, scenario, seed, committed row or None)
    runs = pd.read_csv(RES / "runs.csv").set_index(["policy", "scenario", "seed"])
    for pol in ("FCFS", "SPT", "SETUP", "SETUP+PM", "PRED-MO"):
        for sc in runs.index.unique("scenario"):
            jobs += [("runs.csv", specs[pol], SCENARIOS[sc], s, runs.loc[(pol, sc, s)]) for s in seeds]
    pa = pd.read_csv(RES / "price_aware_runs.csv").set_index(["policy", "scenario", "seed"])
    for pol in ("PRED-MO", "PRED-MO-P"):
        jobs += [("price_aware_runs.csv", specs[pol], SCENARIOS[sc], 100, pa.loc[(pol, sc, 100)])
                 for sc in pa.index.unique("scenario")]
    ds = pd.read_csv(RES / "datasheet_runs.csv").set_index(["policy", "seed"])
    jobs += [("datasheet_runs.csv", specs[pol], datasheet.DATASHEET, s, ds.loc[(pol, s)])
             for pol in ("FCFS", "SETUP+PM", "PRED-MO") for s in seeds]
    sr = pd.read_csv(RES / "sensitivity_runs.csv").set_index(["param", "level", "policy", "seed"])
    jobs += [("sensitivity_runs.csv", specs[pol], sc, 100, sr.loc[(prm, lvl, pol, 100)])
             for prm, lvl, _, sc in sensitivity.levels() if prm in ("baseline", "repair_time", "pm_duration")
             for pol in ("FCFS", "SETUP+PM", "PRED-MO")]
    mr = pd.read_csv(RES / "morris_runs.csv").set_index(["point", "policy", "seed"])
    k = len(sensitivity.PARAMS)
    pts = morris.trajectories(mr.index.unique("point").size // (k + 1), k).reshape(-1, k)
    jobs += [("morris_runs.csv", specs[pol], morris.scenario(pts[p]), 100, mr.loc[(p, pol, 100)])
             for p in (0, len(pts) // 2, len(pts) - 1) for pol in ("SETUP+PM", "PRED-MO")]
    ab = pd.read_csv(RES / "ablation_runs.csv").set_index(["policy", "scenario", "seed"])
    jobs += [("ablation_runs.csv", {"name": v, "ablation": v}, SCENARIOS[sc], s, ab.loc[(v, sc, s)])
             for v in ablation.VARIANTS for sc in ablation.ABL_SCENARIOS for s in seeds[:1]]
    for name, pol in (("tuned", "PRED-MO"), ("rule", "SETUP+PM")):
        jobs += [(f"train:{name}", specs[pol], SCENARIOS[sc], s, None)
                 for sc in optimize.TRAIN_SCENARIOS for s in ex.settings_file(name)["train_seeds"]]
    with ProcessPoolExecutor(initializer=ex._init_worker) as pool:
        out = list(pool.map(_sim, jobs))
    groups: dict[str, list[str]] = {}
    for (group, spec, sc, seed, ref), k in zip(jobs, out):
        if ref is None:
            continue
        cols = [c for c in ref.index if c in k and isinstance(k[c], (int, float))]
        ok, det = close(pd.Series([k[c] for c in cols]), ref[cols])
        groups.setdefault(group, []).append("" if ok else f"{spec['name']} {sc.name} seed {seed}: {det}")
    for group, errs in groups.items():
        bad = [e for e in errs if e]
        check(not bad, f"{group}: {len(errs)} sampled runs re-simulated, all equal the committed rows", "; ".join(bad))
    for name in ("tuned", "rule"):
        ks = [k for job, k in zip(jobs, out) if job[0] == f"train:{name}"]
        got = {o: float(np.mean([k[o] for k in ks])) for o in optimize.OBJECTIVES}
        ok, det = close(pd.Series(got), pd.Series(ex.settings_file(name)["train_objectives"]))
        check(ok, f"{name}.json: its settings re-run on the training seeds give its train_objectives", det)
    # cached risk model == fresh fit (same split, same forest)
    from moulding_sim import risk
    X, y = risk.load_ai4i()
    cached = risk.RiskModel().predict(X[:2000, :len(risk.FEATURES)])
    rf = risk.RandomForestClassifier(n_estimators=150, min_samples_leaf=2, class_weight="balanced_subsample",
                                     random_state=0)
    from sklearn.model_selection import train_test_split
    Xtr, _, ytr, _ = train_test_split(X, y, test_size=0.25, stratify=y, random_state=0)
    fresh = rf.fit(Xtr, ytr).predict_proba(X[:2000])[:, 1]
    ok, det = close(pd.Series(cached), pd.Series(fresh), 1e-6)
    check(ok, "models/risk_rf.joblib predicts like a fresh fit of risk.train()", det)


# ---- 2 recompute ---------------------------------------------------------------------------------
def recompute() -> None:
    print("\n2  Recompute every statistics file from its raw runs")
    runs = pd.read_csv(RES / "runs.csv")
    summ = pd.read_csv(RES / "summary.csv").set_index(["scenario", "policy"])
    new = ex.summarise(runs)
    check_close("summary.csv = summarise(runs.csv)", new[summ.columns], summ)
    check(ex.markdown(new) in (RES / "summary.md").read_text(), "summary.md table = summary.csv")
    pt = pd.read_csv(RES / "paired_tests.csv")
    newp = pd.concat([ex.paired_vs(runs, r.baseline, r.policy, r.kpi)
                      for r in pt[["baseline", "policy", "kpi"]].drop_duplicates().itertuples()])
    cols = ["mean_diff", "ci", "rel_change_%", "p_value"]
    ok, det = close(newp[cols], pt[cols], 1e-6)
    check(ok and (newp.scenario.values == pt.scenario.values).all(), "paired_tests.csv = paired t-tests on runs.csv", det)

    sr = pd.read_csv(RES / "sensitivity_runs.csv")
    st = pd.read_csv(RES / "sensitivity.csv")
    newst = sensitivity.paired(sr)
    num = ["SETUP+PM", "PRED-MO", "diff", "ci", "rel_%", "p"]
    check_close("sensitivity.csv = paired(sensitivity_runs.csv)", newst[num], st[num], 1e-6)
    check(sensitivity.markdown(newst).strip() == (RES / "sensitivity.md").read_text().strip(), "sensitivity.md = sensitivity.csv")

    mr, mt = pd.read_csv(RES / "morris_runs.csv"), pd.read_csv(RES / "morris.csv")
    traj = morris.trajectories(mr.point.nunique() // (len(sensitivity.PARAMS) + 1), len(sensitivity.PARAMS))
    newm = morris.screen(traj, mr)
    check_close("morris.csv = screen(morris_runs.csv)", newm[["mu_star", "mu", "sigma", "base_diff"]],
                mt[["mu_star", "mu", "sigma", "base_diff"]], 1e-6)
    check(morris.markdown(newm).strip() == (RES / "morris.md").read_text().strip(), "morris.md = morris.csv")

    for name, base, policy in (("price_aware", "PRED-MO", "PRED-MO-P"), ("datasheet", None, "PRED-MO")):
        r, t = pd.read_csv(RES / f"{name}_runs.csv"), pd.read_csv(RES / f"{name}.csv")
        newt = pd.concat([ex.paired_vs(r, row.baseline, row.policy, row.kpi)
                          for row in t[["baseline", "policy", "kpi"]].drop_duplicates().itertuples()])
        newt = newt.set_index(["scenario", "baseline", "kpi"]).loc[t.set_index(["scenario", "baseline", "kpi"]).index]
        check_close(f"{name}.csv = paired t-tests on {name}_runs.csv", newt[cols], t[cols], 1e-6)

    ar, asum = pd.read_csv(RES / "ablation_runs.csv"), pd.read_csv(RES / "ablation_summary.csv")
    g = ar.groupby(["scenario", "policy"], sort=False)
    means = g[[c for c in asum.columns if c in ar.columns and c not in ("scenario", "policy")]].mean()
    a2 = asum.set_index(["scenario", "policy"])
    check_close("ablation_summary.csv means = ablation_runs.csv", means, a2[means.columns], 1e-9)

    front, trials = pd.read_csv(RES / "pareto.csv"), pd.read_csv(RES / "trials.csv")
    tuned, rule = ex.settings_file("tuned"), ex.settings_file("rule")
    best = optimize.compromise(front)
    check(all(best[k] == v for k, v in tuned["params"].items()), "tuned.json = compromise point of pareto.csv")
    obj = trials[list(optimize.OBJECTIVES)].to_numpy()
    nd = [i for i in range(len(obj)) if not any((obj[j] <= obj[i]).all() and (obj[j] < obj[i]).any()
                                                 for j in range(len(obj)))]
    check(len(nd) == len(front) == tuned["pareto_size"] and len(trials) == tuned["trials"],
          "pareto.csv = non-dominated trials of trials.csv; counts match tuned.json",
          f"{len(nd)} non-dominated, {len(front)} in pareto.csv, {len(trials)} trials")
    grid = pd.read_csv(RES / "rule_grid.csv")
    b = grid.loc[grid.maintenance_h.idxmin()]
    check(rule["params"] == {"wear_limit": b.wear_limit, "fouling_limit": b.fouling_limit},
          "rule.json = rule_grid.csv row with the least maintenance time")
    for name in ("tuned", "rule"):
        from importlib import resources
        shipped = json.loads((resources.files("moulding_sim") / "settings" / f"{name}.json").read_text())
        check(shipped == ex.settings_file(name), f"settings/{name}.json shipped in the wheel = results/{name}.json")
    fmax = max((s.horizon + s.drain) * s.fouling_per_min for s in SCENARIOS.values())
    check(fmax < rule["params"]["fouling_limit"], "fouling_limit is never reached (deck says so)",
          f"max fouling {fmax:.1f} K")


# ---- 3 text ----------------------------------------------------------------------------------------
NUM = re.compile(r"(?<![\w.])([−+-](?=\d))?(\d[\d,]*(?:\.\d+)?)(?![\w])")


def tokens(s: str) -> list[str]:
    """Numbers as written: '−2.5' -> '-2.5', '1,000' -> '1000'. A sign counts only after a space or '('."""
    out = []
    s = re.sub(r"\b\d+\.\d+\.\d+\b", "", s)  # version numbers such as 1.0.0
    for m in NUM.finditer(s):
        sign, n = m.group(1) or "", m.group(2).replace(",", "")
        prev = s[m.start() - 1] if m.start() else " "
        if sign and prev not in " (\n\t:/[":
            sign = ""
        if re.fullmatch(r"(19|20)\d\d", n):  # years: AI4I 2020, citations, dates
            continue
        out.append(("-" if sign in ("−", "-") else "+" if sign == "+" else "") + n)
    return out


def allowed() -> dict[str, str]:
    """token -> claim it comes from (signed and unsigned forms)."""
    a: dict[str, str] = {}
    for k, v in claims().items():
        for t in tokens(f" {v}"):
            a.setdefault(t, k)
            a.setdefault(t.lstrip("+-"), k)
    return a


# Structural numbers: not results. Each with the reason it is allowed.
STRUCTURAL = {
    "2026": "year", "2027": "year", "20": "20 Oct milestone", "24": "24 Nov milestone", "8": "8 Dec milestone",
    "22": "22 Dec milestone", "12": "12 Jan milestone / 12 presses", "1.0.0": "package version", "3.12": "Python version",
    "7": "Group 7", "95": "95 % confidence interval", "0.05": "significance level", "1": "σ/μ* > 1 threshold",
    "2": "MDM2 / --trace 2 / AI4I", "100": "seed 100 of the dashboard and demo", "255": "setup normaliser in the score",
    "1000": "per 1,000 good parts (unit)", "4.0": "CC BY 4.0 licence",
}


def doc_tokens_check(name: str, parts: list[tuple[str, str]], extra: dict[str, str] | None = None) -> None:
    """parts: (location, text). Every number must be a claim or structural."""
    a = {**allowed(), **{k: "structural: " + v for k, v in STRUCTURAL.items()}, **(extra or {})}
    bad = []
    for loc, txt in parts:
        for t in tokens(txt):
            if t not in a and t.lstrip("+-") not in a:
                i = txt.replace("\u2212", "-").find(t.lstrip("+-"))
                bad.append(f"{loc}: '{t}' in “…{txt[max(0, i - 40):i + 30].strip()}…”")
    check(not bad, f"{name}: every number is a claim or structural ({sum(len(tokens(t)) for _, t in parts)} numbers)",
          "; ".join(bad[:25]) + (f" (+{len(bad) - 25} more)" if len(bad) > 25 else ""))


def deck_parts(path: Path) -> list[tuple[str, str]]:
    from pptx import Presentation
    parts = []
    for i, sl in enumerate(Presentation(path).slides, 1):
        for sh in sl.shapes:
            if sh.has_text_frame and sh.text_frame.text.strip() != f"{i:02d}":  # footer slide number is structural
                parts.append((f"slide {i}", sh.text_frame.text))
            if sh.has_table:
                for row in sh.table.rows:
                    parts.append((f"slide {i} table", " | ".join(c.text for c in row.cells)))
    return parts


def md_parts(path: Path) -> list[tuple[str, str]]:
    """Prose and tables of a markdown file; code blocks, inline code, links and HTML attributes are skipped."""
    raw = path.read_text()
    # comments inside code blocks are prose ("# 41 tests"); the commands themselves are not checked
    txt = re.sub(r"```.*?```", lambda m: "\n".join(re.findall(r"\s#\s+(.*)", m.group(0))), raw, flags=re.S)
    txt = re.sub(r"`[^`]*`", "", txt)
    txt = re.sub(r"\]\([^)]*\)", "]", txt)
    txt = re.sub(r"<[^>]+>", "", txt)
    return [(f"{path.relative_to(WS)}:{i}", ln) for i, ln in enumerate(txt.splitlines(), 1) if ln.strip()]


# ---- 4 dashboard ---------------------------------------------------------------------------------
class Cells(HTMLParser):
    """Collect the text of each <section class=...>, <table> rows and <li> items."""

    def __init__(self):
        super().__init__()
        self.tables, self.items, self.sections = [], [], {}
        self._row = self._cell = self._li = None
        self._sec = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "section":
            self._sec = a.get("class"); self.sections[self._sec] = ""
        if tag == "table":
            self.tables.append((a.get("class"), self._sec, []))
        elif tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._cell = ""
        elif tag == "li":
            self._li = ""

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._row is not None:
            self._row.append(self._cell.strip()); self._cell = None
        elif tag == "tr" and self.tables:
            self.tables[-1][2].append(self._row); self._row = None
        elif tag == "li":
            self.items.append(self._li.strip()); self._li = None
        elif tag == "section":
            self._sec = None

    def handle_data(self, d):
        if self._cell is not None:
            self._cell += d
        if self._li is not None:
            self._li += d
        if self._sec:
            self.sections[self._sec] += d


def parse(page: str) -> Cells:
    c = Cells(); c.feed(page); return c


def strip_footer(page: str) -> str:
    return re.sub(r"<footer>.*?</footer>", "", page, flags=re.S)


def dashboard(site: Path, live: str | None) -> None:
    from moulding_sim.dashboard import EVIDENCE, PARAM_TEXT, SITE_PAGES
    print("\n4  Dashboard pages")
    tuned, rule = ex.load_settings("tuned"), ex.load_settings("rule")
    summ = pd.read_csv(RES / "summary.csv").set_index(["scenario", "policy"])
    pt = pd.read_csv(RES / "paired_tests.csv")
    for sc, page in SITE_PAGES.items():
        doc = parse((site / page).read_text())
        sets = [t for t in doc.tables if t[0] == "set"]
        shown = {r[0]: r[1] for t in sets for r in t[2]}
        want = {**{k: PARAM_TEXT[k][1].format(v) for k, v in tuned.items()},
                **{k: PARAM_TEXT[k][1].format(v) for k, v in rule.items()}}
        check(shown == want, f"{page}: settings panel shows tuned.json and rule.json", f"{shown} vs {want}")
        ev = [t for t in doc.tables if t[0] == "kpi" and t[1] == "mid"][0][2][1:]
        bad = []
        for row in ev:
            r = summ.loc[(sc, row[0])]
            for (c, _, f, s), cell in zip(EVIDENCE, row[1:]):
                exp = f"{f.format(r[c])} ± {r[c + '_ci'] * s:.2g}"
                if cell != exp:
                    bad.append(f"{row[0]} {c}: {cell} != {exp}")
        check(not bad and len(ev) == len(summ.xs(sc)), f"{page}: evidence table = summary.csv ({sc})", "; ".join(bad))
        t = pt[(pt.scenario == sc) & (pt.baseline == "SETUP+PM")].set_index("kpi")
        lis = [li for li in doc.items if " %" in li]
        exp = [f"{t.loc[k, 'rel_change_%']:+.1f} %" for k in ("lead_time_h", "on_time_rate", "kwh_per_1000_good",
                                                             "eur_per_1000_good", "maintenance_h", "escaped_ppm")]
        check(all(e in li for e, li in zip(exp, lis)) and len(lis) == len(exp),
              f"{page}: paired-test list = paired_tests.csv ({sc})", f"{lis} vs {exp}")
        run_tab = [t for t in doc.tables if t[0] == "kpi" and t[1] == "top"][0][2]
        check(len(run_tab) == 6, f"{page}: one-run KPI table lists five policies")
    if live:
        for sc, page in SITE_PAGES.items():
            url = live.rstrip("/") + "/" + ("" if page == "index.html" else page)
            with urllib.request.urlopen(url, timeout=30) as r:
                remote = r.read().decode()
            same = strip_footer(remote) == strip_footer((site / page).read_text())
            sha = re.search(r"from commit <code>(\w+)</code>", remote)
            head = subprocess.run(["git", "rev-parse", "--short=7", "HEAD"], cwd=WS, capture_output=True,
                                  text=True).stdout.strip()
            check(same, f"live {url} = fresh local build (apart from the footer)")
            check(bool(sha) and sha.group(1) == head, f"live {page} was built from HEAD {head}",
                  f"built from {sha.group(1) if sha else '?'}")


# ---- main ----------------------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", type=Path)
    ap.add_argument("--video", type=Path, help="demo video, to allow its duration on the title slide")
    ap.add_argument("--live", help="dashboard URL to compare with a fresh build")
    ap.add_argument("--quick", action="store_true", help="fewer reproduced runs")
    a = ap.parse_args()
    reproduce(a.quick)
    recompute()
    print("\n3  Every number in the documents comes from claims.py")
    rm = risk_metrics()
    print(f"     (risk model: F1 {rm['f1_eng']:.3f} with features, {rm['f1_raw']:.3f} without, AUC {rm['auc_eng']:.3f})")
    extra = {}
    if a.video:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                            str(a.video)], capture_output=True, text=True, check=True)
        sec = round(float(r.stdout))
        extra = {str(sec // 60): "video minutes", f"{sec % 60:02d}": "video seconds"}
    if a.deck:
        doc_tokens_check(a.deck.name, deck_parts(a.deck), extra)
    for md in (WS / "README.md", SIM / "README.md", SIM / "RUN.md"):
        if md.exists():
            doc_tokens_check(str(md.relative_to(WS)), md_parts(md))
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, "-m", "moulding_sim.dashboard", "--site", tmp], check=True, cwd=SIM,
                       capture_output=True)
        dashboard(Path(tmp), a.live)
    print(f"\n{'ALL CHECKS PASSED' if not FAILS else f'{len(FAILS)} CHECK(S) FAILED'}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
