"""The control log's `cmd` filter (#203): the start confirmation looks up the last run's own start among the start
commands only, so a long run's other commands can't push it out of the page. Synthetic rows only."""
import json

from app.store import Store


def _log(store, cmd, sent=True, args=None):
    store.log_control("user", "cloud", cmd, json.dumps(args or {}), {"sent": sent})


def test_cmd_keeps_one_command_newest_first(tmp_path):
    store = Store(str(tmp_path))
    _log(store, "start_plan", args={"plan_id": 1, "start_percent": 30})
    for _ in range(60):                             # more than a page of the whole log: pause, resume, lights
        _log(store, "pause")
        _log(store, "light_ctrl")
    _log(store, "start_plan", sent=False, args={"plan_id": 1})
    starts = store.control_log(20, beats=False, cmd="start_plan")
    assert [r["cmd"] for r in starts] == ["start_plan", "start_plan"]
    assert [r["sent"] for r in starts] == [0, 1]                       # newest first; the part-way start is kept
    page = store.control_log(50, beats=False)                         # the old lookup: the part-way start fell off
    assert not any(r["cmd"] == "start_plan" and r["sent"] for r in page)


def test_cmd_and_beats_together(tmp_path):
    store = Store(str(tmp_path))
    _log(store, "set_working_state")                                  # a beat that went: left out without beats
    _log(store, "set_working_state", sent=False)                      # a refused beat stays
    assert len(store.control_log(10, beats=False, cmd="set_working_state")) == 1
    assert len(store.control_log(10, beats=True, cmd="set_working_state")) == 2
    assert len(store.control_log(10, beats=True)) == 2
