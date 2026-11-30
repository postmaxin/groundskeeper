"""Map Studio's Snow tab (web/studio.js snowSettings): the snow blower's settings, read only, with the four states of
docs/dev/ui-design.md (Loading…, the rows, the error with Try again) and Fine control for the robot's other values."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.node      # tests/conftest.py: skipped without node, fails in CI


@pytest.fixture(scope="module")
def r() -> dict:
    out = subprocess.run([shutil.which("node"), str(ROOT / "tests" / "snow_settings_flow.cjs")],
                         capture_output=True, encoding="utf-8", timeout=60, check=True).stdout
    return json.loads(out)


def test_it_reads_the_features_settings_and_says_loading_meanwhile(r):
    assert r["loading"] == {"text": "Snow settings Fine controlRefreshLoading…", "key": "snow",
                            "url": "GET /api/snow-settings/sidewalks/30"}


def test_the_rows_come_in_the_apps_sections_with_a_dash_for_no_value(r):
    assert r["sections"] == ["First pass", "Area"]
    assert r["rows"] == [["Auger speed mode", "1700 · Balanced"], ["Moving speed", "—"], ["Overlap", "30 cm"]]
    assert r["defaults"] is True and r["calls"] == 1


def test_fine_control_adds_the_robots_other_values(r):
    assert r["fine"] == ["First pass", "Area", "Not in the app"]


def test_a_failed_read_says_why_and_offers_try_again(r):
    assert r["refreshing"] is True
    assert r["error"] == ["Could not load the snow settings: the robot did not answer (TimeoutError)."]
    assert r["errorButtons"] == ["Try again"]
    assert r["recovered"] == 4


def test_another_feature_gets_its_own_read(r):
    assert r["other"] == "GET /api/snow-settings/areas/7"


def test_refresh_stays_focusable_while_loading_and_try_again_hands_focus_to_it(r):
    # aria-disabled keeps the button (and keyboard focus) across the redraw; disabled would drop focus to the page
    assert r["busyButton"] == {"key": "snow:refresh", "ariaDisabled": "true"}            # no disabled attribute
    assert r["callsWhileBusy"] == 1
    assert r["errorKey"] == "snow:refresh"


def test_the_read_is_kept_for_the_open_feature_and_forgotten_when_the_selection_moves_on(r):
    assert r["keptForSame"] == 0 and r["forgotten"] is True and r["readAgain"] == 1
    assert r["forgottenOnDeselect"] is True
