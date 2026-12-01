"""An area's head labels set in Map Studio: a draft edit (op "labels"), planned as an in-place area save, sent in the
robot's own record with only `labels` changed, and checked on the map read back. Head numbers ([static read] app
3.19.10): 1 snow blower, 2 blower, 3 lawn mower, 4 Smart Cover. Synthetic maps only."""
import copy

import pytest

from app import mapstudio as ms
from app import mapwrite
from tests.test_mapstudio import REF, sample_map


def labelled():
    m = sample_map()
    m["areas"][0]["labels"] = [1]                         # "front": the snow blower's
    m["areas"][1]["labels"] = [3]
    return m


def test_the_edit_sets_sorted_heads_on_the_draft_only():
    m = labelled()
    m2, note = ms.apply_edit(m, {"op": "labels", "kind": "areas", "id": 1, "labels": [3, 1]}, REF)
    assert ms.find(m2, "areas", 1)["labels"] == [1, 3] and ms.find(m, "areas", 1)["labels"] == [1]
    assert "snow blower, lawn mower" in note


@pytest.mark.parametrize("bad", [[], [0], [5], [3, 3], ["3"], [True], None, "3", [1.0]])
def test_the_edit_refuses_anything_but_one_or_more_known_heads(bad):
    with pytest.raises(ms.EditError):
        ms.apply_edit(labelled(), {"op": "labels", "kind": "areas", "id": 1, "labels": bad}, REF)


def test_only_an_area_has_head_labels():
    with pytest.raises(ms.EditError):
        ms.apply_edit(labelled(), {"op": "labels", "kind": "nogozones", "id": 45, "labels": [3]}, REF)


def test_a_labels_change_is_an_in_place_area_save():
    m = labelled()
    d, _ = ms.apply_edit(m, {"op": "labels", "kind": "areas", "id": 1, "labels": [1, 3]}, REF)
    p = mapwrite.plan(m, d, REF)
    assert p["blocked"] == [] and len(p["steps"]) == 1
    s = p["steps"][0]
    assert (s["op"], s["cmd"], s["robot_id"]) == ("update", mapwrite.AREA_SAVE, 1)
    assert "for snow blower → snow blower/lawn mower" in s["label"]


def test_nothing_changed_is_still_blocked():
    m = labelled()
    p = mapwrite.plan(m, copy.deepcopy(m), REF)
    assert p["steps"] == []


def test_the_payload_is_the_robots_record_with_only_the_labels_changed():
    m = labelled()
    d, _ = ms.apply_edit(m, {"op": "labels", "kind": "areas", "id": 1, "labels": [1, 3]}, REF)
    record = {**copy.deepcopy(m["areas"][0]), "algorithm_type": 2, "push_snow_dir": 1.2, "snowPiles": [{"x": 1}]}
    out = mapwrite.area_payload(record, ms.find(d, "areas", 1), REF)
    assert out["labels"] == [1, 3]
    assert (out["algorithm_type"], out["push_snow_dir"], out["snowPiles"]) == (2, 1.2, [{"x": 1}])
    assert out["name"] == "front" and len(out["range"]) == len(record["range"])


def test_a_draft_without_labels_keeps_the_robots():
    m = labelled()
    feature = {k: v for k, v in m["areas"][0].items() if k != "labels"}     # get_map left them out
    assert mapwrite.area_payload(copy.deepcopy(m["areas"][0]), feature, REF)["labels"] == [1]


def test_the_read_back_must_show_the_new_heads():
    m = labelled()
    d, _ = ms.apply_edit(m, {"op": "labels", "kind": "areas", "id": 1, "labels": [1, 3]}, REF)
    steps = mapwrite.plan(m, d, REF)["steps"]
    assert mapwrite.verify(m, copy.deepcopy(d), d, steps, {}, REF) == []
    unchanged = mapwrite.verify(m, copy.deepcopy(m), d, steps, {}, REF)
    assert any("head labels saved as [1]" in x for x in unchanged)
    missing = copy.deepcopy(d)
    del ms.find(missing, "areas", 1)["labels"]            # read back without labels: can't confirm, so a mismatch
    assert any("head labels saved as None" in x for x in mapwrite.verify(m, missing, d, steps, {}, REF))


# -- end to end, against the fake robot of test_area_writes ---------------------------------------------------------
import asyncio                                            # noqa: E402

from tests.test_area_writes import AreaRobot, writer      # noqa: E402


def test_a_head_change_is_sent_read_back_and_kept(tmp_path):
    robot = AreaRobot(labelled())
    store, w = writer(robot, tmp_path)
    current = asyncio.run(robot.read_map())
    draft, _ = ms.apply_edit(current, {"op": "labels", "kind": "areas", "id": 1, "labels": [1, 3]}, REF)
    r = asyncio.run(w.write(current, draft, REF))
    assert r["ok"] and r["verified"], r
    save = next(p for c, p in robot.sent if c == mwrite_save())
    assert save["labels"] == [1, 3] and save["name"] == "front" and save["push_snow_dir"] == 9999.0
    assert ms.find(robot.map, "areas", 1)["labels"] == [1, 3]
    assert store.latest_version("prewrite")["area_records"]["1"]["labels"] == [1]     # the copy from before


def test_heads_changed_in_the_app_since_the_draft_refuse_and_send_nothing(tmp_path):
    robot = AreaRobot(labelled())
    _, w = writer(robot, tmp_path)
    current = asyncio.run(robot.read_map())
    draft, _ = ms.apply_edit(current, {"op": "rename", "kind": "areas", "id": 1, "name": "front lawn"}, REF)
    ms.find(robot.map, "areas", 1)["labels"] = [3]        # the app changed them meanwhile
    with pytest.raises(mapwrite.WriteRefused, match="other heads"):
        asyncio.run(w.write(current, draft, REF))
    assert not any(c == mwrite_save() for c, _ in robot.sent)


def test_a_rename_keeps_the_robots_labels():
    m = labelled()
    d, _ = ms.apply_edit(m, {"op": "rename", "kind": "areas", "id": 1, "name": "front lawn"}, REF)
    record = {**copy.deepcopy(m["areas"][0]), "labels": [1]}
    out = mapwrite.area_payload(record, ms.find(d, "areas", 1), REF, base=m["areas"][0])
    assert out["labels"] == [1] and out["name"] == "front lawn"


class IgnoresLabels(AreaRobot):
    def _apply(self, cmd, payload):
        if cmd == mapwrite.AREA_SAVE:
            keep = ms.find(self.map, "areas", payload.get("id"))["labels"]
            reply = super()._apply(cmd, payload)
            ms.find(self.map, "areas", payload.get("id"))["labels"] = keep
            return reply
        return super()._apply(cmd, payload)


def test_a_robot_that_does_not_keep_the_heads_is_undone(tmp_path):
    robot = IgnoresLabels(labelled())
    _, w = writer(robot, tmp_path)
    current = asyncio.run(robot.read_map())
    draft, _ = ms.apply_edit(current, {"op": "labels", "kind": "areas", "id": 1, "labels": [1, 3]}, REF)
    r = asyncio.run(w.write(current, draft, REF))
    saves = [p for c, p in robot.sent if c == mwrite_save()]
    assert not r["ok"] and len(saves) == 2 and saves[-1]["labels"] == [1]      # the original record sent back


class KeepsChangedLabelsOnUndo(AreaRobot):
    """Takes the undo's save (shape back, reply ok) but leaves the area for the heads the write set."""

    def _apply(self, cmd, payload):
        if cmd == mapwrite.AREA_SAVE and self.saves_seen:
            keep = ms.find(self.map, "areas", payload.get("id"))["labels"]
            reply = super()._apply(cmd, payload)
            ms.find(self.map, "areas", payload.get("id"))["labels"] = keep
            return reply
        if cmd == mapwrite.AREA_SAVE:
            self.saves_seen = True
        return super()._apply(cmd, payload)

    saves_seen = False


def _a_label_write_that_fails_on_shape(robot_class, tmp_path):
    robot = robot_class(labelled(), mangle=[True])         # the first save comes back with a cut-short outline
    _, w = writer(robot, tmp_path)
    current = asyncio.run(robot.read_map())
    draft, _ = ms.apply_edit(current, {"op": "labels", "kind": "areas", "id": 1, "labels": [1, 3]}, REF)
    return asyncio.run(w.write(current, draft, REF)), robot


def test_an_undo_that_leaves_the_new_heads_is_not_ok(tmp_path):
    r, robot = _a_label_write_that_fails_on_shape(KeepsChangedLabelsOnUndo, tmp_path)
    assert not r["ok"] and ms.find(robot.map, "areas", 1)["labels"] == [1, 3]
    assert r["rollback_ok"] is False and any("head labels" in x for x in r["after_rollback"]), r


def test_an_undo_that_puts_the_heads_back_is_ok(tmp_path):
    r, robot = _a_label_write_that_fails_on_shape(AreaRobot, tmp_path)
    assert not r["ok"] and ms.find(robot.map, "areas", 1)["labels"] == [1]
    assert r["rollback_ok"] is True and r["after_rollback"] == [], r


def _undo_from_no_heads(robot_class, tmp_path):
    m = labelled()
    m["areas"][0]["labels"] = []                          # as a new area is: no heads yet
    robot = robot_class(m, mangle=[True])
    _, w = writer(robot, tmp_path)
    current = asyncio.run(robot.read_map())
    draft, _ = ms.apply_edit(current, {"op": "labels", "kind": "areas", "id": 1, "labels": [3]}, REF)
    return asyncio.run(w.write(current, draft, REF)), robot


def test_an_undo_to_an_area_that_had_no_heads_is_ok(tmp_path):
    r, robot = _undo_from_no_heads(AreaRobot, tmp_path)
    assert not r["ok"] and ms.find(robot.map, "areas", 1)["labels"] == []
    assert r["rollback_ok"] is True and r["after_rollback"] == [], r


def test_an_undo_that_leaves_heads_on_an_area_that_had_none_is_not_ok(tmp_path):
    r, robot = _undo_from_no_heads(KeepsChangedLabelsOnUndo, tmp_path)
    assert not r["ok"] and ms.find(robot.map, "areas", 1)["labels"] == [3]
    assert r["rollback_ok"] is False and any("head labels" in x for x in r["after_rollback"]), r


def mwrite_save():
    return mapwrite.AREA_SAVE
