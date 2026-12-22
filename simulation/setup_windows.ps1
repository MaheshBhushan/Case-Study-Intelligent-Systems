# Set up and run the whole Pfreimd simulation on Windows. No admin rights and no git needed.
# Run in any PowerShell window:
#   irm https://raw.githubusercontent.com/MaheshBhushan/Case-Study-Intelligent-Systems/main/simulation/setup_windows.ps1 | iex
# Steps: install uv (it brings Python 3.12 and every pinned package), download the code, run the
# tests, the demo, the dashboard, then the full 100-seed experiment and compare it with GitHub.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # Invoke-WebRequest is very slow with its progress bar
$repo = "MaheshBhushan/Case-Study-Intelligent-Systems"
$dest = Join-Path $HOME "pfreimd-sim"

function Run-Step($title, [scriptblock]$cmd) {
    Write-Host "`n=== $title" -ForegroundColor Cyan
    & $cmd
    if ($LASTEXITCODE -ne 0) { throw "Step failed: $title (exit code $LASTEXITCODE)" }
}

Write-Host "=== 1/6 uv" -ForegroundColor Cyan
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    powershell -ExecutionPolicy ByPass -NoProfile -c "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = (Join-Path $HOME ".local\bin") + [IO.Path]::PathSeparator + $env:Path
}
uv --version

Write-Host "`n=== 2/6 download the code from GitHub (main)" -ForegroundColor Cyan
$zip = Join-Path ([IO.Path]::GetTempPath()) "pfreimd-sim.zip"
Invoke-WebRequest "https://codeload.github.com/$repo/zip/refs/heads/main" -OutFile $zip
if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
Expand-Archive $zip -DestinationPath $dest
$sim = Join-Path (Join-Path $dest "Case-Study-Intelligent-Systems-main") "simulation"
Set-Location $sim
Copy-Item (Join-Path "results" "runs.csv") (Join-Path "results" "runs_github.csv")

Run-Step "3/6 install Python 3.12 and the pinned packages" { uv sync --locked }
Run-Step "4/6 tests" { uv run pytest -q }
Run-Step "5/6 demo: one scenario, five policies, two explained decisions" { uv run moulding-sim demo --trace 2 }
Run-Step "5/6 dashboard: four scenario pages" { uv run moulding-sim dashboard --site site }
$page = Join-Path (Join-Path $sim "site") "index.html"
if ($env:OS -eq "Windows_NT") { Start-Process $page }

Write-Host "`nFull experiment: 2,000 runs, about 15-40 min on a laptop." -ForegroundColor Yellow
Run-Step "6/6 full experiment (100 held-out seeds)" { uv run moulding-sim experiments }
$check = @'
import pandas as pd
key = ["policy", "scenario", "seed"]
a = pd.read_csv("results/runs_github.csv").sort_values(key).reset_index(drop=True)
b = pd.read_csv("results/runs.csv").sort_values(key).reset_index(drop=True)
num = a.select_dtypes("number").columns
diff = ((a[num] - b[num]).abs() / a[num].abs().clip(lower=1e-12)).max().max()
print(f"{len(b)} runs, largest relative difference to the GitHub results: {diff:.1e}")
print("RESULT: identical to GitHub" if diff < 1e-9 else "RESULT: DIFFERENT from GitHub")
'@
Set-Content -Path "compare_runs.py" -Value $check -Encoding ascii
Run-Step "compare with the results on GitHub" { uv run python compare_runs.py }

Write-Host "`nDone. Project folder: $sim" -ForegroundColor Green
Write-Host "Dashboard: $page"
Write-Host "Results table: $(Join-Path $sim 'results\summary.md')"
