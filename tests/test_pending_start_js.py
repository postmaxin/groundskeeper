"""A scheduled run's Start it moves the robot, so it takes two taps like the emergency card's (docs/dev/ui-design.md →
Confirming): the first arms it for 4 s, a bounce is ignored, the second starts, and waiting cancels. Run in node
against stubs (no browser, no robot)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
needs_node = pytest.mark.node      # tests/conftest.py: skipped without node, fails in CI


@pytest.fixture(scope="module")
def r() -> dict:
    out = subprocess.run([shutil.which("node"), str(ROOT / "tests" / "pending_start_flow.cjs")],
                         capture_output=True, encoding="utf-8", timeout=60, check=True).stdout
    return json.loads(out)


@needs_node
def test_the_first_tap_arms_and_sends_nothing(r):
    assert r["unarmed"] == {"label": "Start it", "nofocus": None}
    first = r["firstTap"]
    assert first["sent"] == 0 and first["armed"]
    assert first["label"].startswith("Tap again to start") and first["nofocus"] and "armed" in first["cls"]


@needs_node
def test_a_second_tap_too_soon_is_a_bounce(r):
    assert r["tooQuick"] == {"sent": 0, "stillArmed": True}


@needs_node
def test_the_second_tap_starts_once(r):
    assert r["secondTap"] == {"sent": ["/api/schedule/pending/confirm"], "armAfter": None}


@needs_node
def test_waiting_cancels_and_a_later_tap_arms_again(r):
    assert r["expired"] == {"sent": 1, "arm": None}
    assert r["onSchedule"] == {"redrawn": True, "sent": 1}       # on Schedule too, and it only arms


@needs_node
def test_the_button_never_keeps_focus(r):
    assert r["blurs"] >= 5
