# AI-Driven Multi-Objective Optimization of a Medical Injection-Moulding Line

MDM2 Case Study: Intelligent Systems in Production (THD, WS 2026/27).
Team: Kuriakose Vettikattil Raju (team lead), Mahesh Koduri, Saurabhkumar Mahant.
Supervisor: Prof. Dr.-Ing. Hamidreza Heidari.

A simulated case study modelled on the Gerresheimer medical-plastics plant in Pfreimd. The project
compares fixed scheduling rules (FCFS, SPT, setup-aware) with a predictive, multi-objective policy
on a five-station line: drying, clean-room moulding, camera inspection, assembly and clean-room
packaging. The KPIs are lead time, energy, maintenance/downtime and scrap.

**Live dashboard: [pfreimd-dashboard.vercel.app](https://pfreimd-dashboard.vercel.app)**

The dashboard has one page per scenario: low, base and high demand, and harsh (base demand with faster wear).
Each page shows one 12-week run (seed 100) of all five policies, the state of every press under PRED-MO, queue
lengths and a trace of PRED-MO's first 30 dispatch decisions. It also lists the tuned weights the run used and
the results over the 100 held-out seeds for that scenario. Vercel rebuilds it from `main` on every push, so it always shows the
current code and parameters. The page footer names the commit it was built from.

**Run it:** [simulation/RUN.md](simulation/RUN.md) (hosted, installed command-line tool, or from a clone).
**Release v1.0.0** with the wheel and the demo video: [releases](https://github.com/MaheshBhushan/Case-Study-Intelligent-Systems/releases/tag/v1.0.0).

## Architecture

```mermaid
flowchart LR
    T["TARGET<br/>Lower lead time, energy and maintenance time together"]
    I["INPUT<br/>Orders, sensor readings, plant data"] --> A
    subgraph A["APP: medical injection-moulding line, Gerresheimer Pfreimd"]
        S["SYS MODEL<br/>SimPy discrete-event simulation<br/>12 presses, 5 stations"]
        G["ALG<br/>PRED-MO: Random Forest risk + dispatch score + PM + idle-off<br/>tuned by NSGA-II"]
        P["PARAM<br/>4 dispatch weights, PM threshold, idle time"]
        S <--> G
        P -.-> S
        P -.-> G
    end
    A --> O["OUTPUT<br/>Job order, PM and shutdown decisions, KPIs"]
    T -.-> A
```

| Block | In this project |
|---|---|
| **Target** | Minimise lead time (order → QA release), energy per 1,000 good parts and maintenance time at the same time. On-time rate, escaped defects and OEE are guardrails: reported for every policy, not optimised. The benchmark is a tuned non-ML rule (SETUP+PM). |
| **App** | A simulated medical-plastics moulding plant modelled on Gerresheimer Pfreimd, built from public data and literature. |
| **Input** | Orders (product, quantity, due date, mould); per-press sensor readings (air/process temperature, speed, torque, tool wear); plant data (press types and power, drying, changeovers, crews, repairs, QA hold); AI4I 2020 failure data to train the risk model. |
| **Sys model** | SimPy discrete-event simulation: drying → moulding (12 presses, 8 moulds) → camera inspection → assembly → clean-room packaging, with failures, repairs, changeovers and energy use. |
| **Alg** | PRED-MO: a Random Forest predicts each press's failure risk for the next shift; a weighted dispatch score picks the next job; predictive maintenance when risk ≥ threshold; idle presses switch off. NSGA-II (Optuna) tunes it. Baselines: FCFS, SPT, SETUP, SETUP+PM. |
| **Param** | Decision parameters tuned by NSGA-II: `w_due`, `w_setup`, `w_spt`, `w_risk`, `pm_threshold`, `idle_off` ([tuned values](simulation/results/tuned.json)). Plant parameters are assumptions; the sensitivity analysis moves 10 of them to a low and a high value. |
| **Output** | Job sequence per press, maintenance and shutdown decisions, and KPIs per policy, compared on 100 unseen scenarios with paired t-tests. |

## Contents

| Path | What it is |
|---|---|
| `Proposal_Gerresheimer_Pfreimd.docx` | Phase 1 one-page proposal |
| `Presentation_Gerresheimer_Pfreimd.pptx` | Phase 1 concept presentation |
| `Progress_Presentation_Gerresheimer_Pfreimd.pptx` | Phase 2 progress presentation (Phase 1 → Phase 2) |
| `Progress_Presentation_Phase3_Gerresheimer_Pfreimd.pptx` (+ `.pdf`) | Phase 3 presentation (24 Nov): methodology, how PRED-MO works, sensitivity analysis, tests/CI, issues board. Rebuild with `tools/build_phase3_deck.py` |
| `Presentation_8Dec_Gerresheimer_Pfreimd.pptx` | 8 Dec presentation: code structure, algorithms, live demo, dashboard |
| `Presentation_22Dec_Gerresheimer_Pfreimd.pptx` (+ `.pdf`) | 22 Dec presentation: run instructions, packaging status, final results (the demo video is on the v1.0.0 release). Rebuild with `tools/build_22dec_deck.py` |
| `simulation/` | SimPy model, AI4I 2020 failure-risk model, Optuna NSGA-II tuning, experiments, dashboard, tests ([details](simulation/README.md), [run instructions](simulation/RUN.md), [parameter sources](simulation/docs/PARAMETER_SOURCES.md)) |
| `vercel.json` | Vercel build of the live dashboard: installs `uv`, builds the four scenario pages, serves `public/` |
| `tools/` | Deck builders, `claims.py` (every presented number, computed from `simulation/results/`) and `verify_numbers.py` (checks code → results → slides, READMEs and dashboard) |

## Status

The simulation is at **model v2**, packaged as `moulding-sim` 1.0.0. It has:
- 12 presses in 3 tonnage classes and 8 moulds with limited copies;
- campaign lots, setter and maintenance crews, and press failure modes;
- energy by press drive type, OEE, camera inspection errors and GMP QA release;
- a non-ML maintenance-rule baseline and an ablation of PRED-MO's parts;
- energy cost under a time-of-day electricity price profile, and a price-aware PRED-MO variant;
- a one-at-a-time sensitivity analysis and a Morris screening on 10 assumed parameters;
- a check of 27 parameters against public datasheets and literature, with a re-run at datasheet press power;
- a live demo with a decision trace and a dashboard with four scenario pages, deployed live on every push;
- one command-line tool, `moulding-sim`, built as a wheel and installed into a clean environment in CI.

Main result over the 100 held-out seeds at base demand, PRED-MO against the tuned non-ML wear rule: lead time
−2.5 %, energy per good part −3.0 %, maintenance time −3.8 % (p = 0.013), all from paired t-tests. Details and
every scenario: [simulation/README.md](simulation/README.md#results).

Still open (tracked on the [issues board](https://github.com/MaheshBhushan/Case-Study-Intelligent-Systems/issues)):
- the final report and presentation (#10).

All plant parameters are synthetic and literature-based; Gerresheimer publishes no operational data.

```bash
cd simulation && uv sync --locked && uv run pytest -q
uv run moulding-sim dashboard --site site   # the four pages of the live site
```
