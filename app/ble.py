"""An optional Bluetooth (BLE) transport behind app.link.RobotLink (ADR 0017, fork issue #73, upstream #150).

Off by default, and not a doorway of its own: RobotLink checks every command and read first (the 0002 refusal of
cmd_vel and the other motor commands, the run-command and read allowlists) and only then picks a route. This module
sends bytes it is handed and refuses anything RobotLink would never hand it (`allowed`), as a second lock, not the
first. Map writes are not carried (ADR 0004: their BLE encodings are not captured), nor the cloud-video keep-alive
commands (NEVER_ON_BLE).

`BleTransport` has the shape of `CloudTransport` as RobotLink uses it, except that `publish(cmd, payload)` is a
coroutine, awaited on the application's own event loop (no thread of its own, so a slow write never stalls the loop),
raising ConnectionError when it did not go, `state`, `connected` and `takes_commands`; incoming messages are handed
to the same `on_message(topic, decoded, ts)` the cloud path uses (Ops._from_cloud), with the topic spelled as the
cloud spells a robot message, so DeviceMSG and replies are handled once, in one place.

The device I/O is a `BleAdapter`, shaped for bleak (BlueZ) but library-agnostic. This PR has none that touches
Bluetooth: tests use a fake. The bleak adapter is a later PR and needs a robot and a capture (ADR 0017). Framing is
app/ble_packet.py's; nothing here re-implements it.
"""
import abc
import asyncio
import contextlib
import json
import logging
import threading
import time
from collections.abc import Callable

from . import ble_packet

log = logging.getLogger(__name__)

# Commands that are never carried on BLE even when RobotLink would allow them on the cloud:
#  * the camera-on and keep-awake commands belong to the cloud video path, and the own-echo accounting for them
#    (recorder.COUNTED_OWN) expects the cloud's echo, which a BLE send would never produce;
#  * preview_snowbot_area_path is protobuf over BLE in the official app (ADR 0017 / 0004): not captured, so cloud only.
NEVER_ON_BLE = frozenset({"smart_vision_control", "set_working_state", "preview_snowbot_area_path"})
SEND_TIMEOUT_S = 5.0     # for all of one message's writes together: the awaiting caller waits this long at most


class DeliveryUncertain(ConnectionError):
    """A write timed out, or failed after its first chunk: the message may still reach the robot, so RobotLink keeps
    its own-send mark, and the link takes nothing more until it is connected again."""


class BleAdapter(abc.ABC):
    """The device I/O a BleTransport needs: one GATT central link to one robot. Async, as bleak is. There is no real
    implementation in this PR; the bleak one is a later PR (ADR 0017), written against this and the tests' fake.

    `mtu` is the agreed ATT MTU in bytes (what `ble_packet.encode_message` is given). `is_connected` is True only while
    a link is up. `write` is one GATT write-without-response of one whole Packet and raises on failure. The callback set
    by `set_notify_callback` receives the raw bytes of each notification (one Packet) and must be safe to call from
    the adapter's own thread or loop. `connect`, `disconnect` and `write` are awaited on the application's event loop
    and must give way promptly when cancelled (a timed-out write is cancelled and awaited)."""

    @property
    @abc.abstractmethod
    def mtu(self) -> int: ...

    @property
    @abc.abstractmethod
    def is_connected(self) -> bool: ...

    @abc.abstractmethod
    async def connect(self, name_prefix: str) -> None:
        """Find a robot by advertised name prefix and connect, subscribing to notifications."""

    @abc.abstractmethod
    async def disconnect(self) -> None: ...

    @abc.abstractmethod
    async def write(self, data: bytes) -> None: ...

    @abc.abstractmethod
    def set_notify_callback(self, callback: Callable[[bytes], None]) -> None: ...


def allowed(cmd: str) -> bool:
    """What this transport will carry, as a second lock behind RobotLink: a documented read or a run command, never a
    hard-blocked command, a map write or a NEVER_ON_BLE one."""
    from . import control, mapwrite
    from .commands import READ_ONLY_COMMANDS
    if cmd in control.HARD_BLOCKED or cmd in mapwrite.WRITE_COMMANDS or cmd in NEVER_ON_BLE:
        return False
    return cmd in READ_ONLY_COMMANDS or cmd in control.CATALOGUE


class BleBusy(ConnectionError):
    """A run command found the BLE link busy with another message after its checks: refused, not queued, so it never
    goes on checks made before a wait. Nothing was written."""


class BleTransport:
    takes_commands = True

    def __init__(self, adapter: BleAdapter, on_message: Callable[[str, object, float], None],
                 sn: Callable[[], str | None], compress: bool = False):
        self.adapter, self._on_message, self._sn = adapter, on_message, sn
        self.compress = compress         # whether the module takes zlib: unconfirmed until captured, so off
        self.published = 0
        self.error = ""
        self._bound_sn: str | None = None    # the robot this link was made for; a different selected serial is no link
        self._uncertain = False              # a write timed out or broke off: part may be out, no send until reconnect
        self._reasm = ble_packet.Reassembler()
        self._rlock = threading.Lock()   # the Reassembler is fed from the adapter's thread
        self._wlock = asyncio.Lock()     # one message's chunks are written without another's between them
        self._users = 0                  # tasks holding _wlock or waiting for it (_take): see publish's no_wait
        self._slot_owner = None          # the task holding _wlock through slot(), whose publish needs no second take
        adapter.set_notify_callback(self._notified)

    # -- state, as RobotLink reads it from the cloud transport ----------------------------------------------------
    @property
    def connected(self) -> bool:
        """Up only for the robot it was connected for: if the selected serial changed since, this is no link to it."""
        return bool(self.adapter.is_connected and self._bound_sn and self._bound_sn == self._sn()
                    and not self._uncertain)

    @property
    def state(self) -> str:
        return "connected" if self.connected else "disconnected"

    async def connect(self, name_prefix: str) -> None:
        """Connect for the robot selected now (Ops's serial); a later change of serial drops the link to it."""
        sn = self._sn()
        if not sn:
            raise ConnectionError("no robot serial to bind the BLE link to")
        async with self._take():         # not while a send is in progress
            try:
                if self._uncertain:      # an old write may be part out: end that link before making another
                    await asyncio.wait_for(self.adapter.disconnect(), 10.0)
                await asyncio.wait_for(self.adapter.connect(name_prefix), 30.0)
            except Exception as exc:
                self.error = str(exc) or type(exc).__name__
                raise
        with self._rlock:
            self._reasm = ble_packet.Reassembler()       # nothing half-received from an earlier link counts
        self._bound_sn, self._uncertain, self.error = sn, False, ""

    async def close(self) -> None:
        self._bound_sn = None
        try:
            if self.adapter.is_connected:
                await asyncio.wait_for(self.adapter.disconnect(), 10.0)
        except Exception:
            log.warning("BLE disconnect failed")

    @contextlib.asynccontextmanager
    async def _take(self):
        """_wlock, counted while waited for and while held."""
        self._users += 1
        try:
            async with self._wlock:
                yield
        finally:
            self._users -= 1

    # -- out ---------------------------------------------------------------------------------------------------------
    @contextlib.asynccontextmanager
    async def slot(self):
        """Hold the write lock for a whole decision: the Controller takes it before it reads the context and runs its
        checks, so the send that follows goes with no wait between the checks and the first chunk. A publish from the
        task holding the slot uses it as is; every other send waits for it."""
        task = asyncio.current_task()
        if task is not None and self._slot_owner is task:
            yield
            return
        async with self._take():
            self._slot_owner = task
            try:
                yield
            finally:
                self._slot_owner = None

    async def publish(self, cmd: str, payload: dict, recheck=None, no_wait: bool = False) -> None:
        """Only app.link.RobotLink calls this, after its checks. Raises ConnectionError when the message did not all go;
        it is never sent again (the link does not retry or fall back to the cloud). Awaited on the caller's loop.
        `recheck`: called once the write lock is held and before the first chunk, because a send can wait here behind
        another one and what the caller decided before may no longer hold. Whatever it raises refuses the send with
        nothing written (an error inside it refuses too: fail closed). `no_wait` (run commands): never wait for the
        lock; unless this task holds the slot, a busy link refuses the send (BleBusy)."""
        if not allowed(cmd):
            raise ConnectionError(f"BLE does not carry {cmd}")
        if not self.connected:
            raise ConnectionError(f"BLE is {self.state}")
        body = json.dumps(payload, separators=(",", ":")).encode()
        try:
            chunks = ble_packet.encode_message(cmd, body, self.adapter.mtu, self.compress)
        except ValueError as exc:
            raise ConnectionError(f"BLE could not frame {cmd}: {exc}") from exc
        task = asyncio.current_task()
        held = task is not None and self._slot_owner is task      # this task already holds the lock (slot())
        # Not _wlock.locked(): that reads False between a release and the next waiter running, and an acquire then
        # queues behind that waiter. A count of holders and waiters is exact, and nothing awaits between this test
        # and _take() below, so a run command without the slot takes a free lock at once or is refused.
        if no_wait and not held and self._users:
            raise BleBusy(f"BLE is busy with another message; {cmd} was not sent")
        async with contextlib.nullcontext() if held else self._take():
            if not self.connected:       # re-checked: a send queued behind one that timed out must not follow it
                raise ConnectionError(f"BLE is {self.state}")
            if recheck is not None:
                recheck()                # e.g. Control or Bluetooth switched off while this send waited for the lock
            done = [0]                   # chunks written so far
            try:
                await asyncio.wait_for(self._write_all(chunks, done), SEND_TIMEOUT_S)   # the whole message at once
            except asyncio.CancelledError:
                self._uncertain = True   # the caller gave up mid-write: part may be out, so nothing follows it
                raise
            except TimeoutError as exc:
                self._uncertain = True   # part or all may be out: no other message follows it on this link
                raise DeliveryUncertain("BLE write timed out; the message may or may not have been delivered") from exc
            except Exception as exc:
                if done[0]:              # failed after a chunk went: the robot holds part of it, the rest may be out
                    self._uncertain = True
                    raise DeliveryUncertain(f"BLE write failed part-way ({done[0]} of {len(chunks)} chunks went); "
                                            "the message may or may not have been delivered") from exc
                raise ConnectionError(f"BLE write failed: {exc}") from exc
        self.published += 1

    async def _write_all(self, chunks: list[bytes], done: list[int]) -> None:
        for chunk in chunks:
            await self.adapter.write(chunk)
            done[0] += 1

    # -- in ----------------------------------------------------------------------------------------------------------
    def _notified(self, raw: bytes) -> None:
        with self._rlock:
            msg = self._reasm.feed(raw)
        if msg is None:
            return
        sn = self._sn()
        if not sn or sn != self._bound_sn or not msg.topic or "/" in msg.topic:
            log.warning("BLE message dropped: not the robot this link was made for, or an odd topic")
            return
        try:
            data = json.loads(msg.body)     # already inflated (and bounded) by the Reassembler: never inflated twice
        except ValueError:
            log.warning("BLE %s: body is not JSON (or is a compressed body over the size limit), dropped", msg.topic)
            return
        try:
            self._on_message(f"snowbot/{sn}/device/{msg.topic}", data, time.time())
        except Exception:
            log.exception("BLE message handler failed")

    def status(self) -> dict:
        return {"state": self.state, "error": self.error, "commands_sent": self.published}
