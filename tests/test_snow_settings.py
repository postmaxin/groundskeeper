"""The snow blower's settings, read only (app/snowsettings.py, GET /api/snow-settings/{kind}/{id}): the reads come
from a static read of the app (docs/dev/map-writes.md), no answer is captured yet, so every reply here is synthetic."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import main, snowsettings as ss
from app.commands import READ_ONLY_COMMANDS

PASS = {"roller_speed": 1700, "chute_0_angle": 0, "chute_180_angle": 180, "pitch_0_angle": 42, "pitch_45_angle": 10,
        "land_push_pod_place": 10, "plan_speed": 0.4, "heavy_snow_mode": False, "obs_avoid": True}
RECORD = {"id": 7, "gap": 0.3, "clean_times": 1, "route_offset_enable": False, "edge_circles": 1,
          "first_clean_params": PASS, "double_clean_params": {**PASS, "roller_speed": 1300}}
MAP = {"areas": [{"id": 7, "name": "Front", "labels": [1]}, {"id": 8, "name": "Lawn", "labels": [3]},
                 {"id": 9, "name": "Both", "labels": [3, 1]}],
       "pathways": [{"id": 20, "name": "Path"}],
       "sidewalks": [{"id": 30, "name": "Walk", "head_type": 1}, {"id": 31, "name": "Patrol", "head_type": 4}]}


class SnowRec:
    """The recorder's side of the route: the robot's map and a scripted answer to each snow read."""

    def __init__(self, answer):
        self.map_raw, self.answer, self.sent = MAP, answer, []

    async def request_snow_params(self, cmd, fid):
        self.sent.append((cmd, fid))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer(cmd, fid) if callable(self.answer) else self.answer

    async def read_area_records(self):
        return {}


def ok(record):
    return lambda cmd, fid: {"topic": cmd, "state": 0, "data": record}


def call(rec, kind, fid):
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(rec=rec)))
    return asyncio.run(main.snow_settings(req, kind, fid))


def refused(rec, kind, fid) -> HTTPException:
    with pytest.raises(HTTPException) as e:
        call(rec, kind, fid)
    return e.value


def test_the_three_reads_are_read_only_requests():
    assert {"read_area_params", "read_pathway_params", "read_sidewalk_params"} <= READ_ONLY_COMMANDS
    assert "read_ps_area_params" not in READ_ONLY_COMMANDS                    # plower areas: left out


@pytest.mark.parametrize("kind,fid,cmd", [("areas", 7, "read_area_params"), ("pathways", 20, "read_pathway_params"),
                                          ("sidewalks", 30, "read_sidewalk_params")])
def test_each_kind_sends_its_own_read_and_returns_the_record(kind, fid, cmd):
    rec = SnowRec(ok({**RECORD, "id": fid}))
    got = call(rec, kind, fid)
    assert rec.sent == [(cmd, fid)]
    assert got["record"]["id"] == fid and got["defaults"] is False and got["name"]
    assert {f["section"] for f in got["fields"]} >= {"First pass", kind[:-1].capitalize()}


def test_an_id_0_answer_is_the_robots_defaults():
    got = call(SnowRec(ok({**RECORD, "id": 0})), "areas", 7)
    assert got["defaults"] is True and got["id"] == 7


def test_a_record_sent_as_json_text_is_read():
    got = call(SnowRec(ok(json.dumps(RECORD))), "areas", 7)
    assert got["record"]["gap"] == 0.3


def test_an_answer_for_another_feature_is_refused():
    e = refused(SnowRec(ok({**RECORD, "id": 5})), "areas", 7)
    assert e.status_code == 503 and "id 5, not 7" in e.detail


def test_a_refused_read_says_the_state():
    e = refused(SnowRec(lambda cmd, fid: {"topic": cmd, "state": -1, "msg": "no params"}), "pathways", 20)
    assert e.status_code == 503 and "state -1: no params" in e.detail


def test_no_answer_is_a_503_with_the_reason():
    e = refused(SnowRec(asyncio.TimeoutError()), "sidewalks", 30)
    assert e.status_code == 503 and "TimeoutError" in e.detail


def test_an_answer_without_a_record_is_refused():
    e = refused(SnowRec(lambda cmd, fid: {"topic": cmd, "state": 0, "data": None}), "areas", 7)
    assert e.status_code == 503 and "no settings record" in e.detail


@pytest.mark.parametrize("kind,fid,word", [("areas", 8, "not for the snow blower"), ("sidewalks", 31, "patrol line")])
def test_a_feature_the_snow_blower_is_not_used_on_is_refused_before_anything_is_sent(kind, fid, word):
    rec = SnowRec(ok(RECORD))
    e = refused(rec, kind, fid)
    assert e.status_code == 400 and word in e.detail and rec.sent == []


def test_an_area_for_the_mower_and_the_snow_blower_has_snow_settings():
    assert call(SnowRec(ok({**RECORD, "id": 9})), "areas", 9)["id"] == 9


def test_an_unknown_kind_or_feature_is_a_404():
    assert refused(SnowRec(ok(RECORD)), "deadends", 1).status_code == 404
    assert refused(SnowRec(ok(RECORD)), "areas", 99).status_code == 404


# The shape of the read_area_params answer captured in #131 (the record itself as `data`, with its id; a read for id 1
# answered with id 0), with made-up values; rotate_push_pod_place is a push-snow key the snow page doesn't show.
CAPTURED_SHAPE = {"id": 0, "gap": 0.45, "clean_times": 2, "contract_dis": 0.1, "edge_circles": 1,
                  "edge_direction_mode": 0, "route_offset_enable": True,
                  "first_clean_params": {"roller_speed": 1900, "chute_0_angle": 0, "chute_180_angle": 170,
                                         "pitch_0_angle": 40, "pitch_45_angle": 12, "land_push_pod_place": 30,
                                         "rotate_push_pod_place": 15, "plan_speed": 0.5, "heavy_snow_mode": True},
                  "double_clean_params": {"roller_speed": 1300, "chute_0_angle": 0, "chute_180_angle": 170,
                                          "pitch_0_angle": 40, "pitch_45_angle": 12, "land_push_pod_place": 30,
                                          "rotate_push_pod_place": 15, "plan_speed": 0.5, "heavy_snow_mode": None}}


def test_an_answer_shaped_like_the_capture_is_shown_as_the_defaults():
    got = call(SnowRec(ok(CAPTURED_SHAPE)), "areas", 7)
    r = {f["key"]: f for f in got["fields"]}
    assert got["defaults"] is True and got["twice"] is True
    assert r["first_clean_params.roller_speed"]["shown"] == "1900 · Turbo"
    assert r["double_clean_params.heavy_snow_mode"]["shown"] == "—"          # null in a pathway's capture
    assert r["first_clean_params.rotate_push_pod_place"]["section"] == "Not in the app"
    assert r["contract_dis"]["section"] == "Not in the app" and r["route_offset_enable"]["shown"] == "on"


def test_an_answer_without_an_id_is_refused():
    e = refused(SnowRec(ok({k: v for k, v in RECORD.items() if k != "id"})), "areas", 7)
    assert e.status_code == 503 and "no id" in e.detail


class LateRec:
    """The recorder's request() with scripted answers, to drive Recorder.request_snow_params."""

    def __init__(self):
        self._snow_lock, self._snow_timeouts, self.answers, self.asked = asyncio.Lock(), {}, [], []

    async def request(self, cmd, timeout=15, payload=None):
        self.asked.append((cmd, payload["id"]))
        a = self.answers.pop(0)
        if a == "timeout":
            raise asyncio.TimeoutError
        return {"state": 0, "data": a}


def snow_read(r, cmd, fid):
    from app import recorder as recmod
    return asyncio.run(recmod.Recorder.request_snow_params(r, cmd, fid))


def test_a_late_id_0_answer_to_a_read_that_timed_out_is_dropped_and_asked_again():
    r = LateRec()
    r.answers = ["timeout"]
    with pytest.raises(asyncio.TimeoutError):
        snow_read(r, "read_area_params", 5)
    r.answers = [{"id": 0, "gap": 0.6}, {**RECORD, "id": 9}]             # area 5's late defaults, then area 9's own
    assert snow_read(r, "read_area_params", 9)["data"]["id"] == 9
    assert r.asked[-2:] == [("read_area_params", 9)] * 2
    r.answers = [{"id": 0, "gap": 0.6}]                                   # nothing outstanding: id 0 is the defaults
    assert snow_read(r, "read_area_params", 9)["data"]["id"] == 0


def test_a_timeout_on_one_read_does_not_hold_up_another_command():
    r = LateRec()
    r.answers = ["timeout"]
    with pytest.raises(asyncio.TimeoutError):
        snow_read(r, "read_area_params", 5)
    r.answers = [{"id": 0}]
    assert snow_read(r, "read_pathway_params", 20)["data"]["id"] == 0


def test_answers_that_keep_being_for_someone_else_end_in_try_again():
    r = LateRec()
    r.answers = ["timeout", "timeout", "timeout"]
    for _ in range(3):
        with pytest.raises(asyncio.TimeoutError):
            snow_read(r, "read_sidewalk_params", 30)
    r.answers = [{"id": 0}, {"id": 0}, {"id": 0}]
    with pytest.raises(ValueError, match="try again"):
        snow_read(r, "read_sidewalk_params", 31)


def test_the_recorder_sends_only_the_snow_reads():
    from app import recorder as recmod
    with pytest.raises(ValueError):
        asyncio.run(recmod.Recorder.request_snow_params(SimpleNamespace(), "save_area_params", 1))


# -- the rows ---------------------------------------------------------------------------------------------------
def rows(record):
    return {f["key"]: f for f in ss.fields(record)}


def test_each_value_shows_the_stored_number_and_the_apps_name_for_it():
    r = rows(RECORD)
    assert r["first_clean_params.roller_speed"]["shown"] == "1700 · Balanced"     # one body's table only
    assert r["first_clean_params.pitch_0_angle"]["shown"] == "42"            # the body, so the formula, isn't known
    assert "71 − 42 = 29°" in r["first_clean_params.pitch_0_angle"]["help"]
    assert "50 − 10 = 40°" in r["first_clean_params.pitch_45_angle"]["help"]
    assert r["first_clean_params.land_push_pod_place"]["shown"] == "10 (about 5.1 cm)"
    assert r["first_clean_params.plan_speed"]["shown"] == "0.4 m/s · Slow"
    assert r["first_clean_params.heavy_snow_mode"]["shown"] == "Thin snow (under 2 in)"
    assert r["gap"]["shown"] == "30 cm" and r["clean_times"]["shown"] == "off"


@pytest.mark.parametrize("value,shown", [(1600, "1600"), (1800, "1800"), (1250, "1250 · Quiet"),
                                         (1900, "1900 · Turbo"), (1430, "1430 · Balanced"), (2100, "2100")])
def test_an_auger_mode_is_named_when_one_mode_on_any_table_is_within_50(value, shown):
    r = rows({"first_clean_params": {**PASS, "roller_speed": value}})
    assert r["first_clean_params.roller_speed"]["shown"] == shown


def test_the_second_pass_uses_its_own_table_and_shows_only_with_work_twice():
    assert not any(k.startswith("double_clean_params.roller") for k in rows(RECORD))
    r = rows({**RECORD, "clean_times": 2})
    assert r["double_clean_params.roller_speed"]["shown"] == "1300 · Quiet"
    assert r["double_clean_params.roller_speed"]["section"] == "Second pass"
    assert r["route_offset_enable"]["section"] == "Second pass" and r["clean_times"]["shown"] == "on"


def test_missing_values_show_a_dash_and_the_robots_other_values_are_not_in_the_app():
    r = rows({"id": 3, "first_clean_params": {"roller_speed": 1700, "mystery": 4}, "edge_circles": 2})
    assert r["first_clean_params.plan_speed"]["shown"] == "—" and r["gap"]["shown"] == "—"
    assert r["first_clean_params.mystery"]["section"] == "Not in the app"
    assert r["edge_circles"]["section"] == "Not in the app" and r["edge_circles"]["shown"] == "2"


def test_the_chute_angles_and_obstacle_switch_are_listed_with_the_robots_other_values():
    r = rows(RECORD)
    assert r["first_clean_params.chute_180_angle"]["section"] == "Not in the app"
    assert r["first_clean_params.obs_avoid"]["shown"] == "on"


@pytest.mark.parametrize("record", [{}, None, {"first_clean_params": "not json", "gap": "x"},
                                    {"first_clean_params": json.dumps(PASS)}, {"first_clean_params": [1, 2]}])
def test_odd_records_still_give_rows(record):
    out = ss.fields(record)
    assert [f["section"] for f in out[:6]] == ["First pass"] * 6 and all(isinstance(f["shown"], str) for f in out)


def test_the_height_follows_the_apps_table():
    assert (ss.height_cm(0), ss.height_cm(10), ss.height_cm(60), ss.height_cm(64)) == (6.1, 5.1, 0.35, 0.0)
    assert ss.height_cm(65) is None and ss.height_cm(True) is None



def test_map_studio_rows_say_which_head_a_sidewalk_is_for():
    from app import mapstudio
    pts = [{"x": 0, "y": 0}, {"x": 0, "y": 5}]
    raw = {"sidewalks": [{"id": 30, "name": "Walk", "head_type": 1, "range": pts},
                         {"id": 31, "name": "Patrol", "head_type": 4, "range": pts}]}
    rows = mapstudio.summary(raw, (39.0, -76.5))
    assert [r["head_type"] for r in rows if r["kind"] == "sidewalks"] == [1, 4]
