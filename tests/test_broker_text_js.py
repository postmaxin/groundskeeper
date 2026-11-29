"""Health → Link names the Yarbo cloud broker in plain words, without its address (web/app.js brokerText)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.node      # tests/conftest.py: skipped without node, fails in CI


def texts() -> dict:
    out = subprocess.run([shutil.which("node"), str(ROOT / "tests" / "broker_text_flow.cjs")],
                         capture_output=True, encoding="utf-8", timeout=60, check=True).stdout
    return json.loads(out)


def test_each_broker_kind_reads_in_plain_words_without_its_address():
    r = texts()
    assert r["new"] == "new broker"
    assert r["legacy"] == "legacy broker"


def test_the_demo_robot_and_no_broker_yet_still_say_something():
    r = texts()
    assert r["demo"] == "demo robot"
    assert r["none"] == "not known yet"
