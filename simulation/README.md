<h1 align="center">moulding-sim</h1>
<p align="center">A SimPy model of a 12-press medical injection-moulding plant. It tests whether ML-driven maintenance and tuned dispatching beat fixed rules.</p>

<p align="center">
  <a href="https://github.com/MaheshBhushan/Case-Study-Intelligent-Systems/actions/workflows/ci.yml"><img src="https://github.com/MaheshBhushan/Case-Study-Intelligent-Systems/actions/workflows/ci.yml/badge.svg" alt="tests"></a>
  <img src="https://img.shields.io/github/last-commit/MaheshBhushan/Case-Study-Intelligent-Systems" alt="last commit">
</p>

<p align="center">
  <a href="https://pfreimd-dashboard.vercel.app"><b>Live dashboard</b></a> ·
  <a href="results/summary.md">Full results</a> ·
  <a href="results/paired_tests.csv">Paired tests</a> ·
  <a href="../Bibliography_Report/Bibliography_Report_Gerresheimer_Pfreimd.pdf">Bibliography report</a> ·
  <a href="../README.md">Case study</a>
</p>

<p align="center"><a href="https://pfreimd-dashboard.vercel.app"><img src="results/dashboard.png" alt="Dashboard of one run: KPI cards, policy comparison, press Gantt and queues" width="900"></a></p>

The [live dashboard](https://pfreimd-dashboard.vercel.app) is rebuilt by Vercel from `main` on every push (`../vercel.json`), so it always shows the current code. Its footer names the commit.

## Overview

Injection-moulding plants for medical devices lose time and energy in three places: long GMP changeovers, unplanned press breakdowns and presses idling between lots. Fixed dispatching rules such as FCFS or shortest-processing-time do not account for any of these together.

This model uses the Gerresheimer site in Pfreimd as a public reference case. It compares five policies on the same randomised scenarios. The AI policy (`PRED-MO`) does two things:
- it triggers preventive maintenance from a Random Forest failure-risk model trained on AI4I 2020;
- it dispatches with weights tuned by Optuna NSGA-II against three objectives: lead time, energy and maintenance time.

> [!IMPORTANT]
> All plant parameters are synthetic and based on the literature. Gerresheimer publishes no operational data. The results compare policies with each other. They are not predictions for the real plant.

## Quickstart

```bash
git clone https://github.com/MaheshBhushan/Case-Study-Intelligent-Systems.git
cd Case-Study-Intelligent-Systems/simulation
uv sync --locked                           # Python 3.12, versions pinned in uv.lock
uv run pytest -q                           # 41 tests
uv run moulding-sim demo --trace 2         # one scenario, five policies, dispatch trace
uv run moulding-sim dashboard --site site  # the four pages of the live dashboard -> site/
uv run moulding-sim experiments            # 100 held-out scenarios -> results/summary.md
```

Or install only the command-line tool: `uv tool install "git+https://github.com/MaheshBhushan/Case-Study-Intelligent-Systems#subdirectory=simulation"`. [RUN.md](RUN.md) lists every command, what it writes, and how to check the numbers.

`experiments` reads the committed `results/tuned.json` and `results/rule.json`. It trains the risk model on first use, which downloads AI4I 2020 into `data/` and caches the model in `models/`. Options: `--seeds 100-199 --scenarios base,high --workers 8`.

`dashboard` runs the same scenario as `demo` and writes one offline HTML page: KPI cards, the five-policy table, a Gantt of all press states, queue lengths, the tuned settings the run used, the 100-seed results for the scenario, a decision trace and a list of breakdowns and PM stops. Options: `--scenario high --seed 123 --decisions 30 --out FILE`, or `--site DIR` for one linked page per scenario.

<details>
<summary>Re-tune from scratch (tens of minutes on 8 cores)</summary>

```bash
uv run python -m moulding_sim.risk                                    # train + evaluate risk model
uv run python -m moulding_sim.optimize --train-seeds 3 --generations 12  # settings behind the committed tuned.json
```

`optimize` runs a grid search for the `SETUP+PM` rule (`rule.json`, `rule_grid.csv`). It then runs NSGA-II for `PRED-MO` (`tuned.json`, `pareto.csv`, `trials.csv`). With no flags, the defaults are 4 seeds × 10 generations, which do not reproduce the committed files.
</details>

## Model

```mermaid
flowchart LR
  O[Orders<br/>Poisson, 10% rush] --> D[Drying] --> M[Moulding<br/>12 presses, 8 moulds] --> C[Camera inspection] --> A[Assembly] --> P[Clean-room packaging] --> Q[GMP QA release]
  R[Risk model<br/>RF on AI4I 2020] -. failure risk per shift .-> M
```

| Part | What is modelled |
|---|---|
| Presses | 4 × 80 t all-electric, 5 × 150 t hybrid, 3 × 250 t hydraulic, each with its own busy and idle power |
| Moulds | 8 moulds with 2–3 copies each. Each mould fits only certain press classes, and each copy is on a press, in the rack or in the toolroom |
| Orders | 10 products in PP, ABS, POM and PC. Drying takes 0–240 min depending on the material. Campaign lots are 20k–900k parts |
| Changeovers | 45 min GMP line clearance, plus 165 min for a mould change or 40 min for a material purge. Setters: 3 per day shift, 1 at night |
| Failures | Screw wear and fouling build up while a press runs. Each shift, a sensor reading is checked against the AI4I failure rules, which are mapped to press components. Mean repair times are 3–24 h depending on the failure mode (lognormal). Press repairs need one of 2 technicians; mould damage goes to the toolroom |
| Energy | Power by drive type and state, plus a fixed 120 kW clean-room HVAC load. Reported as kWh and as EUR per 1,000 good parts, priced with an hourly day-ahead profile (`PRICE_PROFILE` in `config.py`, 70–160 EUR/MWh) |
| Quality | Defect rate rises with screw wear. The camera misses 2 % of defects and falsely rejects 0.3 % of good parts. QA release hold has a mean of 48 h |

Each seed is one randomised scenario, and every policy runs on the same seeds (common random numbers). Orders are released for 12 weeks. KPIs are measured over weeks 4–12, after a 3-week warm-up. There are four scenarios: `low`, `base` and `high` demand (presses moulding 69 / 80 / 89 % of the time), and `harsh` (faster wear at base demand).

## Policies

| Policy | Dispatch | Maintenance |
|---|---|---|
| FCFS | First come, first served | Reactive |
| SPT | Shortest processing time | Reactive |
| SETUP | Fewest changeover minutes | Reactive |
| SETUP+PM | Fewest changeover minutes | PM when screw wear passes `wear_limit` (tuned non-ML rule) |
| PRED-MO | Weighted score of due-date slack, setup time, processing time and risk; shuts presses down after `idle_off` min idle | PM when predicted risk ≥ `pm_threshold` |

`SETUP+PM` and `PRED-MO` were both tuned on the same training scenarios: seeds 0–2 at `base` and `high` demand. Engineered features (ΔT, power, strain) raise the risk model's held-out F1 on AI4I from 0.68 to 0.88 (ROC-AUC 0.97).

The tuned settings ([`results/tuned.json`](results/tuned.json)) are the Pareto point closest to the ideal after NSGA-II ran 12 generations × 16 = 192 trials (16 Pareto-optimal settings):

| Setting | Value | Meaning |
|---|---|---|
| `w_due` | 0.202 | weight on due-date slack (days) |
| `w_setup` | 1.091 | weight on changeover time (minutes / 255) |
| `w_spt` | 1.479 | weight on processing time (days) |
| `w_risk` | 0.196 | weight on predicted failure risk |
| `pm_threshold` | 0.068 | PM before a shift when predicted failure risk ≥ this value |
| `idle_off` | 27.0 min | an idle press switches off after this time |

`SETUP+PM` uses `wear_limit` = 180 and `fouling_limit` = 99.0 ([`results/rule.json`](results/rule.json)), the grid point with the least maintenance time.

## Results

These are means over 100 held-out scenarios (seeds 100–199) that no policy saw during tuning. The `harsh` scenario was never used for tuning. Lead time runs from order to QA release.

| Scenario | Policy | Lead time (h) | On time | kWh / 1,000 good parts | OEE | Escaped (ppm) | Maintenance (h) |
|---|---|---|---|---|---|---|---|
| base | FCFS | 201 ± 3 | 95.2 % | 13.7 | 0.820 | 463 | 572 |
| base | SETUP+PM | 200 ± 3 | 95.1 % | 13.6 | 0.838 | 404 | 364 |
| base | PRED-MO | 195 ± 3 | 96.5 % | 13.2 | 0.831 | 393 | 350 |
| high | FCFS | 246 ± 8 | 91.1 % | 13.0 | 0.820 | 465 | 643 |
| high | SETUP+PM | 239 ± 7 | 90.8 % | 12.9 | 0.843 | 403 | 400 |
| high | PRED-MO | 227 ± 6 | 94.2 % | 12.7 | 0.836 | 397 | 392 |
| harsh | FCFS | 206 ± 4 | 94.9 % | 13.8 | 0.809 | 497 | 745 |
| harsh | SETUP+PM | 201 ± 3 | 95.0 % | 13.7 | 0.832 | 431 | 446 |
| harsh | PRED-MO | 197 ± 3 | 96.3 % | 13.3 | 0.825 | 422 | 448 |

`±` is the 95 % confidence interval. All policies and scenarios are in [`results/summary.md`](results/summary.md).

What the paired tests show ([`paired_tests.csv`](results/paired_tests.csv)):
- **Preventive maintenance of any kind beats reactive repair.** It cuts maintenance time by 36–40 %.
- **PRED-MO and the wear rule need about the same maintenance time.** The difference is −3.8 % to +0.5 %, significant only at base demand (p = 0.013).
- **PRED-MO wins on the other KPIs** against the wear rule in the three scenarios above, with p < 0.001 for each: lead time is 2.0–5.1 % shorter, energy per good part is 1.4–3.1 % lower and escaped defects are 1.6–2.8 % lower.
- **The wear rule has slightly higher OEE** (0.838 vs 0.831 at base demand). PRED-MO's presses lose more time warming up again after an idle shutdown and on more changeovers.
- **SPT is the strongest lead-time rule.** PRED-MO's lead time is −0.6 % against SPT at base demand (p < 0.001) and −0.3 % at high demand (p = 0.322, not significant), while its energy per good part changes by −2.0 % to −3.8 % and its maintenance time by −38.7 % to −39.1 % against SPT.

The ablation at base demand (`moulding-sim ablation`, [`ablation_summary.csv`](results/ablation_summary.csv)) shows where the gains come from. With the risk model deciding PM, PRED-MO has 35 % fewer breakdowns than with the wear rule deciding PM, but 72 % more planned stops, and 3.1 % less maintenance time (p = 0.023; not significant at high or harsh demand). Adding risk to the dispatch score has no measurable effect. With the wear rule deciding PM, 86 % of PRED-MO's lead-time gain and 90 % of its energy gain over SETUP+PM remain, so most of the gain comes from the tuned dispatch and the idle shutdown.

### Price-aware timing

`moulding-sim price-aware` adds two untuned rules to PRED-MO for peak-price hours (≥ 120 EUR/MWh, 07–09 h and 16–21 h): an idle press switches off at once, and PM is brought forward when the risk reaches 70 % of the threshold. On the same 100 seeds at base demand ([`results/price_aware.md`](results/price_aware.md)) PRED-MO-P pays a 0.20 % lower average price for press energy, but its energy cost does not fall significantly (+0.21 %, p = 0.063). It uses 0.33 % more energy per good part (p = 0.004), its lead time is 0.65 % longer (p < 0.001) and it needs 19.90 % more maintenance time. PRED-MO stays the recommended policy.

### Datasheet press power

[`docs/PARAMETER_SOURCES.md`](docs/PARAMETER_SOURCES.md) checks 27 model parameters against public datasheets and literature: 9 are consistent, 6 high, 1 low, and 11 have no public source. The largest gap is busy press power: measured averages are about half of the model's 14 / 24 / 38 kW. `moulding-sim datasheet` re-runs base demand at 7 / 12 / 19 kW on the 100 held-out seeds ([`results/datasheet.md`](results/datasheet.md)). PRED-MO keeps every advantage over the wear rule, and its energy advantage grows from −3.0 % to −4.8 %. Lead time and maintenance time do not change, because power does not affect any decision.

### Sensitivity

`uv run python -m moulding_sim.sensitivity --seeds 100-129` moves each of 10 assumed parameters (demand, wear rate, repair time, technicians, setters, mould change, PM duration, QA hold, HVAC, camera detection) to a low and a high value, one at a time, at base demand. FCFS, SETUP+PM and PRED-MO run on the same 30 seeds per level with the tuned settings frozen. Output: [`results/sensitivity.md`](results/sensitivity.md).

- PRED-MO has shorter lead time and lower energy than the wear rule at all 21 levels (lead time −0.5 % to −4.2 %, energy −2.4 % to −5.6 %). Every case is significant except lead time at low demand.
- Maintenance time depends on the assumptions. PRED-MO needs more maintenance than the wear rule when repairs are short (×0.5, +8.9 %) or PM takes 240 min (+8.6 %). It needs less when repairs are long (×1.5, −6.2 %) or PM takes 60 min (−12.7 %).
- PRED-MO lets more defects escape only at high wear (+2.2 %). Its OEE is 0.7–1.1 % lower at every level.

This analysis is one-at-a-time, so it does not test interactions between parameters. `uv run python -m moulding_sim.morris` adds a Morris elementary-effects screening over all 10 parameters at once ([`results/morris.md`](results/morris.md)).

## Limitations

- There is no real plant data. AI4I 2020 is a milling dataset, used here as a stand-in failure signal.
- Press power, crew sizes, repair times and lot sizes are assumptions. The sensitivity analysis covers most of them and the datasheet run covers press power, but nothing covers lot sizes.
- HVAC is modelled as a fixed load, so energy differences at plant level stay small. The time-of-day price profile is stylised, and the price-aware rules were not tuned.
- Assembly is one processing step per lot, not a multi-part bill of materials.

## Repository structure

```
src/moulding_sim/
  cli.py          the moulding-sim command: one subcommand per module below
  config.py       plant, presses, moulds, products, crews, scenarios
  model.py        SimPy plant: moulds, crews, failures, energy, inspection, QA, KPIs
  policies.py     FCFS, SPT, SETUP, SETUP+PM, PRED-MO, price-aware PRED-MO-P
  risk.py         AI4I download, features, Random Forest, fast tree evaluation
  experiments.py  replications, confidence intervals, paired tests
  optimize.py     rule grid search, NSGA-II tuning, Pareto front
  sensitivity.py  one-at-a-time sensitivity of the assumed parameters
  morris.py       Morris elementary-effects screening (interactions)
  ablation.py     PRED-MO without PM, without risk in dispatch, or with the wear rule's PM
  price_aware.py  PRED-MO vs price-aware PRED-MO-P
  datasheet.py    base demand with datasheet press power (issue #9)
  demo.py         live demo: one scenario, all policies, dispatch trace
  dashboard.py    HTML dashboard: one page per scenario with run, settings, evidence and decision trace
  settings/       copy of results/tuned.json and rule.json shipped in the wheel
docs/             parameter sources (datasheet check of issue #9)
tests/            CRN, flow, moulds/setups, night shift, energy, camera, QA hold, AI4I rules, policies, packaging
results/          tuned parameters, Pareto front, summaries, paired tests, ablation, price-aware, datasheet
RUN.md            run instructions
```

## Team

MDM2 case study *Intelligent Systems in Production*, Technische Hochschule Deggendorf, WS 2026/27.
Kuriakose Vettikattil Raju (team lead), Mahesh Koduri, Saurabhkumar Mahant. Supervisor: Prof. Dr.-Ing. Hamidreza Heidari.
