"""Live's status card at rest: kept for what charging says (a problem or a no-charging period), a firmware update, an
error or a run; left out when it would only repeat the state (web/app.js statusCardShown, #248)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.node      # tests/conftest.py: skipped without node, fails in CI


def shown() -> dict:
    out = subprocess.run([shutil.which("node"), str(ROOT / "tests" / "status_card_flow.cjs")],
                         capture_output=True, encoding="utf-8", timeout=60, check=True).stdout
    return json.loads(out)


def test_a_scheduled_no_charging_period_keeps_the_card_on_the_dock():
    r = shown()
    assert r["noChargePeriod"] is True
    assert r["idleNoChargePeriod"] is True


def test_charging_problems_firmware_errors_and_runs_keep_it():
    r = shown()
    assert r["failed"] is True and r["hot"] is True
    assert r["ota"] is True and r["error"] is True and r["run"] is True and r["mowing"] is True


def test_plain_rest_leaves_it_out():
    r = shown()
    assert r["docked"] is False
    assert r["charging"] is False
