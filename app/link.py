"""The one way messages go to the robot: Yarbo's cloud broker (app/cloud.py), as the official app's do.

The robot's own broker on the home network was a second route until firmware V3.14.4x closed it (#91); the panel
now has no local route at all. RobotLink stays the single doorway so every send is checked, marked and counted in one
place:

Entry points: `read()` takes only the read requests (commands.READ_ONLY_COMMANDS); `command()` takes only the run
commands (control.CATALOGUE) and only Controller calls it; `write_command()` takes only the captured writes
(mapwrite.WRITE_COMMANDS) and only MapWriter calls it. Nothing else reaches CloudTransport.publish
(tests/test_guards.py). cmd_vel is refused everywhere. Every send is recorded through `mark_sent` before it goes, so
the robot echoing it back (which can be handled before the send call returns) is never taken for someone else's
command; a send that fails takes its mark back.

An optional BLE route (app/ble.py, ADR 0017) sits behind the same doorway, off by default: it needs the `ble_enabled`
setting and a transport, and is used only for a run command or a read the cloud can't carry now (the cloud, when it
carries commands, always wins). The cmd_vel and allowlist checks run before any route is chosen. Map writes never go
by BLE (ADR 0004: not captured), nor the cloud-video commands (ble.NEVER_ON_BLE). One send takes one route and is
never repeated on the other, even when it fails; own-echo marks are made per send whatever the route.

Two forms of each send share every check: `command()` and `read()` are synchronous and cloud only (the cloud's publish
never blocks); `acommand()` and `aread()` are awaitable and may take the BLE route, whose write is awaited on the
caller's own event loop (never a thread, never a blocked loop). Controller and Recorder use the awaitable forms.
"""
import asyncio
import contextlib
import time

from .ble import NEVER_ON_BLE, DeliveryUncertain
from .commands import check_command, check_read_only

ROUTE = "cloud"
ROUTE_BLE = "ble"
QUIET_COMMANDS = frozenset({"set_working_state"})   # not shown as the link's last command
ON_ONLY = frozenset({"smart_vision_control", "set_working_state"})   # sent only as {"state": 1}


class NoRoute(ConnectionError):
    """The Yarbo cloud can't carry the message (signed out, connecting, or the demo robot that takes no commands)."""


class RobotLink:
    def __init__(self, rec, cloud, store, mark_sent=None, ble=None, ble_enabled=None):
        self.rec, self.cloud, self.store = rec, cloud, store
        self.ble = ble                                       # app.ble.BleTransport, or None: no BLE route at all
        self.ble_enabled = ble_enabled or (lambda: False)    # the ble_enabled setting, read live; off unless given
        self.mark_sent = mark_sent or (lambda cmd: None)   # (cmd) -> undo or None: own-send record
        self.last_command: dict | None = None

    def cloud_up(self) -> bool:
        c = self.cloud
        return bool(c and c.state == "connected" and getattr(c, "connected", True))

    def ble_up(self) -> bool:
        """BLE is a route only with a transport, the setting on, and a connected link: all three."""
        b = self.ble
        return bool(b is not None and self.ble_enabled() is True and b.state == "connected" and b.connected)

    def _cloud_command_route(self) -> str | None:
        return ROUTE if self.cloud_up() and getattr(self.cloud, "takes_commands", True) else None

    def read_route(self) -> str | None:
        return ROUTE if self.cloud_up() else (ROUTE_BLE if self.ble_up() else None)

    def command_route(self) -> str | None:
        """None for the demo robot, which answers reads and takes no commands."""
        return self._cloud_command_route() or (ROUTE_BLE if self.ble_up() else None)

    def write_route(self) -> str | None:
        return self._cloud_command_route()       # map writes are cloud only (ADR 0004)

    def _pick(self, cmd: str, reading: bool = False, writing: bool = False, ble: bool = True):
        """(route, transport) for one send, chosen once: the cloud when it can carry it, else BLE when it may (and
        the caller can await it). None when neither can. Called only after the entry point's checks, so the cmd_vel
        refusal never depends on it."""
        if writing:
            return (ROUTE, self.cloud) if self._cloud_command_route() else (None, None)
        if reading and self.cloud_up():
            return ROUTE, self.cloud
        if not reading and self._cloud_command_route():
            return ROUTE, self.cloud
        if ble and cmd not in NEVER_ON_BLE and self.ble_up():
            return ROUTE_BLE, self.ble
        return None, None

    @property
    def state(self) -> str:
        """For the interlocks: "connected" while the cloud carries commands."""
        return "connected" if self.command_route() else "no route to the robot"

    # -- sending ---------------------------------------------------------------------------------------------------
    def _command_checks(self, cmd: str, payload: dict) -> None:
        """The run command's checks, before any route is picked (cmd_vel is refused here, as everywhere)."""
        check_command(cmd)
        from . import control
        if cmd not in control.CATALOGUE:
            raise NoRoute(f"{cmd} is not a run command")
        # on only, checked again here as cmd_vel is blocked at every layer (True and 1.0 are not 1)
        on = list(payload) == ["state"] and type(payload["state"]) is int and payload["state"] == 1
        if cmd in ON_ONLY and not on:
            raise NoRoute(f"{cmd} is only {{\"state\": 1}}")

    def read(self, cmd: str, payload: dict | None = None) -> str:
        """A read request, cloud only and synchronous. Returns the route it went."""
        check_read_only(cmd)
        return self._send(cmd, payload or {}, reading=True)

    async def aread(self, cmd: str, payload: dict | None = None, before=None) -> str:
        """A read request that may take the BLE route: awaited, so a slow write never stalls the caller's loop.
        `before` is called once, right before the request goes out on either route (on BLE: after the write lock is
        taken), so the caller can start waiting for the reply then and not while the read is queued."""
        check_read_only(cmd)
        return await self._asend(cmd, payload or {}, reading=True, before=before)

    def command(self, cmd: str, payload: dict) -> str:
        """A run command, cloud only and synchronous. Returns the route it went."""
        self._command_checks(cmd, payload)
        return self._send(cmd, payload)

    async def acommand(self, cmd: str, payload: dict, recheck=None) -> str:
        """A run command (Controller only) that may take the BLE route. Returns the route it went. `recheck` is the
        caller's last word, asked again right before anything goes out on either route (see BleTransport.publish):
        whatever it raises refuses the command with nothing sent."""
        self._command_checks(cmd, payload)
        return await self._asend(cmd, payload, recheck=recheck, no_wait=True)

    def send_slot(self, cmd: str):
        """For Controller.send: when BLE is the route this command would take now, hold its write lock while the
        Controller decides and sends, so a send queued behind another BLE message never goes on checks made before it
        waited. Nothing is held when the cloud would carry it (its publish never waits), so a pause is never held up
        by a BLE read. If the route changes to BLE after this, the send does not wait for the lock (acommand: no_wait)."""
        b = self.ble
        route, _ = self._pick(cmd, ble=True)
        if route == ROUTE_BLE and b is not None and hasattr(b, "slot"):
            return b.slot()
        return contextlib.nullcontext()

    def write_command(self, cmd: str, payload: dict, route: str | None = None) -> str:
        """A captured write (MapWriter only). Returns the route it went. `route` is the write's route so far (MapWriter
        keeps one for the whole write); there is only the cloud."""
        check_command(cmd)
        from . import mapwrite
        if cmd not in mapwrite.WRITE_COMMANDS:
            raise NoRoute(f"{cmd} is not a map or settings write")
        if route not in (None, ROUTE):
            raise NoRoute(f"no {route} route to the robot")
        return self._send(cmd, payload, writing=True)

    def _begin(self, cmd: str, reading: bool, writing: bool, ble: bool):
        route, transport = self._pick(cmd, reading=reading, writing=writing, ble=ble)
        if route is None:
            raise NoRoute(self._why_none())
        return route, transport, self.mark_sent(cmd)     # marked before it goes: the echo can be handled first

    @staticmethod
    def _release(undo) -> None:
        """The send is over without being taken back: its mark stands, so the recorder need not keep its undo state."""
        release = getattr(undo, "release", None)
        if callable(release):
            release()

    def _sent(self, cmd: str, route: str, reading: bool) -> str:
        if not reading and cmd not in QUIET_COMMANDS:    # a keep-awake beat every 4 s is not "the last command"
            self.last_command = {"cmd": cmd, "route": route, "at": time.time()}
        return route

    def _send(self, cmd: str, payload: dict, reading: bool = False, writing: bool = False) -> str:
        route, transport, undo = self._begin(cmd, reading, writing, ble=False)
        try:
            transport.publish(cmd, payload)
        except BaseException:
            if callable(undo):
                undo()                   # it never went, so it is not ours
            raise
        self._release(undo)
        return self._sent(cmd, route, reading)

    async def _asend(self, cmd: str, payload: dict, reading: bool = False, recheck=None, no_wait: bool = False,
                     before=None) -> str:
        route, transport, undo = self._begin(cmd, reading, False, ble=True)

        def last_word() -> None:
            if route == ROUTE_BLE and self.ble_enabled() is not True:
                raise NoRoute("Bluetooth was switched off before the command went")   # never moved to the cloud
            if recheck is not None:
                recheck()
            if before is not None:
                before()                 # last, so a refusal above leaves nothing armed

        try:
            if route == ROUTE_BLE:
                await transport.publish(cmd, payload, recheck=last_word, no_wait=no_wait)   # awaited on this loop
            else:
                last_word()                              # no await from here to the publish, which never blocks
                transport.publish(cmd, payload)
        except DeliveryUncertain:
            self._release(undo)
            raise                        # it may still arrive: its echo is still ours
        except asyncio.CancelledError:
            if route != ROUTE_BLE and callable(undo):
                undo()                   # a cloud publish has no await in it, so a cancel means it never went
            if route == ROUTE_BLE:
                self._release(undo)
            raise                        # BLE: cancelled mid-write may be part out, so the mark stays (it expires)
        except BaseException:
            if callable(undo):
                undo()                   # it never went, so it is not ours
            raise
        self._release(undo)
        return self._sent(cmd, route, reading)

    def why_no_writes(self) -> str | None:
        """Why a map or settings write can't go out now (None when it can): the checks before a write ask this."""
        return None if self.write_route() else self._why_none()

    def _why_none(self) -> str:
        if self.cloud_up():
            return "the demo robot takes no commands"
        return f"the Yarbo cloud is {getattr(self.cloud, 'state', 'not set up')} (Settings → Robot)"

    def status(self) -> dict:
        out = {"cloud": self.cloud_up(), "reads": self.read_route(), "commands": self.command_route(),
               "writes": self.write_route(), "last_command": self.last_command}
        if self.ble is not None:
            out["ble"] = self.ble_up()
        return out
