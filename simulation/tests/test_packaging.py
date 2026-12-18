import json
from importlib import resources

import pytest

from moulding_sim import cli
from moulding_sim.experiments import RESULTS


@pytest.mark.parametrize("name", ["tuned", "rule"])
def test_shipped_settings_match_results(name):
    """An installed wheel has no results/ folder and runs with the shipped copy, so it must be current."""
    shipped = json.loads((resources.files("moulding_sim") / "settings" / f"{name}.json").read_text())
    assert shipped == json.loads((RESULTS / f"{name}.json").read_text())


def test_cli_rejects_unknown_command():
    with pytest.raises(SystemExit, match="unknown command 'demoo'"):
        cli.main(["demoo"])
