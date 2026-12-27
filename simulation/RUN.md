# Run instructions

Three ways to run the simulation, from no install at all to reproducing every result file.
All commands work on Linux, macOS and Windows (PowerShell). Python 3.12 is installed by `uv` when it is missing.

## A. No install: the hosted dashboard

Open **[pfreimd-dashboard.vercel.app](https://pfreimd-dashboard.vercel.app)**. Vercel rebuilds it from `main` on every push, so it shows the current code and parameters; the footer names the commit.

- The switcher at the top shows four scenarios: `low`, `base` and `high` demand, and `harsh` (base demand with faster wear). Each page is one 12-week run (seed 100) of all five policies.
- **Policy settings used in this run** lists the tuned weights and thresholds that PRED-MO and SETUP+PM actually ran with.
- **Evidence** shows the means over the 100 held-out seeds and the paired t-tests for the selected scenario, read from `results/`.

## B. Install the command-line tool

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) once. Then:

```bash
uv tool install "git+https://github.com/MaheshBhushan/Case-Study-Intelligent-Systems#subdirectory=simulation"
moulding-sim --help
moulding-sim demo --trace 2
```

The installed tool works from any folder. The first command that needs the failure-risk model downloads AI4I 2020 (about 0.5 MB, CC BY 4.0) from the UCI repository and trains the model in a few seconds. It writes `data/` and `models/` into the current folder, or into `$MOULDING_SIM_HOME` when that is set. The tuned settings ship inside the package.

Alternatively, download the wheel from the [v1.0.0 release](https://github.com/MaheshBhushan/Case-Study-Intelligent-Systems/releases/tag/v1.0.0) and run `uv tool install moulding_sim-1.0.0-py3-none-any.whl`.

## C. From a clone: reproduce everything

```bash
git clone https://github.com/MaheshBhushan/Case-Study-Intelligent-Systems.git
cd Case-Study-Intelligent-Systems/simulation
uv sync --locked          # Python 3.12 and the exact versions in uv.lock
uv run pytest -q          # the test suite
```

| Command (prefix `uv run`) | What it does | Writes |
|---|---|---|
| `moulding-sim demo --trace 2` | One scenario, five policies, KPI table and two traced dispatch decisions | stdout |
| `moulding-sim dashboard` | The same run as one offline HTML page | `results/dashboard.html` |
| `moulding-sim dashboard --site site` | The four linked scenario pages of the hosted dashboard | `site/*.html` |
| `moulding-sim experiments` | 100 held-out seeds × 4 scenarios × 5 policies, 95 % intervals, paired t-tests | `results/runs.csv`, `summary.*`, `paired_tests.csv` |
| `moulding-sim price-aware` | PRED-MO against price-aware PRED-MO-P on the held-out seeds | `results/price_aware*` |
| `moulding-sim datasheet` | Base demand with datasheet press power (issue #9) | `results/datasheet*` |
| `moulding-sim ablation` | PRED-MO without PM, without risk in dispatch, or with the wear rule's PM | `results/ablation*` |
| `moulding-sim sensitivity` | One-at-a-time sweep of 10 assumed parameters | `results/sensitivity*` |
| `moulding-sim morris` | Morris screening of the same parameters | `results/morris*` |
| `moulding-sim optimize --train-seeds 3 --generations 12` | Re-tune SETUP+PM and PRED-MO (settings behind the committed files) | `results/tuned.json`, `rule.json`, `rule_grid.csv`, `pareto.csv`, `trials.csv` |
| `moulding-sim risk` | Train and evaluate the risk model on AI4I 2020 | `models/risk_rf-sklearn<version>.joblib` |

The demo and the dashboard take well under a minute. Every other command simulates hundreds to thousands of 12-week runs, spread over all cores: about 5 s for a PRED-MO run on one core, well under a second for the rule-based policies. Use `--workers N` to limit the cores and `--seeds 100-109` for a quick, smaller run. Seeded random streams and the versions pinned in `uv.lock` make the results identical on every machine.

`python -m moulding_sim.<module>` works too, for example `uv run python -m moulding_sim.demo`.

## D. Windows, one command, no admin rights

```powershell
irm https://raw.githubusercontent.com/MaheshBhushan/Case-Study-Intelligent-Systems/main/simulation/setup_windows.ps1 | iex
```

`setup_windows.ps1` installs uv in the user folder and downloads `main` as a zip, so git is not needed. It then runs the tests, the demo, the dashboard (opened in the browser) and the full 100-seed experiment. Last, it compares the new `runs.csv` with the copy from GitHub. The project ends up in `%USERPROFILE%\pfreimd-sim`.

## Check the numbers

`tools/verify_numbers.py` checks the whole chain from code to slides:

```bash
cd simulation
uv run --with python-pptx python ../tools/verify_numbers.py --live https://pfreimd-dashboard.vercel.app
```

1. It re-simulates a sample of every committed raw-run file and requires identical values.
2. It recomputes every summary and test table from the raw runs, and checks that the tuned settings are the ones the tuning files select.
3. It requires every number in the READMEs, this file and the deck (`--deck`) to come from `tools/claims.py`, which computes them from `results/`.
4. It rebuilds the dashboard and compares its settings and evidence panels with `results/`, and the live site with the fresh build.

## Troubleshooting

| Problem | Fix |
|---|---|
| `uv: command not found` | Install uv, then open a new terminal |
| No internet for the AI4I download | Copy `ai4i2020.csv` into `data/` next to where you run the command |
| A run uses all cores | Add `--workers 2` |
| `uv sync --locked` reports an outdated lockfile | You edited `pyproject.toml`; run `uv lock` |
