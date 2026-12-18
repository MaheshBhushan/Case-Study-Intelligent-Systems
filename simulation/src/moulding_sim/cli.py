"""`moulding-sim` command: one entry point for every module of the package.

  moulding-sim demo --trace 2          # same as python -m moulding_sim.demo --trace 2
  moulding-sim dashboard --site public # every scenario as linked HTML pages
"""

from __future__ import annotations

import runpy
import sys

from . import __version__

COMMANDS = {
    "demo": ("demo", "one scenario, five policies, KPI table and dispatch trace (<30 s)"),
    "dashboard": ("dashboard", "HTML dashboard of one run, or of every scenario with --site DIR"),
    "experiments": ("experiments", "100 held-out scenarios, confidence intervals, paired t-tests"),
    "price-aware": ("price_aware", "PRED-MO vs price-aware PRED-MO-P on the held-out scenarios"),
    "datasheet": ("datasheet", "base demand with datasheet press power (issue #9)"),
    "ablation": ("ablation", "PRED-MO without PM, without risk in dispatch, or with the wear rule's PM"),
    "sensitivity": ("sensitivity", "one-at-a-time sensitivity of 10 assumed parameters"),
    "morris": ("morris", "Morris elementary-effects screening of the same parameters"),
    "optimize": ("optimize", "re-tune SETUP+PM (grid) and PRED-MO (NSGA-II)"),
    "risk": ("risk", "train and evaluate the AI4I 2020 failure-risk model"),
}


def usage() -> str:
    rows = "\n".join(f"  {c:<12} {d}" for c, (_, d) in COMMANDS.items())
    return (f"moulding-sim {__version__}\n\nusage: moulding-sim COMMAND [options]\n\ncommands:\n{rows}\n\n"
            "Run 'moulding-sim COMMAND -h' for the options of one command.")


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        print(usage())
        return
    if argv[0] == "--version":
        print(__version__)
        return
    if argv[0] not in COMMANDS:
        sys.exit(f"unknown command '{argv[0]}'\n\n{usage()}")
    module = COMMANDS[argv[0]][0]
    sys.argv = [f"moulding-sim {argv[0]}", *argv[1:]]
    runpy.run_module(f"moulding_sim.{module}", run_name="__main__", alter_sys=True)
