"""Map Studio's plan editor (web/studio.js planEditor, checkPlan, plansTab) and the panel's confirm dialog (web/app.js
confirmDialog). The server's check (POST /api/plans/check) decides whether a plan can be sent: the editor asks it after
each change, shows its reason and keeps Send off; every row stays pickable. The list names every sidewalk, patrol lines
and path memory too; only snow sidewalks are offered to pick, plus any already in the plan."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.node      # tests/conftest.py: skipped without node, fails in CI


@pytest.fixture(scope="module")
def r() -> dict:
    out = subprocess.run([shutil.which("node"), str(ROOT / "tests" / "plan_editor_flow.cjs")],
                         capture_output=True, encoding="utf-8", timeout=60, check=True).stdout
    return json.loads(out)


def test_the_servers_reason_is_shown_and_send_waits_for_it(r):
    assert r["refused"]["off"] == 0 and r["refused"]["send"] is False
    assert r["refused"]["why"] == ["Can't send: a plan with a sidewalk is a snow plan: “Back lawn” is not for the snow "
                                   "blower; take it out or make a plan of its own."]
    assert r["fine"] == {"why": [], "send": True, "sendLabel": "Send to robot…"}
    assert r["unanswered"] is True                       # no answer from the check: the save checks again
    assert r["untouched"] == []                          # a new plan, nothing picked or typed yet: no nagging


def test_a_change_asks_the_server_with_the_saves_body_and_only_the_last_answer_counts(r):
    assert r["asked"] == {"method": "POST", "url": "/api/plans/check",
                          "body": {"id": None, "name": "Snow walk", "areaIds": [40, 11]}}
    assert r["afterToggle"]["check"]["ok"] is False and r["afterToggle"]["rendered"]
    assert r["debounced"] == 1


def test_only_snow_sidewalks_are_offered_but_one_in_the_plan_can_be_taken_out(r):
    assert r["patrol"] == ["plan:areas:11", "plan:areas:12", "plan:areas:13*", "plan:sidewalks:40",
                           "plan:sidewalks:41*"]                 # the patrol line is in the plan; the path memory isn't


def test_the_list_names_every_sidewalk_and_new_plan_works_with_sidewalks_only(r):
    assert r["listNames"] == ["Hedge line → Side strip"]
    assert r["newPlanWithWalksOnly"] is True


def test_head_tags_are_plain_tags_not_toggles(r):
    assert r["tags"] == [["Lawn mower", "headtag on h3", None], ["Snow blower", "headtag on h1", None],
                         ["Snow blower", "headtag on h1", None]]


def test_the_confirm_dialog_is_labelled_modal_and_starts_on_cancel(r):
    d = r["dialog"]
    assert (d["role"], d["modal"], d["labelled"]) == ("dialog", "true", "dialog-title")
    assert d["title"] == "Send “Snow walk” to the robot?"
    assert d["buttons"] == [["Send to robot", "btn pri"], ["Cancel", "btn"]]         # the action first
    assert d["inert"] and d["focus"] == "Cancel" and d["open"]


def test_no_key_reaches_the_page_while_it_is_open(r):
    assert r["dialog"]["pageKeysWhileOpen"] == 0 and r["dialog"]["pageKeysAfter"] == 1


def test_esc_closes_it_and_gives_focus_back(r):
    d = r["dialog"]
    assert d["esc"] is False and d["after"] == {"open": False, "inert": False, "focusBack": True, "flag": None}


def test_focus_falls_back_to_the_same_control_or_return_to(r):
    assert r["dialog"]["focusByKey"] and r["dialog"]["focusReturnTo"]


def test_the_action_confirms_a_danger_one_is_red_and_a_click_outside_cancels(r):
    d = r["dialog"]
    assert d["dangerClass"] == "btn danger" and d["action"] is True
    assert d["insideStaysOpen"] and d["outside"] is False
