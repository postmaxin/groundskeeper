"""The optional BLE route behind RobotLink (ADR 0017): off unless the setting AND a connected adapter are there, only
run commands and reads, never a map write, cmd_vel or the cloud-video commands, one route per send. A fake adapter
stands in for the device and a scripted robot answers through it: no Bluetooth, no robot, synthetic data."""
import asyncio
import functools
import json
import threading
import time

import pytest

from app import ble, ble_packet, control, link, mapwrite
from app.commands import ReadOnlyViolation
from app.link import NoRoute, RobotLink
from app.recorder import COUNTED_OWN

SN = "YB0000DEMO0001"


def arun(fn):
    """Run an async test body on its own event loop (the repo's tests use asyncio.run, not a plugin)."""
    @functools.wraps(fn)
    def wrapper(*a, **k):
        return asyncio.run(fn(*a, **k))
    return wrapper


class FakeBleAdapter(ble.BleAdapter):
    """Loops every written Packet back through a scripted robot. `replies` maps a request topic to the reply body."""

    def __init__(self, mtu=200, connected=True, replies=None):
        self._mtu, self._up, self.replies = mtu, connected, replies or {}
        self.writes, self.heard, self._cb = [], ble_packet.Reassembler(), None
        self.fail_after = None

    @property
    def mtu(self):
        return self._mtu

    @property
    def is_connected(self):
        return self._up

    async def connect(self, name_prefix):
        self._up = True

    async def disconnect(self):
        self._up = False

    def set_notify_callback(self, callback):
        self._cb = callback

    async def write(self, data):
        if self.fail_after is not None and len(self.writes) >= self.fail_after:
            raise OSError("link lost")
        self.writes.append(bytes(data))
        msg = self.heard.feed(data)
        if msg and msg.topic in self.replies:                        # the robot answers, in as many Packets as needed
            # as the robot does: on data_feedback, with the request's name inside (Recorder._handle matches on that)
            for pkt in ble_packet.encode_message("data_feedback", self.replies[msg.topic], self._mtu):
                self._cb(pkt)

    def sent_topics(self):
        r, out = ble_packet.Reassembler(), []
        for w in self.writes:
            m = r.feed(w)
            if m:
                out.append((m.topic, json.loads(m.body)))
        return out


class FakeCloud:
    def __init__(self, state="connected"):
        self.state, self.connected, self.sent = state, state == "connected", []

    def publish(self, cmd, payload):
        self.sent.append(cmd)


class Rec:
    app_stream_at = 0.0


@pytest.fixture
def rig():
    made = []

    async def make(cloud="signed out", enabled=True, connected=True, replies=None, adapter=True):
        got, marked = [], []
        ad = FakeBleAdapter(connected=connected, replies=replies)
        tr = ble.BleTransport(ad, lambda t, d, ts: got.append((t, d)), lambda: SN) if adapter else None
        made.append(tr)
        if tr and connected:
            await tr.connect("Yarbo-test")            # binds the link to SN, as Ops will
        cl = FakeCloud(cloud)
        lk = RobotLink(Rec(), cl, None, mark_sent=marked.append, ble=tr, ble_enabled=lambda: enabled)
        return lk, cl, ad, got, marked

    yield make
    for t in made:
        if t:
            asyncio.run(t.close())


@arun
async def test_a_run_command_goes_over_ble_when_enabled_and_connected(rig):
    lk, cl, ad, got, marked = await rig()
    assert await lk.acommand("pause", {}) == "ble"
    assert ad.sent_topics() == [("pause", {})] and cl.sent == [] and marked == ["pause"]
    assert lk.last_command["route"] == "ble" and lk.state == "connected" and lk.status()["ble"] is True


@arun
async def test_a_read_goes_over_ble_and_its_reply_reassembles_into_the_normal_message_path(rig):
    reply = json.dumps({"topic": "get_map", "data": {"x": "y" * 1500}}).encode()      # many Packets at this MTU
    lk, cl, ad, got, _ = await rig(replies={"get_map": reply})
    assert await lk.aread("get_map") == "ble"
    assert len(ad.writes) == 1 and cl.sent == []
    # the topic and body the recorder resolves a waiting request from (device/data_feedback, body["topic"])
    assert got == [(f"snowbot/{SN}/device/data_feedback", {"topic": "get_map", "data": {"x": "y" * 1500}})]


@arun
async def test_a_long_command_is_chunked_with_the_codec_at_the_adapters_mtu(rig):
    lk, cl, ad, *_ = await rig()
    ad._mtu = 130                                          # 10 bytes of body per Packet
    await lk.acommand("start_plan", {"id": 12345, "note": "z" * 50})
    assert len(ad.writes) > 1 and ad.sent_topics() == [("start_plan", {"id": 12345, "note": "z" * 50})]


@arun
async def test_a_write_that_fails_after_its_first_chunk_may_have_gone_and_stops_the_link(rig):
    lk, cl, ad, _, marked = await rig()
    ad._mtu, ad.fail_after = 130, 1                      # many chunks; the second one fails
    with pytest.raises(ble.DeliveryUncertain):
        await lk.acommand("start_plan", {"id": 12345, "note": "z" * 50})
    assert len(ad.writes) == 1 and marked == ["start_plan"]             # part went: its echo is still ours
    assert lk.ble.connected is False and lk.read_route() is None        # nothing follows it until a reconnect
    ad.fail_after = None
    await lk.ble.connect("Yarbo-test")
    assert lk.ble.connected is True
    ad.fail_after = len(ad.writes)                      # fails on the first chunk: nothing went, an ordinary failure
    with pytest.raises(ConnectionError) as err:
        await lk.acommand("pause", {})
    assert not isinstance(err.value, ble.DeliveryUncertain) and lk.ble.connected is True


@arun
async def test_nothing_goes_by_ble_with_the_setting_off_which_is_the_default(rig):
    lk, cl, ad, *_ = await rig(enabled=False)
    for send in (lambda: lk.acommand("pause", {}), lambda: lk.aread("get_map")):
        with pytest.raises(NoRoute):
            await send()
    assert ad.writes == [] and lk.read_route() is None and lk.status()["ble"] is False
    plain = RobotLink(Rec(), FakeCloud("signed out"), None)             # no transport at all: the same as before
    assert plain.ble_up() is False and "ble" not in plain.status()
    with pytest.raises(NoRoute):
        await plain.acommand("pause", {})
    with pytest.raises(NoRoute):
        plain.command("pause", {})


@arun
async def test_the_setting_alone_is_not_enough(rig):
    lk, *_ = await rig(adapter=False)
    with pytest.raises(NoRoute):
        await lk.acommand("pause", {})
    lk2, cl2, ad2, *_ = await rig(connected=False)
    with pytest.raises(NoRoute):
        await lk2.aread("get_map")
    assert ad2.writes == [] and lk2.ble_up() is False


@arun
async def test_the_setting_must_be_exactly_true(rig):
    lk, *_ = await rig(enabled="yes")
    assert lk.ble_up() is False


@pytest.mark.parametrize("cmd", sorted(control.HARD_BLOCKED | {"cmd_vel", "cmd_roller"}))
@arun
async def test_blocked_commands_are_refused_the_same_with_ble_on(rig, cmd):
    lk, cl, ad, *_ = await rig()
    with pytest.raises(ReadOnlyViolation):
        await lk.acommand(cmd, {})
    with pytest.raises(ReadOnlyViolation):
        await lk.aread(cmd)
    for door in (lk.command, lk.write_command):
        with pytest.raises(ReadOnlyViolation):
            door(cmd, {})
    with pytest.raises(ReadOnlyViolation):
        lk.read(cmd)
    assert ad.writes == [] and cl.sent == []


@arun
async def test_the_transport_itself_refuses_what_the_link_would_never_hand_it(rig):
    lk, cl, ad, *_ = await rig()
    for cmd in ("cmd_vel", "save_nogozone", "smart_vision_control", "preview_snowbot_area_path", "made_up"):
        with pytest.raises(ConnectionError):
            await lk.ble.publish(cmd, {})
    assert ad.writes == []


@arun
async def test_a_map_write_never_goes_by_ble_even_with_it_on_and_the_cloud_down(rig):
    lk, cl, ad, *_ = await rig(cloud="signed out")
    assert lk.write_route() is None
    for cmd in sorted(mapwrite.WRITE_COMMANDS):
        with pytest.raises(NoRoute):
            lk.write_command(cmd, {"id": 1})
    assert ad.writes == [] and cl.sent == [] and lk.why_no_writes()


@arun
async def test_a_map_write_stays_on_the_cloud_when_both_are_up(rig):
    lk, cl, ad, *_ = await rig(cloud="connected")
    assert lk.write_command("save_nogozone", {"id": 1}) == "cloud"
    assert cl.sent == ["save_nogozone"] and ad.writes == []
    assert lk.write_command("save_nogozone", {"id": 1}, route="cloud") == "cloud"
    with pytest.raises(NoRoute):
        lk.write_command("save_nogozone", {"id": 1}, route="ble")


@arun
async def test_the_cloud_video_commands_and_the_unencoded_preview_stay_off_ble(rig):
    lk, cl, ad, *_ = await rig()
    for cmd in ("smart_vision_control", "set_working_state"):
        with pytest.raises(NoRoute):
            await lk.acommand(cmd, {"state": 1})
    with pytest.raises(NoRoute):
        await lk.aread("preview_snowbot_area_path")
    assert ad.writes == []
    # what the own-echo accounting counts, and what only goes as {"state": 1}, can never be sent by BLE
    assert COUNTED_OWN <= ble.NEVER_ON_BLE and link.ON_ONLY <= ble.NEVER_ON_BLE


@arun
async def test_the_synchronous_doors_never_take_the_ble_route(rig):
    lk, cl, ad, *_ = await rig(cloud="signed out")          # BLE is up, the cloud is not: only the awaitable forms go
    with pytest.raises(NoRoute):
        lk.command("pause", {})
    with pytest.raises(NoRoute):
        lk.read("get_map")
    assert ad.writes == []


@arun
async def test_with_both_routes_up_the_cloud_carries_it_and_ble_gets_nothing(rig):
    lk, cl, ad, _, marked = await rig(cloud="connected")
    assert await lk.acommand("pause", {}) == "cloud" and await lk.aread("get_map") == "cloud"
    assert cl.sent == ["pause", "get_map"] and ad.writes == [] and marked == ["pause", "get_map"]


@arun
async def test_a_send_that_fails_on_ble_is_not_repeated_on_the_cloud_and_takes_its_mark_back():
    undone, ad = [], FakeBleAdapter()
    tr = ble.BleTransport(ad, lambda *a: None, lambda: SN)
    await tr.connect("Yarbo-test")
    cl = FakeCloud("signed out")
    lk = RobotLink(Rec(), cl, None, mark_sent=lambda c: (lambda: undone.append(c)), ble=tr, ble_enabled=lambda: True)
    ad.fail_after = 0
    with pytest.raises(ConnectionError):
        await lk.acommand("pause", {})
    cl.state, cl.connected = "connected", True            # the cloud returns: nothing repeats it by itself
    assert cl.sent == [] and undone == ["pause"] and lk.last_command is None
    await tr.close()


@arun
async def test_one_command_is_one_send_with_one_mark_whatever_the_route(rig):
    lk, cl, ad, _, marked = await rig(cloud="signed out")
    await lk.acommand("pause", {})
    await lk.aread("get_device_msg")
    assert marked == ["pause", "get_device_msg"] and len(ad.sent_topics()) == 2 and cl.sent == []


@arun
async def test_an_incoming_message_without_a_serial_or_with_junk_is_dropped(rig):
    lk, cl, ad, got, _ = await rig()
    lk.ble._sn = lambda: None
    for pkt in ble_packet.encode_message("get_map", b"{}", 200):
        lk.ble._notified(pkt)
    lk.ble._sn = lambda: SN
    lk.ble._notified(b"\xff\xff not a packet")
    assert got == []


def test_the_setting_is_off_by_default_and_switched_on_by_a_person(tmp_path, monkeypatch):
    from fastapi import HTTPException
    from app import main
    from tests.test_settings_api import fake_request
    assert main.SETTINGS_DEFAULTS["ble_enabled"] is False
    monkeypatch.setattr(main.auth_mod, "disabled", lambda: True)    # the sign-in gate is tested in test_auth
    req, r, _ = fake_request(tmp_path)
    with pytest.raises(HTTPException):
        asyncio.run(main.put_setting(req, "ble_enabled", "yes"))
    assert asyncio.run(main.put_setting(req, "ble_enabled", True)) == {"ble_enabled": True}
    assert r.store.setting("ble_enabled") is True


@arun
async def test_the_write_runs_on_the_callers_loop_and_thread_with_no_thread_of_its_own(rig):
    lk, cl, ad, *_ = await rig()
    seen = []
    orig = ad.write

    async def write(data):
        seen.append((threading.current_thread(), asyncio.get_running_loop()))
        await orig(data)

    ad.write = write
    await lk.acommand("pause", {})
    assert seen == [(threading.current_thread(), asyncio.get_running_loop())]
    assert not [t for t in threading.enumerate() if t.name == "yarbo-ble"]


@arun
async def test_a_slow_ble_write_does_not_block_the_event_loop(rig):
    """The point of #77: while a write is in flight the loop keeps running other tasks."""
    lk, cl, ad, *_ = await rig()
    release, started, ticks = asyncio.Event(), asyncio.Event(), []
    orig = ad.write

    async def slow(data):
        started.set()
        await release.wait()
        await orig(data)

    async def ticker():
        while True:
            ticks.append(1)
            await asyncio.sleep(0.01)

    ad.write = slow
    tick = asyncio.create_task(ticker())
    send = asyncio.create_task(lk.acommand("pause", {}))
    await started.wait()
    n = len(ticks)
    await asyncio.sleep(0.15)                                   # the write is still in flight
    assert not send.done() and len(ticks) >= n + 5              # and the loop kept running other tasks
    release.set()
    assert await send == "ble"
    tick.cancel()
    assert ad.sent_topics() == [("pause", {})]


@arun
async def test_sends_do_not_interleave_their_chunks(rig):
    lk, cl, ad, *_ = await rig()
    ad._mtu = 130                                          # 10 bytes of body per Packet: many writes each
    real = ad.write

    async def slow(data):
        await asyncio.sleep(0)                             # a chance to switch tasks between every chunk
        await real(data)

    ad.write = slow
    async def as_controller(cmd, payload):                  # the Controller takes the slot before a command
        async with lk.send_slot(cmd):
            return await lk.acommand(cmd, payload)

    await asyncio.gather(as_controller("start_plan", {"id": 1, "note": "a" * 60}),
                         lk.aread("get_map", {"note": "b" * 60}), as_controller("pause", {}))
    # each message arrives whole: the scripted robot's reassembler would drop a torn one
    assert sorted(t for t, _ in ad.sent_topics()) == ["get_map", "pause", "start_plan"]


@arun
async def test_a_link_made_for_one_robot_is_no_route_once_another_is_selected(rig):
    lk, cl, ad, got, _ = await rig(replies={"get_map": b"{}"})
    serial = [SN]
    lk.ble._sn = lambda: serial[0]
    assert await lk.acommand("pause", {}) == "ble"
    serial[0] = "YB0000DEMO0002"                              # the selection changed; the link did not
    assert lk.ble_up() is False
    with pytest.raises(NoRoute):
        await lk.acommand("pause", {})
    n = len(ad.writes)
    for pkt in ble_packet.encode_message("get_map", b"{}", 200):
        lk.ble._notified(pkt)
    assert len(ad.writes) == n and got == []


@arun
async def test_a_timed_out_write_may_have_gone_so_nothing_else_is_sent_until_reconnect(rig, monkeypatch):
    lk, cl, ad, got, marked = await rig()
    monkeypatch.setattr(ble, "SEND_TIMEOUT_S", 0.2)
    started = []

    async def hang(data):
        started.append(1)
        await asyncio.sleep(30)

    real, ad.write = ad.write, hang
    with pytest.raises(ConnectionError, match="may or may not"):
        await lk.acommand("pause", {})
    assert started == [1] and lk.ble_up() is False and marked == ["pause"]       # the mark stays: it may arrive
    ad.write = real
    with pytest.raises(NoRoute):
        await lk.acommand("pause", {})                         # nothing follows the one that may still be out
    await lk.ble.connect("Yarbo-test")                         # a fresh link clears it
    assert await lk.acommand("pause", {}) == "ble"


@arun
async def test_a_compressed_body_over_the_limit_is_dropped_not_inflated_again(rig, monkeypatch):
    import zlib
    lk, cl, ad, got, _ = await rig()
    monkeypatch.setattr(ble_packet, "MAX_BODY", 1000)
    bomb = zlib.compress(b"[" + b"0," * 5000 + b"0]")      # inflates past the limit, so it is handed back as is
    for pkt in ble_packet.encode_message("get_map", bomb, 200):
        lk.ble._notified(pkt)
    assert got == []


@arun
async def test_a_send_queued_behind_a_timed_out_one_does_not_follow_it(rig, monkeypatch):
    lk, cl, ad, *_ = await rig()
    monkeypatch.setattr(ble, "SEND_TIMEOUT_S", 0.3)
    started = []

    async def hang(data):
        started.append(1)
        await asyncio.sleep(30)

    ad.write = hang
    a = asyncio.create_task(lk.ble.publish("pause", {}))
    await asyncio.sleep(0.05)
    b = asyncio.create_task(lk.ble.publish("pause", {}))       # passes the connected check, then waits for the lock
    out = await asyncio.gather(a, b, return_exceptions=True)
    assert started == [1] and sorted(type(e).__name__ for e in out) == ["ConnectionError", "DeliveryUncertain"]


@arun
async def test_the_deadline_covers_the_whole_message_not_each_chunk(rig, monkeypatch):
    lk, cl, ad, *_ = await rig()
    ad._mtu = 130                                          # 10 bytes of body per Packet: many writes
    monkeypatch.setattr(ble, "SEND_TIMEOUT_S", 0.3)
    real = ad.write

    async def slow(data):
        await asyncio.sleep(0.1)
        await real(data)

    ad.write = slow
    with pytest.raises(ble.DeliveryUncertain):
        await lk.acommand("start_plan", {"id": 1, "note": "z" * 200})
    assert 1 <= len(ad.writes) < 8 and lk.ble_up() is False


@arun
async def test_a_send_cancelled_mid_write_keeps_its_mark_and_blocks_the_link(rig):
    lk, cl, ad, got, marked = await rig()
    started = asyncio.Event()

    async def hang(data):
        started.set()
        await asyncio.sleep(30)

    ad.write = hang
    t = asyncio.create_task(lk.acommand("pause", {}))
    await started.wait()
    t.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t
    assert marked == ["pause"] and lk.last_command is None and lk.ble_up() is False


@arun
async def test_a_cloud_send_cancelled_before_it_goes_takes_its_mark_back():
    undone = []
    cl = FakeCloud("connected")
    lk = RobotLink(Rec(), cl, None, mark_sent=lambda c: (lambda: undone.append(c)))

    def cancelled(cmd, payload):
        raise asyncio.CancelledError()

    cl.publish = cancelled
    with pytest.raises(asyncio.CancelledError):
        await lk.acommand("pause", {})
    assert undone == ["pause"]


@arun
async def test_a_possibly_delivered_pause_still_counts_as_a_persons_takeover(rig, monkeypatch):
    from app.store import Store
    import tempfile
    store = Store(tempfile.mkdtemp())
    store.set_setting("control_enabled", True)
    lk, cl, ad, *_ = await rig()
    monkeypatch.setattr(ble, "SEND_TIMEOUT_S", 0.2)
    ad.write = lambda data: asyncio.sleep(30)

    async def context(args):
        return {"snapshot_age_s": 1, "route_state": "connected", "plans": [{"id": 1}], "error_code": 0, "battery": 90,
                "running": True, "yard": {"ok": True, "detail": "clear"}, "phone_app_active": False,
                "conditions": "Dry", "presence": True, "writing": False}

    c = control.Controller(store, lk, context, lambda cmd: asyncio.get_running_loop().create_future(),
                           lambda: {"planning": 1, "planning_paused": 0})
    before = c.last_human_cmd_at
    out = await c.send("pause", wait=False)
    assert out["sent"] is False and out["uncertain"] is True and c.last_human_cmd_at > before
    row = store.control_log(1)[0]                     # the audit row says what may have gone, and by which route
    assert row["route"] == "ble" and row["result"]["payload"] == {} and row["result"]["checks"]


@arun
async def test_a_failed_send_audits_what_it_tried_to_send(rig):
    lk, cl, ad, *_ = await rig()
    c, store = _controller(lk)
    ad.fail_after = 0
    out = await c.send("pause", wait=False)
    assert out["sent"] is False and "write failed" in out["error"]
    result = store.control_log(1)[0]["result"]
    assert result["payload"] == {} and result["checks"]


@arun
async def test_a_reconnect_after_a_timeout_tears_the_old_link_down_first(rig, monkeypatch):
    lk, cl, ad, *_ = await rig()
    monkeypatch.setattr(ble, "SEND_TIMEOUT_S", 0.2)
    order = []
    real_dis, real_con = ad.disconnect, ad.connect

    async def dis():
        order.append("disconnect")
        await real_dis()

    async def con(prefix):
        order.append("connect")
        await real_con(prefix)

    ad.write, ad.disconnect, ad.connect = lambda data: asyncio.sleep(30), dis, con
    with pytest.raises(ble.DeliveryUncertain):
        await lk.ble.publish("pause", {})
    await lk.ble.connect("Yarbo-test")
    assert order == ["disconnect", "connect"] and lk.ble_up()


# -- what was decided before the await is asked again once the write lock is held (CodeRabbit on #78) ----------------

def _controller(lk, writing=lambda: False, state=None):
    from app.store import Store
    import tempfile
    store = Store(tempfile.mkdtemp())
    store.set_setting("control_enabled", True)

    async def context(args):
        return {"snapshot_age_s": 1, "route_state": "connected", "plans": [{"id": 1}], "error_code": 0, "battery": 90,
                "running": True, "yard": {"ok": True, "detail": "clear"}, "phone_app_active": False,
                "conditions": "Dry", "presence": True, "writing": False}

    c = control.Controller(store, lk, context, lambda cmd: asyncio.get_running_loop().create_future(),
                           state or (lambda: {"planning": 1, "planning_paused": 0}))
    c.writing = writing
    return c, store


async def _hold_the_write_lock(ad, lk):
    """Starts a read whose write hangs until released, so the next send queues behind it on the write lock."""
    release, started = asyncio.Event(), asyncio.Event()
    real = ad.write

    async def held(data):
        started.set()
        await release.wait()
        await real(data)

    ad.write = held
    first = asyncio.create_task(lk.aread("get_map"))
    await started.wait()
    ad.write = real                                  # only the first send hangs
    return first, release


def _topics(ad):
    return [t for t, _ in ad.sent_topics()]


@arun
async def test_control_switched_off_while_a_ble_send_waits_for_the_lock_refuses_it_unwritten(rig):
    lk, cl, ad, got, marked = await rig()
    c, store = _controller(lk)
    first, release = await _hold_the_write_lock(ad, lk)
    send = asyncio.create_task(c.send("pause", wait=False))
    await asyncio.sleep(0.05)                        # past the controller's checks, waiting on the BLE write lock
    store.set_setting("control_enabled", False)      # a person switches Control off meanwhile
    release.set()
    out = await send
    await first
    assert out["sent"] is False and "control is switched off" in out["refused"]
    assert _topics(ad) == ["get_map"] and cl.sent == [] and lk.last_command is None
    assert lk.ble_up() is True                       # nothing went, so the link is not left uncertain


@arun
async def test_a_command_without_the_slot_never_waits_behind_a_ble_message(rig):
    """Only a Controller holding the slot may wait for the link: a command that finds it busy after its checks is
    refused at once with nothing written, and is not moved to the cloud."""
    lk, cl, ad, got, marked = await rig(cloud="connected")
    cl.state, cl.connected = "signed out", False     # BLE is the only route
    first, release = await _hold_the_write_lock(ad, lk)
    with pytest.raises(ble.BleBusy):
        await lk.acommand("pause", {})
    release.set()
    await first
    assert _topics(ad) == ["get_map"] and cl.sent == [] and lk.ble_up() is True


@arun
async def test_the_slot_is_taken_only_when_ble_is_the_route(rig):
    """A pause the cloud can carry is never held up by a BLE read (Copilot on #78)."""
    lk, cl, ad, *_ = await rig()                     # cloud down: the read goes by BLE and holds its lock
    first, release = await _hold_the_write_lock(ad, lk)
    cl.state, cl.connected = "connected", True       # the cloud comes up while that read is in flight
    async with lk.send_slot("pause"):                # cloud up: nothing to wait for
        assert await asyncio.wait_for(lk.acommand("pause", {}), 1) == "cloud"
    release.set()
    await first
    assert cl.sent == ["pause"]


@arun
async def test_a_map_write_started_while_a_start_waits_for_the_lock_refuses_the_start(rig):
    lk, cl, ad, got, marked = await rig()
    writing = [False]
    c, _ = _controller(lk, writing=lambda: writing[0])
    first, release = await _hold_the_write_lock(ad, lk)
    send = asyncio.create_task(c.send("resume", wait=False))
    await asyncio.sleep(0.05)
    writing[0] = True                                # MapWriter takes its lock meanwhile
    release.set()
    out = await send
    await first
    assert out["sent"] is False and out.get("refused") == "a write to the robot is in progress", out
    assert _topics(ad) == ["get_map"] and c.start_out is None   # nothing went, so no start holds later writes


@arun
async def test_an_error_inside_the_recheck_refuses_the_send_with_nothing_written(rig):
    lk, cl, ad, got, marked = await rig()

    def broken():
        raise RuntimeError("could not tell")

    with pytest.raises(RuntimeError):
        await lk.acommand("pause", {}, recheck=broken)
    assert ad.writes == [] and lk.last_command is None and lk.ble_up() is True


@arun
async def test_a_send_cancelled_mid_write_is_audited_and_still_counts_as_a_persons_takeover(rig):
    lk, cl, ad, *_ = await rig()
    c, store = _controller(lk)
    started = asyncio.Event()

    async def hang(data):
        started.set()
        await asyncio.sleep(30)

    ad.write = hang
    before = c.last_human_cmd_at
    t = asyncio.create_task(c.send("pause", wait=False))
    await started.wait()
    t.cancel()                                       # a shutdown cancels the task while the command goes out
    with pytest.raises(asyncio.CancelledError):
        await t
    assert c.last_human_cmd_at > before
    rows = store.control_log(10)
    assert len(rows) == 1 and rows[0]["cmd"] == "pause", rows       # a cancelled send still leaves its audit row
    assert "uncertain" in str(rows[0]["result"]) and "may or may not have been delivered" in str(rows[0]["result"])
    res = rows[0]["result"] if isinstance(rows[0]["result"], dict) else json.loads(rows[0]["result"])
    assert res["payload"] == {} and res["checks"] and "latency_ms" in res     # the row is as complete as any other


@arun
async def test_bluetooth_switched_off_while_a_start_waits_leaves_no_start_holding_later_writes(rig):
    lk, cl, ad, *_ = await rig()
    enabled = [True]
    lk.ble_enabled = lambda: enabled[0]
    c, _ = _controller(lk)
    first, release = await _hold_the_write_lock(ad, lk)
    send = asyncio.create_task(c.send("resume", wait=False))
    await asyncio.sleep(0.05)
    enabled[0] = False
    release.set()
    out = await send
    await first
    assert out["sent"] is False and out.get("error"), out    # decided after the wait: no route by then
    assert _topics(ad) == ["get_map"] and c.start_out is None


# -- the Controller takes the BLE send slot before it decides (Copilot on #78): nothing it checks can go stale -------

def _controller_with(lk, ctx):
    c, store = _controller(lk)

    async def context(args):
        return dict(ctx)

    c._context = context
    return c, store


@arun
async def test_a_send_waiting_behind_a_ble_message_is_decided_on_the_context_after_the_wait(rig):
    """A guard's resume must not go on a 'yard clear' read before it waited: the context is read once it holds the
    slot, so a person seen meanwhile refuses it."""
    lk, cl, ad, *_ = await rig()
    ctx = {"snapshot_age_s": 1, "route_state": "connected", "plans": [{"id": 1}], "error_code": 0, "battery": 90,
           "running": True, "yard": {"ok": True, "detail": "clear"}, "phone_app_active": False,
           "conditions": "Dry", "presence": True, "writing": False}
    c, _ = _controller_with(lk, ctx)
    first, release = await _hold_the_write_lock(ad, lk)
    send = asyncio.create_task(c.send("resume", actor="guard", wait=False))
    await asyncio.sleep(0.05)
    ctx["yard"] = {"ok": False, "detail": "person seen"}            # Frigate reports a person meanwhile
    release.set()
    out = await send
    await first
    assert out["sent"] is False and "refused" in out, out
    assert _topics(ad) == ["get_map"]


@arun
async def test_a_starts_hold_begins_when_it_holds_the_slot_not_when_it_queued(rig):
    lk, cl, ad, *_ = await rig()
    c, _ = _controller(lk)
    first, release = await _hold_the_write_lock(ad, lk)
    send = asyncio.create_task(c.send("resume", wait=False))
    await asyncio.sleep(0.1)
    released_at = __import__("time").time()
    release.set()
    out = await send
    await first
    assert out["sent"] is True and _topics(ad) == ["get_map", "resume"], out
    assert c.start_out is not None and c.start_out["at"] >= released_at   # the late-watch timer starts at the send


@arun
async def test_the_controllers_slot_is_released_after_the_send_and_on_a_refusal(rig):
    lk, cl, ad, *_ = await rig()
    c, store = _controller(lk)
    store.set_setting("control_enabled", False)
    assert (await c.send("pause", wait=False))["sent"] is False
    store.set_setting("control_enabled", True)
    assert (await c.send("pause", wait=False))["sent"] is True
    assert await asyncio.wait_for(lk.aread("get_map"), 1) == "ble"       # nothing is left holding the write lock


@arun
async def test_a_command_without_the_slot_does_not_slip_in_behind_a_queued_waiter(rig):
    """Opus review of #78: Lock.locked() reads False between a release and the next waiter running, and an acquire
    then queues behind that waiter. Released with a read still queued, a run command without the slot, sent in the
    same loop step, is refused rather than queued."""
    lk, cl, ad, *_ = await rig()
    tr = lk.ble
    held = tr._take()
    await held.__aenter__()                           # another message holds the link
    queued = asyncio.create_task(lk.aread("get_map", {"n": 2}))
    await asyncio.sleep(0.01)                         # the read now waits for the lock
    await held.__aexit__(None, None, None)            # released; the queued read has not run yet
    with pytest.raises(ble.BleBusy):
        await lk.acommand("pause", {})                # no await between the release and this
    await queued
    assert _topics(ad) == ["get_map"]


# -- a read that waits for the write lock (#97, #99, #100) ---------------------------------------------------------

def _no_open_marks(r):
    """Nothing is kept for a send that went: no open mark, and no older mark held behind the newest."""
    return all(not m["open"] and m["prev"] is None for m in r._marks.values())


def _bare_recorder(lk=None):
    from app.recorder import Recorder
    r = Recorder.__new__(Recorder)
    r._sent, r._pending, r.reads_sent, r.link, r.loop = {}, {}, 0, lk, asyncio.get_running_loop()
    return r


def _reply_arrives(r, topic, data):
    """What Recorder._handle does with a data_feedback reply for the waiters (the part under test)."""
    for fut in r._pending.pop(topic, []):
        if not fut.done():
            fut.set_result(data)


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_a_failed_sends_undo_takes_back_only_its_own_mark_in_either_order(order, monkeypatch):
    from app import recorder
    from app.recorder import Recorder
    clock = [1000.0]
    monkeypatch.setattr(recorder.time, "time", lambda: clock[0])
    r = Recorder.__new__(Recorder)
    r._sent = {}
    undos = []
    for _ in range(2):                                   # two reads of one command overlap: the second queues behind
        undos.append(r.mark_sent("get_wifi_list"))
        clock[0] += 5
    assert r._sent["get_wifi_list"] == 1005.0
    undos[order[0]]()
    if order[0] == 0:
        assert r._sent["get_wifi_list"] == 1005.0       # the newer read's mark stands
    else:
        assert r._sent["get_wifi_list"] == 1000.0       # the older read is still out: its mark comes back
    undos[order[1]]()
    assert "get_wifi_list" not in r._sent               # both failed: nothing of either is left
    undos[0]()
    undos[1]()
    assert "get_wifi_list" not in r._sent               # an undo twice does nothing more


def test_an_undo_leaves_a_mark_that_something_else_set_since(monkeypatch):
    from app import recorder
    from app.recorder import Recorder
    clock = [1000.0]
    monkeypatch.setattr(recorder.time, "time", lambda: clock[0])
    r = Recorder.__new__(Recorder)
    r._sent = {"get_map": 900.0}
    undo = r.mark_sent("get_map")
    r._sent["get_map"] = 1010.0                          # another path (a request's own stamp) came after
    undo()
    assert r._sent["get_map"] == 1010.0
    undo = r.mark_sent("get_map")
    clock[0] += 1
    undo()
    assert r._sent["get_map"] == 1010.0                  # back to what it was before this mark


@arun
async def test_an_early_reply_while_a_ble_read_waits_for_the_lock_does_not_satisfy_it(rig):
    lk, cl, ad, *_ = await rig()
    r = _bare_recorder(lk)
    first, release = await _hold_the_write_lock(ad, lk)
    task = asyncio.create_task(r.request("get_map", timeout=2))
    await asyncio.sleep(0.05)
    assert r._pending.get("get_map", []) == []          # still queued: nothing is waiting for a reply yet
    _reply_arrives(r, "get_map", {"stale": True})       # an older read's reply lands meanwhile
    release.set()
    await first
    await asyncio.sleep(0.05)                           # this read's own write goes out; now it waits
    assert not task.done() and len(r._pending["get_map"]) == 1
    _reply_arrives(r, "get_map", {"fresh": True})
    assert (await task) == {"fresh": True}              # the reply that came after its write, not the early one
    assert r._pending.get("get_map", []) == []


@arun
async def test_a_queued_read_that_is_refused_leaves_no_waiter(rig):
    enabled = [True]
    lk, cl, ad, *_ = await rig()
    lk.ble_enabled = lambda: enabled[0]
    r = _bare_recorder(lk)
    first, release = await _hold_the_write_lock(ad, lk)
    task = asyncio.create_task(r.request("get_map", timeout=2))
    await asyncio.sleep(0.05)
    enabled[0] = False
    release.set()
    await first
    with pytest.raises(NoRoute):                         # the link's last word, reached once the lock is held (#100)
        await task
    assert r._pending.get("get_map", []) == [] and _topics(ad) == ["get_map"]
    assert r.reads_sent == 0


def _wifi_recorder(lk, tmp_path, monkeypatch):
    """With the survey's one clock (time.time(), as messages are received by) synthetic and moving on at every read."""
    from app import recorder
    from app.store import Store
    from tests.test_wifi_survey import Clock
    clock = Clock(1000.0)
    monkeypatch.setattr(recorder.time, "time", clock)
    r = _bare_recorder(lk)
    r.store, r.run_id, r.t, r.update_at = Store(str(tmp_path)), 1, {"x": 1.0, "y": 2.0}, 0.0
    r.wifi_survey, r._wifi_asked, r._wifi_waiting, r._wifi_answer_at = None, 0.0, None, 0.0
    r._wifi_foreign_at, r.activity, r.transport = 0.0, "mowing", None
    r._surveying = lambda: True
    r._save_survey = lambda: None
    r.can_read = lambda: True
    return r


@arun
async def test_a_wifi_ask_waits_only_once_it_goes_out_and_a_failed_one_is_taken_back(rig, tmp_path, monkeypatch):
    lk, cl, ad, *_ = await rig()
    r = _wifi_recorder(lk, tmp_path, monkeypatch)
    first, release = await _hold_the_write_lock(ad, lk)
    ask = asyncio.create_task(r._poll_wifi())
    await asyncio.sleep(0.05)
    assert r._wifi_waiting is None and r.wifi_survey["asked"] == 0     # queued: not yet an ask

    async def lost(data):
        raise OSError("link lost")
    ad.write = lost                                                    # the first read's write is already held
    release.set()
    await first
    await ask
    assert r._wifi_waiting is None and r.wifi_survey["asked"] == 0     # armed, failed, still open: taken back


@arun
async def test_a_failed_wifi_send_does_not_unask_one_that_was_already_answered(rig, tmp_path, monkeypatch):
    lk, cl, ad, *_ = await rig()
    r = _wifi_recorder(lk, tmp_path, monkeypatch)
    real = ad.write

    async def answered_then_fails(data):
        r._on_wifi({"topic": "get_wifi_list", "state": 0, "data": {"wifi_list": []}}, time.time())   # answered mid-send
        raise OSError("link lost")

    ad.write = answered_then_fails
    await r._poll_wifi()
    ad.write = real
    s = r.wifi_survey
    assert s["asked"] == 1 and s["answered"] == 1                      # answered never exceeds asked


@arun
async def test_an_uncertain_wifi_delivery_keeps_waiting_for_its_answer(rig, tmp_path, monkeypatch):
    lk, cl, ad, *_ = await rig()
    r = _wifi_recorder(lk, tmp_path, monkeypatch)
    monkeypatch.setattr(ble, "SEND_TIMEOUT_S", 0.05)

    async def hang(data):
        await asyncio.sleep(5)

    ad.write = hang
    await r._poll_wifi()
    assert r._wifi_waiting is not None and r.wifi_survey["asked"] == 1  # it may still be answered
    r._on_wifi({"topic": "get_wifi_list", "state": 0, "data": {"wifi_list": []}}, time.time())
    s = r.wifi_survey
    assert s["answered"] == 1 and s["answered"] <= s["asked"]


@arun
async def test_a_wifi_ask_refused_while_queued_is_never_counted(rig, tmp_path, monkeypatch):
    lk, cl, ad, *_ = await rig()
    r = _wifi_recorder(lk, tmp_path, monkeypatch)
    lk.ble_enabled = lambda: False                       # off before it can go: the route is gone at once
    cl.state, cl.connected = "signed out", False
    r.can_read = lambda: True
    await r._poll_wifi()
    assert r._wifi_waiting is None and r.wifi_survey["asked"] == 0


def test_the_controllers_context_makes_no_robot_reads():
    """Controller.send holds the BLE write lock while it reads the context, so a context that awaited a robot read
    (which needs that lock) would deadlock. Nothing may be added there without a bound on the wait."""
    import inspect
    import re
    from app import ops
    src = inspect.getsource(ops.Ops.context)
    awaited = re.findall(r"await (?:self\.)?([\w.]+)", src)
    assert awaited, "the context no longer awaits anything: drop this guard"
    # any mention of a robot read, even passed to a helper (await helper(self.rec.reload_map)), fails
    assert not re.search(r"\b(?:request\w*|reload_map|_send_read|aread|acommand|read_area_records)\b", src)


def test_an_undo_called_twice_does_not_take_back_another_sends_mark(monkeypatch):
    from app import recorder
    from app.recorder import Recorder
    clock = [1000.0]
    monkeypatch.setattr(recorder.time, "time", lambda: clock[0])
    r = Recorder.__new__(Recorder)
    r._sent = {}
    first = r.mark_sent("get_wifi_list")
    clock[0] += 5
    r.mark_sent("get_wifi_list")                        # a second read is still pending
    first()
    first()
    assert r._sent["get_wifi_list"] == 1005.0


def test_a_released_mark_leaves_no_state_and_a_later_failure_falls_back_to_it(monkeypatch):
    from app import recorder
    from app.recorder import Recorder
    clock = [1000.0]
    monkeypatch.setattr(recorder.time, "time", lambda: clock[0])
    r = Recorder.__new__(Recorder)
    r._sent = {}
    ok = r.mark_sent("get_map")
    ok.release()                                        # it went
    assert _no_open_marks(r)
    clock[0] += 5
    bad = r.mark_sent("get_map")
    bad()
    assert r._sent["get_map"] == 1000.0                 # the sent one stands
    ok()                                                # a stale undo after release does nothing
    assert r._sent["get_map"] == 1000.0 and _no_open_marks(r)


@arun
async def test_a_successful_send_through_the_link_releases_its_mark(rig):
    from app.recorder import Recorder
    r = Recorder.__new__(Recorder)
    r._sent = {}
    lk, cl, ad, *_ = await rig()
    lk.mark_sent = r.mark_sent
    await lk.aread("get_map")
    await lk.acommand("pause", {})
    assert _no_open_marks(r)
    ad.fail_after = len(ad.writes)
    with pytest.raises(ConnectionError):
        await lk.aread("get_map")
    assert _no_open_marks(r) and "get_map" in r._sent       # the failed one was taken back to the earlier send's mark


@arun
async def test_a_wifi_ask_is_timed_and_placed_from_when_it_goes_out_not_when_it_queued(rig, tmp_path, monkeypatch):
    lk, cl, ad, *_ = await rig()
    r = _wifi_recorder(lk, tmp_path, monkeypatch)
    first, release = await _hold_the_write_lock(ad, lk)
    ask = asyncio.create_task(r._poll_wifi())
    await asyncio.sleep(0.05)
    time.time.t, r.t = 1020.0, {"x": 9.0, "y": 9.0}     # 20 s queued, and the robot has moved
    release.set()
    await first
    await ask
    went = r._wifi_waiting[0]
    assert went == pytest.approx(1020.0, abs=0.01) and r._wifi_waiting[1:] == (9.0, 9.0) and r._wifi_asked == went
    r.update_at = time.time()
    r._on_wifi({"topic": "get_wifi_list", "state": 0, "data": {"wifi_list": []}}, went + 2)
    assert r.wifi_survey["reply_s"] == [pytest.approx(2)] and r.wifi_survey["late"] == 0


def test_an_older_failed_mark_does_not_erase_an_intervening_successful_send(monkeypatch):
    from app import recorder
    from app.recorder import Recorder
    clock = [1000.0]
    monkeypatch.setattr(recorder.time, "time", lambda: clock[0])
    r = Recorder.__new__(Recorder)
    r._sent = {}
    a = r.mark_sent("get_map")
    clock[0] = 1005.0
    r.mark_sent("get_map").release()                    # B went
    clock[0] = 1010.0
    c = r.mark_sent("get_map")
    a()
    c()
    assert r._sent["get_map"] == 1005.0                 # B's mark stands


@arun
async def test_a_wifi_ask_queued_when_the_survey_ends_is_never_sent(rig, tmp_path, monkeypatch):
    lk, cl, ad, *_ = await rig()
    r = _wifi_recorder(lk, tmp_path, monkeypatch)
    first, release = await _hold_the_write_lock(ad, lk)
    ask = asyncio.create_task(r._poll_wifi())
    await asyncio.sleep(0.05)
    s = r.wifi_survey
    r.wifi_survey, r._wifi_waiting = None, None          # the run ended: _finish_wifi_survey
    r._surveying = lambda: False
    release.set()
    await first
    await ask
    assert _topics(ad) == ["get_map"] and r._wifi_waiting is None and s["asked"] == 0


def test_equal_stamps_are_told_apart_when_three_overlapping_sends_fail_in_any_order(monkeypatch):
    from app import recorder
    from app.recorder import Recorder
    monkeypatch.setattr(recorder.time, "time", lambda: 1000.0)       # a coarse clock: every mark has one stamp
    for order in ((2, 0, 1), (0, 1, 2), (1, 2, 0)):
        r = Recorder.__new__(Recorder)
        r._sent = {}
        undos = [r.mark_sent("get_wifi_list") for _ in range(3)]
        for i in order:
            undos[i]()
        assert r._sent == {} and r._marks == {}, order


@arun
async def test_a_wifi_ask_whose_cooldown_ended_while_queued_is_not_sent(rig, tmp_path, monkeypatch):
    lk, cl, ad, *_ = await rig()
    r = _wifi_recorder(lk, tmp_path, monkeypatch)
    first, release = await _hold_the_write_lock(ad, lk)
    ask = asyncio.create_task(r._poll_wifi())
    await asyncio.sleep(0.05)
    r._wifi_answer_at = time.time()                      # an older answer landed meanwhile: its repeats are not ours
    release.set()
    await first
    await ask
    assert _topics(ad) == ["get_map"] and r._wifi_waiting is None and r.wifi_survey["asked"] == 0


def test_equal_stamps_with_a_release_keep_the_successful_send(monkeypatch):
    from app import recorder
    from app.recorder import Recorder
    monkeypatch.setattr(recorder.time, "time", lambda: 1000.0)
    r = Recorder.__new__(Recorder)
    r._sent = {}
    a = r.mark_sent("get_map")
    r.mark_sent("get_map").release()                    # B, with A's stamp, went
    a()
    assert r._sent["get_map"] == 1000.0                 # B's mark stands


@arun
async def test_a_reply_received_before_the_read_was_armed_but_handled_after_does_not_satisfy_it(rig):
    lk, cl, ad, *_ = await rig()
    r = _bare_recorder(lk)
    first, release = await _hold_the_write_lock(ad, lk)
    task = asyncio.create_task(r.request("get_map", timeout=2))
    await asyncio.sleep(0.05)
    received_at = time.time()                            # received while the read waits, put on the queue...
    await asyncio.sleep(0.05)
    release.set()
    await first
    await asyncio.sleep(0.05)                            # ...the read is armed...
    r._resolve_waiters("get_map", {"stale": True}, received_at)     # ...and the queue is handled only now
    assert not task.done() and len(r._pending["get_map"]) == 1
    r._resolve_waiters("get_map", {"fresh": True}, time.time())
    assert (await task) == {"fresh": True}
    assert r._armed_at == {}
