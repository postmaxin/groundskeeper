"""charging_status 3, 4 and 5 (#231; docs/dev/robot-states.md, a static read of app 3.19.10): labelled in the status,
an Events line when the robot enters one, a notification for 3 (charging failed), each once per episode."""
import asyncio
from types import SimpleNamespace

from app import telemetry
from app.ops import _UNSEEN, Ops
from app.store import Store
from tests.test_poses import _recorder
from tests.test_runs import FakeNotifier


def _ops(tmp_path):
    o = Ops.__new__(Ops)
    o.store, o.notifier = Store(str(tmp_path)), FakeNotifier()
    o.rec, o.cfg = SimpleNamespace(t={}), SimpleNamespace(panel_url="")
    o._charge_code = _UNSEEN
    return o


def _see(o, code):
    o.rec.t = {"charging": code, "battery": 60}
    asyncio.run(o._check_charging())


def _events(o):
    return [e["detail"] for e in reversed(o.store.events()) if e["kind"] == "charging"]


def test_only_3_4_and_5_get_a_label():
    assert telemetry.charging_status(3) == ("Charging failed", "put Yarbo at the centre of the dock")
    assert telemetry.charging_status(4)[0] == "No-charging period"
    assert telemetry.charging_status(5) == ("Charging delayed", "the battery is overheating")
    assert telemetry.charging_status(3.0)[0] == "Charging failed"
    for code in (0, 1, 2, 6, None, "3", True, 3.9, float("nan"), float("inf"), float("-inf")):
        assert telemetry.charging_status(code) is None


def test_a_value_that_is_not_a_whole_number_breaks_neither_the_status_nor_the_alerts(tmp_path):
    r = _recorder(tmp_path)
    for i, bad in enumerate((float("nan"), float("inf"), 3.9, True)):
        r._ingest({"StateMSG": {"charging_status": bad}}, 1000.0 + i, full=True)
        assert r.status()["robot"]["charging_label"] is None
    o = _ops(tmp_path)
    _see(o, 2)
    for bad in (float("nan"), float("inf"), 3.9, True):
        _see(o, bad)                                    # not a value: no crash, no change
    _see(o, 3)
    assert len(o.notifier.msgs) == 1 and o._charge_code == 3


def test_the_status_carries_the_label_and_its_meaning(tmp_path):
    r = _recorder(tmp_path)
    r._ingest({"StateMSG": {"charging_status": 5}, "BatteryMSG": {"capacity": 70}}, 1000.0, full=True)
    robot = r.status()["robot"]
    assert (robot["charging_status"], robot["charging_label"], robot["charging_hint"]) == \
        (5, "Charging delayed", "the battery is overheating")
    r._ingest({"StateMSG": {"charging_status": 2}}, 1001.0, full=True)
    robot = r.status()["robot"]
    assert robot["charging_label"] is None and robot["charging_hint"] is None


def test_charging_failed_notifies_once_per_episode(tmp_path):
    o = _ops(tmp_path)
    for code in (2, 3, 3, 3):
        _see(o, code)
    assert o.notifier.msgs == [("Yarbo: Charging failed", "put Yarbo at the centre of the dock")]
    _see(o, 2)                                          # charging again: nothing to say
    _see(o, 3)                                          # a new failure is a new episode
    assert len(o.notifier.msgs) == 2


def test_a_no_charging_period_and_a_hot_battery_are_events_not_notifications(tmp_path):
    o = _ops(tmp_path)
    for code in (2, 4, 4, 2, 5, 5):
        _see(o, code)
    assert o.notifier.msgs == []
    assert _events(o) == ["No-charging period: inside a scheduled period in which the robot does not charge",
                          "Charging delayed: the battery is overheating"]


def test_after_a_restart_the_current_value_is_learnt_not_announced(tmp_path):
    o = _ops(tmp_path)
    _see(o, None)                                       # no data yet: not a value
    _see(o, 3)
    _see(o, 3)
    assert o.notifier.msgs == [] and _events(o) == []


def test_missing_data_does_not_end_an_episode(tmp_path):
    o = _ops(tmp_path)
    _see(o, 2)
    _see(o, 3)
    _see(o, None)
    _see(o, 3)
    assert len(o.notifier.msgs) == 1
