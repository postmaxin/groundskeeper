"""Firmware update reports (device/ota_feedback, #232), with made-up messages: kept, shown, noted, and a start held."""
import json
import time

import pytest

from app import control, why
from tests.test_phase2 import good_ctx, make_controller, run
from tests.test_poses import _recorder

SN = "YB0000DEMO0001"
TOPIC = f"snowbot/{SN}/device/ota_feedback"
SECRET = "dep-0000-synthetic-id"


def ota(**fields):
    return {"deployment_id": SECRET, "start_time": 1000, **fields}


def kinds(r):
    """The firmware update events, oldest first (they are stamped with the wall clock, so by id)."""
    ev = sorted(r.store.events(), key=lambda e: e["id"])
    return [(e["kind"], e["detail"]) for e in ev if e["kind"].startswith("firmware_update")]


def test_a_report_is_kept_without_its_deployment_id(tmp_path):
    r = _recorder(tmp_path)
    r._handle(TOPIC, ota(update_version="9.9.1", progress=42, state=2), 1000.0)
    view = r.ota_view(1001.0)
    assert view == {"version": "9.9.1", "progress": 42, "state": 2, "at": 1000.0, "progress_at": 1000.0,
                    "in_progress": True}
    assert SECRET not in json.dumps(view)
    assert SECRET not in json.dumps(r.store.events())


def test_events_note_the_version_the_start_and_the_end_once_each(tmp_path):
    r = _recorder(tmp_path)
    r._handle(TOPIC, ota(update_version="9.9.1", state=0), 1000.0)
    for i, p in enumerate([0, 5, 50, 99, 100, 100]):
        r._handle(TOPIC, ota(update_version="9.9.1", progress=p), 1010.0 + i)
    assert kinds(r) == [
        ("firmware_update_reported", "the robot reports a firmware update to 9.9.1"),
        ("firmware_update_progress", "firmware update to 9.9.1 started: 0%"),
        ("firmware_update_progress", "firmware update to 9.9.1: 100%"),
    ]


def test_a_new_version_starts_a_new_record(tmp_path):
    r = _recorder(tmp_path)
    r._handle(TOPIC, ota(update_version="9.9.1", progress=100), 1000.0)
    r._handle(TOPIC, ota(update_version="9.9.2"), 1010.0)
    assert r.ota["version"] == "9.9.2" and r.ota["progress"] is None
    assert r.ota_in_progress(1011.0) is None
    assert [d for k, d in kinds(r) if k == "firmware_update_reported"][-1].endswith("9.9.2")


@pytest.mark.parametrize("data", [None, [], "x", 42, {"progress": "42"}, {"progress": True}, {"progress": None},
                                  {"progress": float("nan")}, {"update_version": 3.15}, {"update_version": ["x"]},
                                  {"update_version": "   "}, {"state": {"a": 1}}, {}])
def test_garbage_is_never_an_update_in_progress(tmp_path, data):
    r = _recorder(tmp_path)
    r._handle(TOPIC, data, 1000.0)
    assert r.ota_in_progress(1001.0) is None
    view = r.ota_view(1001.0)
    assert view is None or (view["version"] is None and view["progress"] is None and view["in_progress"] is False)


def test_a_missing_field_keeps_the_last_value(tmp_path):
    r = _recorder(tmp_path)
    r._handle(TOPIC, ota(update_version="9.9.1", progress=30, state=1), 1000.0)
    r._handle(TOPIC, {"progress": "junk"}, 1010.0)
    assert r.ota_in_progress(1011.0) == {"version": "9.9.1", "progress": 30}
    assert r.ota["state"] == 1


def test_control_characters_in_the_version_are_dropped(tmp_path):
    r = _recorder(tmp_path)
    r._handle(TOPIC, ota(update_version="9.9\n.1\x00" + "x" * 100, progress=1), 1000.0)
    assert r.ota["version"] == ("9.9.1" + "x" * 100)[:40]


@pytest.mark.parametrize("progress, age, busy", [(42, 0, True), (0.5, 599, True), (42, 600, False), (0, 0, False),
                                                 (100, 0, False), (-5, 0, False), (150, 0, False), (42, -30, True)])
def test_in_progress_means_recent_and_strictly_between_0_and_100(tmp_path, progress, age, busy):
    r = _recorder(tmp_path)
    r._handle(TOPIC, ota(update_version="9.9.1", progress=progress), 1000.0)
    assert (r.ota_in_progress(1000.0 + age) is not None) is busy


def test_the_status_payload_carries_the_report(tmp_path):
    r = _recorder(tmp_path)
    assert r.status()["ota"] is None
    r._handle(TOPIC, ota(update_version="9.9.1", progress=42), time.time())
    st = r.status()["ota"]
    assert st["version"] == "9.9.1" and st["in_progress"] is True and "deployment_id" not in st


# -- the start check -------------------------------------------------------------------------------------------------
UPDATE = {"version": "9.9.1", "progress": 42}


def _check(ctx, actor="user"):
    checks = control.check("start_plan", {"plan_id": 1}, ctx, dict(control.GATE_DEFAULTS), actor)
    return next(c for c in checks if c["name"] == "No firmware update in progress")


def test_the_check_passes_with_no_update_and_fails_soft_with_one():
    c = _check(good_ctx())
    assert c["ok"] is True and c["hard"] is False
    c = _check(good_ctx(firmware_update=UPDATE))
    assert c["ok"] is False and c["hard"] is False and c["detail"] == "update to 9.9.1: 42%"
    assert why.from_check(c)["code"] == "firmware_update"


@pytest.mark.parametrize("value", [{}, "yes", 1, True, [UPDATE], {"progress": "x"}])
def test_anything_but_none_holds_the_start(value):
    assert _check(good_ctx(firmware_update=value))["ok"] is False


def test_a_person_can_override_it(tmp_path):
    store, cloud, c = make_controller(tmp_path, ctx=good_ctx(firmware_update=UPDATE), enabled=True)
    r = run(c.send("start_plan", {"plan_id": 1}))
    assert not r["sent"] and "No firmware update in progress" in r["refused"] and cloud.sent == []
    r = run(c.send("start_plan", {"plan_id": 1}, override=True))
    assert r["sent"]


@pytest.mark.parametrize("actor", ["scheduler", "mcp", "token"])
def test_nobody_else_can_override_it(tmp_path, actor):
    store, cloud, c = make_controller(tmp_path, ctx=good_ctx(firmware_update=UPDATE), enabled=True)
    r = run(c.send("start_plan", {"plan_id": 1}, actor=actor, override=True))
    assert not r["sent"] and cloud.sent == []


def test_the_scheduler_gets_the_same_check_from_the_recorders_report(tmp_path, monkeypatch):
    from tests.test_phase2 import _ops
    o = _ops(tmp_path, monkeypatch)
    _, checks, _ = run(o._evaluate_window({"plan_id": 1}))
    assert next(c for c in checks if c["name"] == "No firmware update in progress")["ok"] is True
    o.rec._handle(TOPIC, ota(update_version="9.9.1", progress=42), time.time())
    assert run(o.context({"plan_id": 1}))["firmware_update"] == UPDATE
    ok, checks, reason = run(o._evaluate_window({"plan_id": 1}))
    c = next(c for c in checks if c["name"] == "No firmware update in progress")
    assert c["ok"] is False and not ok       # held (the bare panel's other checks fail too; this one is listed)


def test_nothing_about_updates_is_ever_sent():
    from app import commands
    names = set(commands.READ_ONLY_COMMANDS) | set(control.CATALOGUE)
    assert not any("ota" in n.lower() for n in names)


def test_a_new_version_keeps_the_hold_of_one_under_way(tmp_path):
    r = _recorder(tmp_path)
    r._handle(TOPIC, ota(update_version="9.9.1", progress=50), 1000.0)
    r._handle(TOPIC, ota(update_version="9.9.2"), 1010.0)
    assert r.ota_in_progress(1011.0) == {"version": "9.9.1", "progress": 50}
    assert r.ota_view(1011.0)["in_progress"] is False             # the record shown is 9.9.2's, not the held one
    assert r.ota_in_progress(1000.0 + 600) is None                # 10 minutes after the last in-progress report
    r._handle(TOPIC, ota(update_version="9.9.2", progress=100), 1020.0)
    assert r.ota_in_progress(1021.0) is not None                  # another version's end does not end 9.9.1's hold


def test_an_end_report_of_the_same_update_lifts_the_hold(tmp_path):
    r = _recorder(tmp_path)
    r._handle(TOPIC, ota(update_version="9.9.1", progress=50), 1000.0)
    r._handle(TOPIC, ota(update_version="9.9.1", progress=100), 1010.0)
    assert r.ota_in_progress(1011.0) is None


@pytest.mark.parametrize("progress", [-5, 0, 150, 999])
def test_a_progress_outside_the_range_keeps_the_hold(tmp_path, progress):
    """CodeRabbit on #245: a value outside 1..99 that isn't the end says nothing about the update: fail closed."""
    r = _recorder(tmp_path)
    r._handle(TOPIC, ota(update_version="9.9.1", progress=42), 1000.0)
    r._handle(TOPIC, ota(update_version="9.9.1", progress=progress), 1010.0)
    assert r.ota_in_progress(1011.0) == {"version": "9.9.1", "progress": 42}


def test_the_held_version_finishing_after_another_report_lifts_the_hold(tmp_path):
    r = _recorder(tmp_path)
    r._handle(TOPIC, ota(update_version="9.9.1", progress=50), 1000.0)
    r._handle(TOPIC, ota(update_version="9.9.2"), 1005.0)            # another version named, no progress
    r._handle(TOPIC, ota(update_version="9.9.1", progress=100), 1010.0)
    assert r.ota_in_progress(1011.0) is None


def test_another_robot_does_not_inherit_the_update(tmp_path):
    r = _recorder(tmp_path)
    r._handle(TOPIC, ota(update_version="9.9.1", progress=50), 1000.0)
    r._forget_robot_state()
    assert r.ota is None and r.ota_in_progress(1001.0) is None
    r._handle(TOPIC, ota(update_version="9.9.1", progress=60), 1002.0)  # the next robot's own report is news
    assert [k for k, _ in kinds(r)].count("firmware_update_reported") == 2


def test_a_flapping_version_writes_a_handful_of_events(tmp_path):
    r = _recorder(tmp_path)
    for i in range(50):
        r._handle(TOPIC, ota(update_version="9.9.1" if i % 2 else "9.9.2", progress=40 + i), 1000.0 + i)
    assert len(kinds(r)) == 4                                     # reported and started, once per version


def test_a_huge_version_string_is_cut_short(tmp_path):
    r = _recorder(tmp_path)
    r._handle(TOPIC, ota(update_version="\x00" * 10_000 + "9.9.1", progress=1), 1000.0)
    assert r.ota["version"] is None                               # only the first part is looked at


def test_an_app_edit_recording_masks_the_deployment_id():
    from app.codec import MASK, redact
    assert redact(ota(update_version="9.9.1")) == {"deployment_id": MASK, "start_time": 1000, "update_version": "9.9.1"}
