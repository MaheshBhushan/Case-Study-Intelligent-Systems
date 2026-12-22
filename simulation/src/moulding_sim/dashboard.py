"""Dashboard for one simulation run: KPIs of all five policies, PRED-MO press Gantt, queues and a decision trace.

  python -m moulding_sim.dashboard                           # base demand, seed 100
  python -m moulding_sim.dashboard --scenario high --seed 123 --out /tmp/run.html
  python -m moulding_sim.dashboard --site public             # every scenario, linked pages (index = base)

Writes one self-contained HTML file (no server, no internet), so it opens offline in any browser.
The trace rows follow the Trace pattern (icon, title, short note, status, expand for detail).
"""

from __future__ import annotations

import argparse
import html
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .config import DAY, FAILURE_LABEL, SCENARIOS
from .demo import COLS, TracedPredictive, run_all
from .experiments import RESULTS, settings_file
from .model import Factory

WEEK = 7 * DAY
STATE_COLOR = {"busy": "#007D83", "setup": "#E0A100", "wait": "#F3D37A", "warmup": "#F08A24",
               "down": "#D64545", "pm": "#7B5EA7", "idle": "#DEE6EE", "off": "#FFFFFF"}
STATE_LABEL = {"busy": "moulding", "setup": "setup", "wait": "waiting for setter", "warmup": "warm-up",
               "down": "breakdown (incl. wait for repair crew)", "pm": "preventive maint. (incl. technician wait)",
               "idle": "idle", "off": "switched off"}
HIGHER_BETTER = {"on_time_rate", "oee"}
SITE_PAGES = {"low": "low.html", "base": "index.html", "high": "high.html", "harsh": "harsh.html"}
SCENARIO_NOTE = {"low": "low demand", "base": "base demand", "high": "high demand",
                 "harsh": "base demand, faster wear and fouling, never used for tuning"}
PARAM_TEXT = {  # (label, format, meaning)
    "w_due": ("w_due", "{:.3f}", "weight on due-date slack (days)"),
    "w_setup": ("w_setup", "{:.3f}", "weight on changeover time (minutes / 255)"),
    "w_spt": ("w_spt", "{:.3f}", "weight on processing time (days)"),
    "w_risk": ("w_risk", "{:.3f}", "weight on predicted failure risk"),
    "pm_threshold": ("pm_threshold", "{:.3f}", "PM before a shift when predicted failure risk ≥ this value"),
    "idle_off": ("idle_off", "{:.1f} min", "an idle press switches off after this many minutes"),
    "wear_limit": ("wear_limit", "{:.0f} min", "PM when screw wear would pass this (AI4I tool-wear minutes)"),
    "fouling_limit": ("fouling_limit", "{:.1f} K", "PM when heat-dissipation margin loss reaches this"),
}
EVIDENCE = [("lead_time_h", "lead time h", "{:.1f}", 1), ("on_time_rate", "on time", "{:.1%}", 100),
            ("kwh_per_1000_good", "kWh/1k good parts", "{:.2f}", 1),
            ("eur_per_1000_good", "EUR/1k good parts", "{:.3f}", 1),
            ("oee", "OEE", "{:.3f}", 1), ("escaped_ppm", "escaped ppm", "{:.0f}", 1),
            ("maintenance_h", "maint. h", "{:.0f}", 1)]


class RecordingFactory(Factory):
    """Factory that also keeps every press state interval and an hourly queue sample.

    Recording adds one SimPy process that draws no random numbers, so KPIs equal Factory's.
    """

    def __init__(self, sc, policy, seed):
        self.timeline: dict[str, list[tuple[float, float, str]]] = {}
        self.samples: list[tuple[float, int, int, int]] = []  # minute, press queue, WIP orders, busy presses
        super().__init__(sc, policy, seed)
        self.env.process(self.sample())

    def account(self, m, state, a, b):
        if m.moulding and b > a:
            self.timeline.setdefault(m.name, []).append((a, b, state))
        super().account(m, state, a, b)

    def sample(self):
        presses = self.stations["moulding"].machines
        while True:
            self.samples.append((self.env.now, len(self.stations["moulding"].queue), len(self.wip),
                                 sum(p.state == "busy" for p in presses)))
            yield self.env.timeout(60)


def coalesce(intervals, w0, w1):
    """Clip to [w0, w1] and merge touching intervals with the same state."""
    out: list[list] = []
    for a, b, s in intervals:
        a, b = max(a, w0), min(b, w1)
        if b <= a:
            continue
        if out and out[-1][2] == s and abs(out[-1][1] - a) < 1e-9:
            out[-1][1] = b
        else:
            out.append([a, b, s])
    return out


def esc(x) -> str:
    return html.escape(str(x))


def gantt_svg(f: RecordingFactory, w0: float, w1: float) -> str:
    lab, W, rh = 120, 1040, 20
    x = lambda t: lab + (t - w0) / (w1 - w0) * W
    names = [m.name for m in f.stations["moulding"].machines]
    H = rh * len(names) + 30
    p = [f'<svg viewBox="0 0 {lab + W + 30} {H}" class="chart" role="img" aria-label="Press states">']
    for wk in range(int(w0 // WEEK), int(w1 // WEEK) + 1):
        xx = x(wk * WEEK)
        p.append(f'<line x1="{xx:.1f}" y1="0" x2="{xx:.1f}" y2="{H - 22}" class="grid"/>'
                 f'<text x="{xx:.1f}" y="{H - 8}" class="axis" text-anchor="middle">day {wk * 7}</text>')
    for i, n in enumerate(names):
        y = i * rh
        p.append(f'<text x="{lab - 8}" y="{y + rh * 0.68:.1f}" class="lbl" text-anchor="end">{esc(n)}</text>')
        for a, b, s in coalesce(f.timeline.get(n, []), w0, w1):
            p.append(f'<rect x="{x(a):.2f}" y="{y + 2}" width="{max(x(b) - x(a), 0.4):.2f}" height="{rh - 4}" '
                     f'fill="{STATE_COLOR[s]}"><title>{esc(n)}: {STATE_LABEL[s]}, day {a / DAY:.1f} to '
                     f'{b / DAY:.1f} ({(b - a) / 60:.1f} h)</title></rect>')
        for fl in f.failures:
            if fl.machine == n and w0 <= fl.time <= w1:
                xx = x(fl.time)
                p.append(f'<path d="M{xx:.1f},{y + 1} l4,-0 l-4,7 l-4,-7 z" class="fail"><title>{esc(n)}: '
                         f'{esc(FAILURE_LABEL[fl.mode])} on day {fl.time / DAY:.1f}, restored after '
                         f'{fl.ttr / 60:.1f} h</title></path>')
    p.append("</svg>")
    return "".join(p)


def line_svg(samples, w0, w1) -> str:
    lab, W, Hp = 50, 1110, 170
    pts = [s for s in samples if w0 <= s[0] <= w1]
    ymax = max(max(s[1] for s in pts), max(s[2] for s in pts), 1)
    x = lambda t: lab + (t - w0) / (w1 - w0) * W
    y = lambda v: 10 + (1 - v / ymax) * Hp
    p = [f'<svg viewBox="0 0 {lab + W + 30} {Hp + 40}" class="chart" role="img" aria-label="Queues">']
    for v in range(0, int(ymax) + 1, max(1, int(ymax) // 4)):
        p.append(f'<line x1="{lab}" y1="{y(v):.1f}" x2="{lab + W}" y2="{y(v):.1f}" class="grid"/>'
                 f'<text x="{lab - 6}" y="{y(v) + 4:.1f}" class="axis" text-anchor="end">{v}</text>')
    for wk in range(int(w0 // WEEK), int(w1 // WEEK) + 1):
        p.append(f'<text x="{x(wk * WEEK):.1f}" y="{Hp + 32}" class="axis" text-anchor="middle">day {wk * 7}</text>')
    for idx, cls in ((2, "wip"), (1, "queue"), (3, "busy")):
        d = " ".join(f"{x(s[0]):.1f},{y(s[idx]):.1f}" for s in pts)
        p.append(f'<polyline points="{d}" class="{cls}"/>')
    p.append("</svg>")
    return "".join(p)


def kpi_table(results) -> str:
    head = "".join(f"<th>{esc(h)}</th>" for _, h, _ in COLS)
    best = {c: (max if c in HIGHER_BETTER else min)(r[1][c] for r in results) for c, _, _ in COLS}
    rows = []
    for name, k, _, _, _ in results:
        cells = "".join(f'<td class="{"best" if k[c] == best[c] else ""}">{esc(fmt.format(k[c]))}</td>'
                        for c, _, fmt in COLS)
        rows.append(f'<tr class="{"hl" if name == "PRED-MO" else ""}"><th>{esc(name)}</th>{cells}</tr>')
    return f'<table class="kpi"><thead><tr><th>policy</th>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>'


def cards(results) -> str:
    k = {r[0]: r[1] for r in results}
    pm, ref = k["PRED-MO"], k["SETUP+PM"]
    out = []
    for c, lab, fmt in (("lead_time_h", "Lead time h", "{:.1f}"), ("on_time_rate", "On time", "{:.1%}"),
                        ("eur_per_1000_good", "EUR / 1,000 good parts", "{:.3f}"), ("oee", "OEE", "{:.3f}"),
                        ("failures", "Breakdowns", "{:.0f}"), ("maintenance_h", "Maintenance h", "{:.0f}")):
        rel = (pm[c] - ref[c]) / ref[c] * 100 if ref[c] else 0.0
        good = (rel > 0) == (c in HIGHER_BETTER) or abs(rel) < 0.05
        out.append(f'<div class="card"><div class="cl">{esc(lab)}</div><div class="cv">{esc(fmt.format(pm[c]))}</div>'
                   f'<div class="cd {"up" if good else "down"}">{rel:+.1f} % vs SETUP+PM</div></div>')
    return "".join(out)


def nav(sc_name: str, seed: int, site: bool) -> str:
    """Scenario switcher; only on a --site build, where every scenario has its own page."""
    if not site:
        return ""
    links = "".join(f'<a href="{SITE_PAGES[s]}" class="{"on" if s == sc_name else ""}" title="{esc(SCENARIO_NOTE[s])}">'
                    f'{esc(s)}</a>' for s in SITE_PAGES)
    return f'<nav class="sw"><span class="cl">scenario</span>{links}<span class="cl">seed {seed}</span></nav>'


def settings_panel(results) -> str:
    """The parameters the policies actually ran with in this page's run, plus where they come from."""
    pols = {r[0]: r[4].policy for r in results}
    tuned, rule = settings_file("tuned"), settings_file("rule")
    p, r = pols["PRED-MO"], pols["SETUP+PM"]

    def rows(pol, names):
        return "".join(f'<tr><th>{esc(PARAM_TEXT[n][0])}</th><td>{esc(PARAM_TEXT[n][1].format(getattr(pol, n)))}</td>'
                       f'<td class="m">{esc(PARAM_TEXT[n][2])}</td></tr>' for n in names)

    score = (f"score = {p.w_due:.3f}·slack + {p.w_setup:.3f}·setup/255 + {p.w_spt:.3f}·proc + "
             f"{p.w_risk:.3f}·risk  (lowest score wins)")
    seeds = f"seeds {tuned['train_seeds'][0]}–{tuned['train_seeds'][-1]}"
    return (f'<div class="cols2"><div><h3>PRED-MO (AI policy)</h3><table class="set">'
            f'{rows(p, ("w_due", "w_setup", "w_spt", "w_risk", "pm_threshold", "idle_off"))}</table>'
            f'<p class="m"><code>{esc(score)}</code><br>Tuned by NSGA-II (Optuna): {tuned["trials"]} trials, '
            f'{tuned["pareto_size"]} Pareto-optimal settings, training {esc(seeds)} at '
            f'{esc(" + ".join(tuned["train_scenarios"]))} demand. Test seeds 100–199 were never used for tuning.</p></div>'
            f'<div><h3>SETUP+PM (tuned non-ML rule)</h3><table class="set">'
            f'{rows(r, ("wear_limit", "fouling_limit"))}</table><p class="m">Grid search on the same training '
            f'{esc(seeds)} at {esc(" + ".join(rule["train_scenarios"]))} demand. Dispatch: fewest changeover minutes. '
            f'FCFS, SPT and SETUP repair only after a breakdown and never switch presses off.</p></div></div>')


def fmt_p(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def evidence_panel(sc_name: str) -> str:
    """Means ± 95 % CI over the 100 held-out seeds, and the paired tests PRED-MO vs SETUP+PM."""
    try:
        summ = pd.read_csv(RESULTS / "summary.csv").set_index(["scenario", "policy"])
        pair = pd.read_csv(RESULTS / "paired_tests.csv")
    except FileNotFoundError:
        return "<p class='m'>results/summary.csv not found: run <code>moulding-sim experiments</code> first.</p>"
    head = "".join(f"<th>{esc(h)}</th>" for _, h, _, _ in EVIDENCE)
    body = []
    for pol in summ.xs(sc_name).index:
        r = summ.loc[(sc_name, pol)]
        cells = "".join(f'<td>{esc(f.format(r[c]))} <span class="ci">± {r[c + "_ci"] * s:.2g}</span></td>'
                        for c, _, f, s in EVIDENCE)
        body.append(f'<tr class="{"hl" if pol == "PRED-MO" else ""}"><th>{esc(pol)}</th>{cells}</tr>')
    t = pair[(pair.scenario == sc_name) & (pair.baseline == "SETUP+PM")].set_index("kpi")
    label = {"lead_time_h": "lead time", "on_time_rate": "on-time rate", "kwh_per_1000_good": "energy per good part",
             "eur_per_1000_good": "energy cost per good part", "maintenance_h": "maintenance time",
             "escaped_ppm": "escaped defects"}
    tests = "".join(f'<li>{esc(label[k])}: <b>{t.loc[k, "rel_change_%"]:+.1f} %</b> ({fmt_p(t.loc[k, "p_value"])})</li>'
                    for k in label)
    return (f'<table class="kpi"><thead><tr><th>policy</th>{head}</tr></thead><tbody>{"".join(body)}</tbody></table>'
            f'<p class="m">Mean over seeds 100–199 ± 95 % confidence interval (on time in percentage points). '
            f'Source: <code>results/summary.csv</code>.</p>'
            f'<h3>PRED-MO vs SETUP+PM, paired t-test over the same 100 seeds</h3><ul class="pt">{tests}</ul>')


def decision_reason(d: dict, w: dict) -> str:
    """Name the weighted score term that separates the chosen order from the runner-up."""
    c = sorted(d["candidates"], key=lambda r: r["score"])
    if len(c) < 2:
        return ""
    a, b = c[0], c[1]
    terms = {"due-date slack": w["w_due"] * (a["slack_d"] - b["slack_d"]),
             "setup time": w["w_setup"] * (a["setup_min"] - b["setup_min"]) / 255,
             "processing time": w["w_spt"] * (a["proc_d"] - b["proc_d"]),
             "failure risk": w["w_risk"] * (a["risk"] - b["risk"])}
    term = min(terms, key=terms.get)
    return (f"{esc(a['product'])} beats {esc(b['product'])} by {b['score'] - a['score']:.3f} score points; "
            f"the largest share comes from <b>{term}</b> ({terms[term]:+.3f}).")


def trace_decisions(decisions, w) -> str:
    rows = []
    for i, d in enumerate(decisions):
        ch = next(c for c in d["candidates"] if c["chosen"])
        body = "".join(
            f'<tr class="{"chosen" if c["chosen"] else ""}"><td>{esc(c["product"])}</td><td>{c["slack_d"]:.1f}</td>'
            f'<td>{c["setup_min"]:.0f}</td><td>{c["proc_d"]:.2f}</td><td>{c["risk"]:.3f}</td>'
            f'<td>{c["score"]:.3f}</td></tr>' for c in sorted(d["candidates"], key=lambda r: r["score"]))
        rows.append(
            f'<details class="tr"{" open" if i == 0 else ""}><summary><span class="ic ok">✓</span>'
            f'<span class="tt">Day {d["day"]:.1f} · '
            f'{esc(d["press"])} picks {esc(ch["product"])}</span><span class="nt">score {ch["score"]:.3f} · '
            f'{ch["setup_min"]:.0f} setup min · {len(d["candidates"])} candidates</span><span class="cv2">›</span>'
            f'</summary><div class="dt"><p>{decision_reason(d, w)}</p><table class="sub"><thead><tr><th>order</th>'
            f'<th>slack d</th><th>setup min</th><th>proc d</th><th>risk</th><th>score</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div></details>')
    return "".join(rows)


def trace_events(f: RecordingFactory, w0, w1) -> str:
    ev = [(fl.time, "fail", fl.machine, fl) for fl in f.failures if w0 <= fl.time <= w1]
    for n, ivs in f.timeline.items():
        ev += [(a, "pm", n, (a, b)) for a, b, s in coalesce(ivs, w0, w1) if s == "pm"]
    rows = []
    for t, kind, press, obj in sorted(ev, key=lambda e: e[0]):
        if kind == "fail":
            rows.append(f'<details class="tr"><summary><span class="ic bad">!</span><span class="tt">Day {t / DAY:.1f} · '
                        f'{esc(press)} breakdown</span><span class="nt">{esc(FAILURE_LABEL[obj.mode])} · back after '
                        f'{obj.ttr / 60:.1f} h</span><span class="cv2">›</span></summary><div class="dt"><p>Failure '
                        f'mode <b>{esc(obj.mode)}</b> ({esc(FAILURE_LABEL[obj.mode])}). Time to restore includes '
                        f'waiting for a free technician or toolmaker.</p></div></details>')
        else:
            a, b = obj
            rows.append(f'<details class="tr"><summary><span class="ic pm">⚙</span><span class="tt">Day {t / DAY:.1f} · '
                        f'{esc(press)} PM</span><span class="nt">{(b - a) / 60:.1f} h incl. '
                        f'technician wait</span><span class="cv2">›</span></summary><div class="dt"><p>PRED-MO\'s '
                        f'predicted failure risk for the next shift reached its PM threshold (≥ '
                        f'{f.policy.pm_threshold:.3f}), so it stopped the press for preventive maintenance. '
                        f'PM restores wear and fouling.</p></div></details>')
    return "".join(rows)


CSS = """
:root{--teal:#007D83;--navy:#182B4B;--muted:#5E6B7E;--line:#DEE6EE;--card:#EFF5F8;--bad:#D64545;--pm:#7B5EA7}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 "Aptos","Segoe UI","Noto Sans",sans-serif;color:var(--navy);background:#fff}
main{max-width:1240px;margin:0 auto;padding:24px 28px}
header{display:flex;align-items:baseline;gap:16px;border-left:6px solid var(--teal);padding-left:14px;margin-bottom:18px}
h1{font-size:24px;margin:0}h2{font-size:17px;margin:26px 0 10px;color:var(--teal)}
.sub0{color:var(--muted)}.cards{display:grid;grid-template-columns:repeat(6,1fr);gap:10px}
.card{background:var(--card);border-radius:8px;padding:10px 12px}.cl{color:var(--muted);font-size:12px}
.cv{font-size:24px;font-weight:700}.cd{font-size:12px}.up{color:var(--teal)}.down{color:var(--bad)}
table{border-collapse:collapse}.kpi{width:100%;font-variant-numeric:tabular-nums}
.kpi th,.kpi td{padding:5px 8px;border-bottom:1px solid var(--line);text-align:right}.kpi th:first-child{text-align:left}
.kpi thead th{color:var(--muted);font-weight:600;font-size:12px}.kpi tr.hl{background:var(--card)}.kpi td.best{font-weight:700;color:var(--teal)}
.chart{width:100%;height:auto;display:block}.grid{stroke:var(--line)}.axis,.lbl{font-size:11px;fill:var(--muted)}.lbl{fill:var(--navy)}
.fail{fill:var(--bad)}polyline{fill:none;stroke-width:1.4}.wip{stroke:var(--muted)}.queue{stroke:var(--teal)}.busy{stroke:#E0A100}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:var(--muted);margin:6px 0}.legend i{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:5px;vertical-align:-2px;border:1px solid var(--line)}
.cols{display:grid;grid-template-columns:1.25fr 1fr;gap:22px}.list{border:1px solid var(--line);border-radius:8px;max-height:560px;overflow:auto}
.tr{border-bottom:1px solid var(--line)}.tr:last-child{border-bottom:0}
.tr summary{list-style:none;display:grid;grid-template-columns:26px 1fr auto 14px;gap:10px;align-items:center;padding:8px 12px;cursor:pointer}
.tr summary::-webkit-details-marker{display:none}.tr[open] .cv2{transform:rotate(90deg)}.cv2{color:var(--muted);transition:transform .15s}
.ic{width:22px;height:22px;border-radius:50%;display:grid;place-items:center;font-size:12px;font-weight:700;color:#fff}
.ok{background:var(--teal)}.bad{background:var(--bad)}.pm{background:var(--pm)}.tt{font-weight:600}.nt{color:var(--muted);font-size:12px;white-space:nowrap}
.dt{padding:0 12px 10px 48px;font-size:13px}.dt p{margin:4px 0 8px}.sub{font-size:12px;font-variant-numeric:tabular-nums}
.sub th,.sub td{padding:3px 8px;text-align:right;border-bottom:1px solid var(--line)}.sub th:first-child,.sub td:first-child{text-align:left}
.sub tr.chosen td{background:var(--card);font-weight:700;color:var(--teal)}
footer{margin-top:22px;color:var(--muted);font-size:12px}
body.trace-only .top,body.top-only .bottom{display:none}
h3{font-size:14px;margin:12px 0 6px}.m{color:var(--muted);font-size:12px}.ci{color:var(--muted);font-size:11px}
.sw{display:flex;gap:6px;align-items:center;margin:0 0 14px}.sw a{padding:4px 12px;border:1px solid var(--line);border-radius:14px;color:var(--navy);text-decoration:none}
.sw a.on{background:var(--teal);border-color:var(--teal);color:#fff;font-weight:700}
.cols2{display:grid;grid-template-columns:1.3fr 1fr;gap:22px}.set td,.set th{padding:4px 10px 4px 0;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
.set td{font-variant-numeric:tabular-nums;font-weight:700;color:var(--teal);white-space:nowrap}.pt{margin:4px 0;padding-left:18px}
.set td.m{font-weight:400;color:var(--muted);white-space:normal}
body.top-only .mid,body.trace-only .mid,body.mid-only .top,body.mid-only .bottom{display:none}
"""


def build_commit() -> str:
    """Short commit the page was built from: Vercel's build env, else the local git checkout.

    "unknown" when neither exists (a downloaded zip, or a machine without git).
    """
    sha = os.environ.get("VERCEL_GIT_COMMIT_SHA")
    if not sha:
        try:
            r = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                               cwd=Path(__file__).parent)
            sha = r.stdout.strip()
        except FileNotFoundError:  # git not installed
            sha = ""
    return (sha or "unknown")[:7]


def render(sc_name: str, seed: int, results, w0: float, w1: float, weights: dict, site: bool = False) -> str:
    f = results[-1][4]
    legend = "".join(f'<span><i style="background:{STATE_COLOR[s]}"></i>{STATE_LABEL[s]}</span>' for s in STATE_COLOR)
    legend += '<span><i style="background:#D64545;border-radius:50%"></i>breakdown marker</span>'
    qleg = ('<span><i style="background:#5E6B7E"></i>orders in the plant (WIP)</span>'
            '<span><i style="background:#007D83"></i>orders waiting for a press</span>'
            '<span><i style="background:#E0A100"></i>presses moulding</span>')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Pfreimd simulation dashboard · {esc(sc_name)} · seed {seed}</title><style>{CSS}</style></head>
<body><script>if(location.hash)document.body.className=location.hash.slice(1)</script><main>
<header><h1>Gerresheimer Pfreimd simulation dashboard</h1><span class="sub0">scenario <b>{esc(sc_name)}</b>
({esc(SCENARIO_NOTE.get(sc_name, sc_name))}, an order every {f.sc.interarrival:.0f} min on average) · seed {seed} ·
KPIs over weeks {w0 / WEEK + 1:.0f}–{w1 / WEEK:.0f} (day {w0 / DAY:.0f}–{w1 / DAY:.0f}), after a {w0 / WEEK:.0f}-week warm-up · 12 presses, {results[-1][1]["press_util"]:.0%} moulding under PRED-MO</span></header>
{nav(sc_name, seed, site)}
<section class="top">
<h2>PRED-MO on this run</h2><div class="cards">{cards(results)}</div>
<h2>All five policies, same orders and failures (common random numbers)</h2>{kpi_table(results)}
<h2>Press states under PRED-MO</h2><div class="legend">{legend}</div>{gantt_svg(f, w0, w1)}
<h2>Queues under PRED-MO</h2><div class="legend">{qleg}</div>{line_svg(f.samples, w0, w1)}
</section>
<section class="mid">
<h2>Policy settings used in this run</h2>{settings_panel(results)}
<h2>Evidence: 100 held-out scenarios ({esc(sc_name)})</h2>{evidence_panel(sc_name)}
</section>
<section class="bottom"><div class="cols">
<div><h2>Decision trace: why PRED-MO picked each order</h2><div class="list">{trace_decisions(f.policy.decisions, weights)}</div></div>
<div><h2>Breakdowns and preventive maintenance</h2><div class="list">{trace_events(f, w0, w1)}</div></div>
</div></section>
<footer>One seed is one scenario. The claims in results/summary.md use 100 held-out seeds and paired t-tests.
Generated by <code>python -m moulding_sim.dashboard --scenario {esc(sc_name)} --seed {seed}</code>
from commit <code>{esc(build_commit())}</code> on {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC.</footer>
</main></body></html>"""


def build(sc_name: str, seed: int, n_decisions: int = 30, site: bool = False) -> str:
    sc = SCENARIOS[sc_name]
    results = run_all(sc, seed, lambda risk, p: TracedPredictive(risk, limit=n_decisions, start=sc.warmup, **p),
                      factory_cls=RecordingFactory)
    pol = results[-1][4].policy
    weights = {k: getattr(pol, k) for k in ("w_due", "w_setup", "w_spt", "w_risk")}
    return render(sc_name, seed, results, sc.warmup, sc.horizon, weights, site)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="base", choices=list(SCENARIOS))
    ap.add_argument("--seed", type=int, default=100)
    ap.add_argument("--decisions", type=int, default=30, help="dispatch decisions shown in the trace")
    ap.add_argument("--out", type=Path, default=RESULTS / "dashboard.html")
    ap.add_argument("--site", type=Path, metavar="DIR",
                    help="write one linked page per scenario into DIR (index.html = base); ignores --scenario/--out")
    a = ap.parse_args()
    if a.site:
        a.site.mkdir(parents=True, exist_ok=True)
        for sc_name, page in SITE_PAGES.items():
            (a.site / page).write_text(build(sc_name, a.seed, a.decisions, site=True), encoding="utf-8")
            print(f"wrote {a.site / page}")
        return
    a.out.write_text(build(a.scenario, a.seed, a.decisions), encoding="utf-8")
    print(f"wrote {a.out}  (open it in a browser)")


if __name__ == "__main__":
    main()
