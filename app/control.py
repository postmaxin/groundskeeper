"""Robot control (spec §10). The only module that can command the robot, and it is OFF until switched on.

Every request passes, in order:
1. the catalogue (five official run commands, the cameras-on switch and the keep-awake; anything else, including
   manual drive, is refused),
2. the master switch (setting `control_enabled`, default False),
3. the interlocks for that command (§10.3), enforced here and not only in the UI,
then goes out through app.link.RobotLink (the Yarbo cloud, the only route to the robot) and is written to the audit
log with its route and result, whatever happened.

The robot sends no reply to run commands (nothing comes back for start_plan or pause on either broker), so a
command is confirmed by the robot's state changing the way the command should change it (CONFIRM below).
"""
import asyncio
import contextlib
import contextvars
import json
import logging
import random
import time

from . import why
from .ble import BleBusy, DeliveryUncertain
from .link import NoRoute

log = logging.getLogger(__name__)

CATALOGUE = {
    # Optional start_percent (a whole number, 1 to START_PERCENT_MAX): start part-way through the plan, as the SDK's
    # start_plan(start_percent) does (docs/dev/protocol.md, Run commands). Absent or 0 = from the beginning.
    "start_plan": {"label": "Start plan", "args": ("plan_id",)},
    "pause": {"label": "Pause", "args": ()},
    "resume": {"label": "Resume", "args": ()},
    "stop": {"label": "Stop", "args": ()},
    "cmd_recharge": {"label": "Return to dock", "args": ()},
    # From the official app (docs/dev/protocol.md: Robot video, and the phone-app commands table). Switches the robot's
    # cameras on for the live view, nothing else. Only on: "off" also cut the official app's view on a phone, so a
    # client leaves switching off to the robot or the app.
    "smart_vision_control": {"label": "Cameras on", "args": ()},
    # The keep-awake the official app sends while it is open (docs/dev/protocol.md), so the robot streams its cameras.
    # Fixed payload {"state": 1}; there is no "state 0". People only, and only inside a window a person started from
    # the Cameras tile (Controller.keep_awake, §13), so /api/control/send alone cannot keep the robot awake.
    "set_working_state": {"label": "Keep awake", "args": ()},
}
HARD_BLOCKED = {"cmd_vel"}  # manual drive: never, from anyone
KEEP_AWAKE = "set_working_state"
KEEP_AWAKE_PAYLOAD = {"state": 1}
KEEP_AWAKE_MIN_S = 3.0        # at most one beat this often from the panel, whoever asks (a browser sends one every 4 s)
KEEP_AWAKE_GAP_S = 15.0       # no beat this long = the watching has stopped; the next beat is a new start
KEEP_AWAKE_MAX_S = 15 * 60    # one press of play keeps the robot awake at most this long; then a person presses again
KEEP_AWAKE_JITTER_S = 1.0     # each beat waits a random 0..this first, so the app's beats cannot stay in step (§13)
# A refusal on one of these ends the window: the robot went offline or out of reach, or the time is up.
KEEP_AWAKE_ENDS_ON = ("Robot online", "Route to the robot", "Within the time limit")
# Set only while Controller.keep_awake is sending (per task): a keep-awake from anywhere else (/api/control/send, say)
# has no window, so it is refused, and every beat gets the rate limit and the jitter.
_IN_BEAT = contextvars.ContextVar("keep_awake_beat", default=False)
# Set while Controller.send reads the context for a start: the plan's head labels are then read from the robot's area
# records, not only from the map the panel last read, so a relabel in the app counts at once (ADR 0015).
FRESH_LABELS = contextvars.ContextVar("fresh_labels", default=False)

GATE_DEFAULTS = {
    "min_battery_pct": 30,
    "require_dry": True,            # scheduler: Conditions must be Dry
    "allow_damp": False,            # scheduler: also accept Damp
    "presence_required": True,      # scheduler: someone home per Alarmo; unknown counts as a fail
    "yard_clear_minutes": 10,
    "yard_labels": ["person", "dog", "cat"],
    "phone_app_quiet_s": 60,        # no phone-app keep-awake seen in this window
    "yard_clear_required": True,    # start check: no person/animal on the yard cameras for yard_clear_minutes
    "guard_person": "pause",        # during a run: pause | dock | notify | ignore
    "guard_rain": "dock",
    "guard_everyone_left": "dock",
    "guard_after_dark": "dock",     # a plan that charged mid-run and heads back out after sunset is sent home
    "guard_resume": False,          # after a guard PAUSE, resume by itself once the cause is gone (opt-in)
    "guard_resume_after_min": 5,    # ...and has stayed gone this long
}
GUARD_ACTIONS = ("pause", "dock", "notify", "ignore")
STRICT_ACTORS = ("mcp", "token")    # an AI assistant, or a program with an API token: nobody here is watching
ONLINE_S = 120                      # a report older than this no longer says what the robot is doing ("Robot online")
SNOW_BLOWER = 1                     # HeadMsg.head_type of the only head that relaxes a mowing rule (ADR 0009)
NOT_FOR_SNOW = "not for the snow blower"
START_PERCENT_MAX = 99              # a start point is 1..99 % of the plan; 100 would be a start with nothing left


# An area's `labels` say which heads it is for, in the robot's head numbers (docs/dev/map-writes.md; [static read] app
# 3.19.10: 1 snow blower, 2 blower, 3 lawn mower, 4 Smart Cover). The heads with no label of their own in the app are
# left out, so a plan for them is "not known", never refused: Mower Pro (5) and Lawn Mini (10) are lawn mowers.
AREA_LABELS = {1: "snow blower", 2: "blower", 3: "lawn mower", 4: "Smart Cover", 99: "trimmer"}   # 99: path memory
HEAD_LABEL = {1: 1, 2: 2, 3: 3, 4: 4, 5: 3, 10: 3}     # Mower Pro, Lawn Mini: lawn mower (inferred for the Lawn Mini)


def plan_heads(plan: dict, area_labels: dict) -> set:
    """The head labels of a plan's areas (the union; an area with no labels adds none)."""
    out = set()
    for aid in (plan or {}).get("areaIds") or []:
        out.update(x for x in area_labels.get(aid) or () if type(x) is int)
    return out


def plan_runs_with(plan: dict, area_labels: dict) -> set | None:
    """The head labels the plan can run with: those every labelled feature carries (ADR 0015). None when none of its
    features is labelled, so the map can't say; an empty set when its features share no head."""
    sets = [set(x for x in area_labels.get(aid) if type(x) is int) for aid in (plan or {}).get("areaIds") or []
            if area_labels.get(aid)]
    return set.intersection(*sets) if sets else None


# A sidewalk's `head_type` as the area label it counts as in a plan ([static read] app 3.19.10: 1 sidewalk, for the
# snow blower; 4 patrol line, the Smart Cover's; 99 path memory, the trimmer's: no area label of its own, so it counts
# as 99, which no other head is, and a path memory plan is refused with any other head on).
SIDEWALK_LABEL = {1: [1], 4: [4], 99: [99]}


def sidewalk_ids(map_raw: dict | None) -> set:
    return {s["id"] for s in (map_raw or {}).get("sidewalks") or [] if isinstance(s, dict) and type(s.get("id")) is int}


def area_labels(map_raw: dict | None) -> dict:
    """{feature id: [labels], or None where they aren't known} for what a plan's `areaIds` can name: areas (their
    labels; None where the map leaves them out) and sidewalks (by their head_type, SIDEWALK_LABEL). The app puts a
    sidewalk's id in a plan's areaIds ([static read] app 3.19.10). An id without an int is left out; an id that names
    both an area and a sidewalk is None (which one the plan means can't be told: the check fails closed). None is
    "not known", never "no labels" ([] is that)."""
    out = {a["id"]: (list(a["labels"]) if isinstance(a.get("labels"), list) else None)
           for a in (map_raw or {}).get("areas") or [] if isinstance(a, dict) and type(a.get("id")) is int}
    for s in (map_raw or {}).get("sidewalks") or []:
        if not isinstance(s, dict) or type(s.get("id")) is not int:
            continue
        label = SIDEWALK_LABEL.get(s.get("head_type")) if type(s.get("head_type")) is int else None
        out[s["id"]] = None if s["id"] in out else (list(label) if label is not None else None)
    return out


def unread_areas(plan: dict | None, labels: dict) -> list:
    """The plan's areas whose labels are not known: not on the map, or not read (None)."""
    return [aid for aid in (plan or {}).get("areaIds") or [] if labels.get(aid) is None]


def head_check(plan: dict | None, labels: dict, head_type, head_age_s, walks=()) -> tuple:
    """(ok, detail, hard) for "Plan is for the attached head". Hard: a plan with any labelled feature whose labels
    leave out the attached head is a refusal, so a mow plan never starts with the snow blower on, nor a plan mixing
    lawn and snow areas (ADR 0015); unlabelled features add nothing either way. A head that isn't
    known (none reported, not a whole number, a negative code, a report past the Robot online limit, or from the
    future) fails closed, as Robot online would; so does a plan area whose labels could not be read (not on the map,
    or left out of it and the robot's area records not read). Listed as not known, not blocking, only where nothing
    could tell: a head with no label of its own in the app (the labels say nothing about it), or a plan none of whose
    areas is labelled (blocking those would stop every start on such a robot or map)."""
    heads = plan_heads(plan, labels)
    age_ok = isinstance(head_age_s, (int, float)) and not isinstance(head_age_s, bool) and 0 <= head_age_s < ONLINE_S
    if type(head_type) is not int or head_type < 0 or not age_ok:
        return None, "the attached head is not known (no recent report of it)", True
    want = HEAD_LABEL.get(head_type)
    if want is None:
        return None, "not known: the attached head has no area label", False
    unread = unread_areas(plan, labels)
    if unread:                               # fail closed: an area whose labels could not be read may be another head's
        return None, f"the heads of area or sidewalk {', '.join(map(str, unread))} could not be read", True
    if not heads:
        return None, "not known: none of the plan's areas is labelled for a head", False
    attached = AREA_LABELS[want]
    # A plan with sidewalks is for their head (the plan editor makes it so; one made in the app may mix): the attached
    # head must be the sidewalks', whatever its areas say.
    walk_heads = {x for aid in (plan or {}).get("areaIds") or [] if aid in set(walks) for x in labels.get(aid) or ()}
    if walk_heads and want not in walk_heads:
        names = ", ".join(AREA_LABELS.get(x, f"head {x}") for x in sorted(walk_heads))
        return False, f"{attached} attached, but the plan's sidewalks are for {names}", True
    names = ", ".join(AREA_LABELS.get(x, f"head {x}") for x in sorted(heads))
    other = [aid for aid in (plan or {}).get("areaIds") or []          # labelled, but not for the attached head
             if labels.get(aid) and want not in {x for x in labels[aid] if type(x) is int}]
    if not other:
        return True, f"{attached} attached; the plan is for {names}", True
    if want in heads:
        return False, (f"{attached} attached, but area or sidewalk {', '.join(map(str, other))} of the plan is for "
                       f"another head (the plan is for {names})"), True
    return False, f"{attached} attached, but the plan's areas are for {names}", True


def snow_blower(head_type, snapshot_age_s) -> bool:
    """ADR 0009: is the snow blower attached, by a report that is still fresh? Only then is Lawn dry left unchecked and
    the rain guard held to a notification. head_type and its age come from the last message that itself named a head
    (Recorder.head_type, head_at). Every other head, no head, a head not heard yet, a value that is not a whole
    number, a report past the Robot online limit and an age below zero (the server's clock went back) all get the
    full mowing rules: unknown fails closed."""
    if type(head_type) is not int or head_type != SNOW_BLOWER:
        return False
    if isinstance(snapshot_age_s, bool) or not isinstance(snapshot_age_s, (int, float)):
        return False
    return 0 <= snapshot_age_s < ONLINE_S


def _i(t: dict, k: str) -> int:
    v = t.get(k)
    return int(v) if isinstance(v, (int, float)) else 0


# How each run command shows up in the robot's state: (seconds to wait, test on the flat telemetry, what it means).
LATE_WATCH_S = 180   # an unconfirmed command is still watched this long (from the send) for the robot acting late
CONFIRM = {
    "start_plan": (60, lambda t: _i(t, "planning") > 0 and _i(t, "planning_paused") == 0, "the plan is running"),
    "pause": (30, lambda t: _i(t, "planning_paused") == 1, "the robot reports its plan paused"),
    "resume": (45, lambda t: _i(t, "planning_paused") == 0 and _i(t, "planning") > 0, "the plan is running again"),
    "stop": (45, lambda t: _i(t, "planning") == 0 and _i(t, "recharging") != 1
             and max(abs(t.get("speed_l") or 0), abs(t.get("speed_r") or 0)) < 0.05, "the robot has stopped"),
    "cmd_recharge": (45, lambda t: _i(t, "recharging") > 0 or _i(t, "charging") > 0,
                     "the robot is heading to its dock"),
}


def payload_for(cmd: str, args: dict) -> dict:
    if cmd == "start_plan":
        # As the SDK builds it: "percent" only for a start part-way through, never a 0. The Start point check has
        # refused a bad one before this; should a caller ever skip it, nothing is built (never a start from the
        # beginning that nobody asked for).
        pct = start_percent_of(args)
        if pct is None:
            raise Refused("Start point: not a whole number in range")
        return {"id": int(args["plan_id"]), **({"percent": pct} if pct else {})}
    if cmd == "cmd_recharge":
        return {"cmd": 2}  # the firmware requires cmd=2 (official SDK)
    if cmd in ("smart_vision_control", KEEP_AWAKE):
        return {"state": 1}  # a constant: there is no payload a caller can change into "off"
    return {}


class Refused(Exception):
    def __init__(self, reason: str, checks: list | None = None):
        super().__init__(reason)
        self.reason, self.checks = reason, checks or []


def gates(store) -> dict:
    return {**GATE_DEFAULTS, **(store.setting("gates") or {})}


def check(cmd: str, args: dict, ctx: dict, cfg: dict, actor: str) -> list[dict]:
    """Interlocks. ctx is a snapshot of everything the checks need (built by the recorder).
    Each check: {name, ok: True|False|None (unknown), hard: bool, detail}. A failed hard check refuses the command;
    a failed soft check refuses it unless the caller explicitly overrides (manual starts only)."""
    out = []

    def add(name, ok, detail, hard=True):
        out.append({"name": name, "ok": ok, "hard": hard, "detail": detail})

    add("Robot online", ctx["snapshot_age_s"] is not None and ctx["snapshot_age_s"] < ONLINE_S,
        f"last snapshot {ctx['snapshot_age_s']} s ago" if ctx["snapshot_age_s"] is not None else "no data")
    add("Route to the robot", ctx["route_state"] == "connected", ctx["route_state"])
    # ADR 0009: Lawn dry is a mowing rule. With the snow blower attached it is listed, not checked, for every actor.
    snow = snow_blower(ctx.get("head_type"), ctx.get("head_age_s"))
    if cmd in ("start_plan", "resume"):
        # A map, settings or Wi-Fi write in progress must finish first (#57): a Wi-Fi join holds the writer for up to
        # a minute while it checks. Unknown (no writer to ask) blocks too. Pause, stop and dock are never held back.
        w = ctx.get("writing")
        add("No write to the robot in progress", w is False,
            "a write to the robot is in progress" if w else "no write in progress" if w is False else "unknown")
    if cmd == "resume" and (actor == "guard" or actor in STRICT_ACTORS):
        # Nobody pressed this here (a guard, an AI assistant, an API token): every check is hard and unknown counts as a fail
        # (blades start spinning).
        add("No active error", not ctx["error_code"], f"error code {ctx['error_code'] or 'none'}")
        yc = ctx["yard"]
        add("Yard clear (Frigate)", yc["ok"] is True, yc["detail"])
        pa = ctx["phone_app_active"]
        add("Phone app not driving it", pa is False, "unknown" if pa is None else ("phone app active" if pa else "quiet"))
        if cfg["require_dry"] and snow:
            add("Lawn dry", None, NOT_FOR_SNOW, hard=False)
        elif cfg["require_dry"]:
            ok_states = {"Dry", "Damp"} if cfg["allow_damp"] else {"Dry"}
            add("Lawn dry", ctx["conditions"] in ok_states, ctx["conditions"] or "no weather data")
        if cfg["presence_required"]:
            add("Someone home (Alarmo)", ctx["presence"] is True,
                {True: "yes", False: "Alarmo armed away", None: "unknown"}[ctx["presence"]])
        return out
    if cmd == "smart_vision_control":
        # Allowed idle or running, like pause, stop and dock: it only starts the robot's video, so the route and
        # online checks are all it needs. The one extra rule is that "on" is the only thing that can be asked for.
        # An absent state means on; any other value (0, 2, "1", true, 1.0) fails closed.
        add("People only", actor == "user",
            "a person at the panel" if actor == "user"
            else f"{actor} may not switch the cameras on: the video is for people")
        s = args.get("state", 1)
        add("Cameras on only", type(s) is int and s == 1,
            "switching on" if type(s) is int and s == 1
            else f"state {s!r} refused: the panel only switches the cameras on")
    if cmd == KEEP_AWAKE:
        # Allowed idle or running, like the cameras-on switch: a beat says nothing about a run. The window is the
        # server's own record (ctx["awake_for_s"], set by Controller.send from Controller.keep_awake), never the
        # request.
        add("People only", actor == "user", "a person at the panel" if actor == "user"
            else f"{actor} may not keep the robot awake: the video is for people")
        s = args.get("state", 1)
        add("Keep awake only", type(s) is int and s == 1,
            "keep awake" if type(s) is int and s == 1 else f"state {s!r} refused: the panel only sends state 1")
        add("Robot video on", ctx.get("robot_video") is True,
            "on" if ctx.get("robot_video") is True else "robot video is off (Settings → Robot)")
        a = ctx.get("awake_for_s")
        add("Within the time limit", a is not None and a < KEEP_AWAKE_MAX_S,
            "only the Cameras tile keeps it awake, after a press of play" if a is None else
            f"{a / 60:.0f} of {KEEP_AWAKE_MAX_S // 60} min" if a < KEEP_AWAKE_MAX_S else
            f"{KEEP_AWAKE_MAX_S // 60} min are up: press Open on the Cameras tile to keep watching")
    if cmd != "start_plan":
        return out
    plan_ids = {p.get("id") for p in ctx["plans"]}
    pid = plan_id_of(args)
    add("Plan exists", pid is not None and pid in plan_ids, f"plan {args.get('plan_id')}")
    plan = next((p for p in ctx["plans"] if p.get("id") == pid), None)
    ok, detail, hard = head_check(plan, ctx.get("area_labels") or {}, ctx.get("head_type"), ctx.get("head_age_s"),
                                  ctx.get("sidewalk_ids") or ())
    add("Plan is for the attached head", ok, detail, hard=hard)
    if args.get("start_percent") is not None:
        # Listed only when a start point was asked for. Anything but a whole number in range is refused, never
        # rounded or clamped into one: the robot would start somewhere nobody chose.
        pct = start_percent_of(args)
        add("Start point", pct is not None,
            "from the beginning" if pct == 0 else f"from {pct}% of the plan" if pct
            else f"{repr(args['start_percent'])[:40]} refused: a whole number from 0 to {START_PERCENT_MAX}")
    add("No active error", not ctx["error_code"], f"error code {ctx['error_code'] or 'none'}")
    batt = ctx["battery"]
    add("Battery", batt is not None and batt >= cfg["min_battery_pct"],
        f"{batt}% (minimum {cfg['min_battery_pct']}%)" if batt is not None else "unknown")
    add("Not already running", not ctx["running"], "a run is in progress" if ctx["running"] else "idle")
    # #232: an update can restart the robot mid-run. Soft (a person may override; the scheduler, an assistant and a
    # token may not), and it only ever holds a start back: anything but None from the context counts as an update.
    fu = ctx.get("firmware_update")
    add("No firmware update in progress", fu is None, _update_detail(fu), hard=False)
    # A start from an assistant or an API token (STRICT_ACTORS) is held to the strictest reading: what is unknown counts
    # as a fail, and the lawn and presence checks are hard whenever they are switched on. A person at the panel can see
    # the unknowns.
    strict = actor in STRICT_ACTORS
    yc = ctx["yard"]
    if strict and cfg.get("yard_clear_required", True):
        add("Yard clear (Frigate)", yc["ok"] is True, yc["detail"])
    elif not cfg.get("yard_clear_required", True):
        add("Yard clear (Frigate)", None, "check switched off (Settings → Run rules)", hard=False)
    else:
        add("Yard clear (Frigate)", yc["ok"] if yc["ok"] is not None else None, yc["detail"], hard=yc["ok"] is not None)
    pa = ctx["phone_app_active"]
    # Unknown (no route that shows the app) blocks the starts nobody is watching (scheduler, assistant); a person's
    # start from the panel goes ahead with the unknown shown.
    add("Phone app not driving it", (pa is False) if strict else (None if pa is None else not pa),
        "unknown (no link to the robot)" if pa is None else ("phone app active" if pa else "quiet"),
        hard=strict or pa is not None or actor == "scheduler")
    cond = ctx["conditions"]
    ok_states = {"Dry", "Damp"} if cfg["allow_damp"] else {"Dry"}
    if snow:
        add("Lawn dry", None, NOT_FOR_SNOW, hard=False)
    elif strict and cfg["require_dry"]:
        add("Lawn dry", cond in ok_states, cond or "no weather data")
    elif cond is None:
        add("Lawn dry", None, "no weather data", hard=actor == "scheduler" and cfg["require_dry"])
    else:
        add("Lawn dry", cond in ok_states or not cfg["require_dry"], cond, hard=actor == "scheduler")
    pres = ctx["presence"]
    if strict and cfg["presence_required"]:
        add("Someone home (Alarmo)", pres is True,
            {True: "yes", False: "Alarmo armed away", None: "unknown (Home Assistant not connected)"}[pres])
    elif pres is None:
        add("Someone home (Alarmo)", None, "unknown (Home Assistant not connected)",
            hard=cfg["presence_required"] and actor == "scheduler")
    else:
        add("Someone home (Alarmo)", pres, "yes" if pres else "Alarmo armed away", hard=actor == "scheduler")
    return out


def _update_detail(fu) -> str:
    """The No firmware update in progress check's detail, from the context's {version, progress} (or None)."""
    if fu is None:
        return "none reported"
    if not isinstance(fu, dict):
        return "an update is reported"
    p = fu.get("progress")
    pct = f": {p:g}%" if isinstance(p, (int, float)) and not isinstance(p, bool) else ""
    return f"update to {fu.get('version') or 'a new version'}{pct}"


def plan_id_of(args: dict) -> int | None:
    """A plan id is an integer (or an integer string). null, booleans and junk are never coerced into a plan."""
    v = args.get("plan_id")
    if isinstance(v, bool):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def start_percent_of(args: dict) -> int | None:
    """Where in the plan a start begins: 0 (absent: from the beginning) or a whole number up to START_PERCENT_MAX.
    None = not a valid start point (a boolean, a string, a fraction, out of range); the Start point check refuses it."""
    v = args.get("start_percent")
    if v is None:
        return 0
    if type(v) is not int or not 0 <= v <= START_PERCENT_MAX:
        return None
    return v


def verdict(checks: list[dict], override: bool) -> tuple[bool, str]:
    hard_fail = [c for c in checks if c["hard"] and c["ok"] is not True]
    soft_fail = [c for c in checks if not c["hard"] and c["ok"] is False]
    if hard_fail:
        return False, "; ".join(f"{c['name']}: {c['detail']}" for c in hard_fail)
    if soft_fail and not override:
        return False, "; ".join(f"{c['name']}: {c['detail']}" for c in soft_fail) + " (can be overridden)"
    return True, "ok"


# Commands that say nothing about the run: they never count as a person stepping in (last_human_cmd_at) and never
# replace the status stream's `last` (a Pause's result stays visible).
RUN_NEUTRAL = frozenset({"smart_vision_control", KEEP_AWAKE})


class Controller:
    def __init__(self, store, link, context_fn, expect_reply_fn, state_fn=None):
        """link: app.link.RobotLink (command, state).
        context_fn(args) -> ctx dict (async). expect_reply_fn(cmd) -> Future resolved by the matching data_feedback; registered BEFORE
        publishing so a fast reply cannot be missed. state_fn() -> the robot's latest flat telemetry, used to confirm
        a command took effect (None = no confirmation)."""
        self.store = store
        self.link = link
        self._context, self._expect, self._state = context_fn, expect_reply_fn, state_fn
        self._lock = asyncio.Lock()
        self.poll_s = 0.5
        self.last_human_cmd_at = 0.0      # last command sent from this panel by a person or the scheduler
        self.last: dict | None = None     # the last background-confirmed command, for the status stream
        self.start_out: dict | None = None  # the last start or resume this panel sent: {"cmd", "at"} (#69)
        self.writing = lambda: False      # a write to the robot holds the writer's lock; set by Ops
        self._tasks: set = set()
        self._beat_at = None              # monotonic time of the last keep-awake attempt (the rate limit), any viewer
        self._beat_ok_at = None           # monotonic time of the last one that went out; None = none since it stopped
        self._awake_since = None          # monotonic start of the keep-awake window a person opened; None = none
        # () -> {"snapshot_age_s", "route_state"}: all a beat's checks need, without the yard or presence lookups (set
        # by Ops; None = the full context). A beat every 4 s must not hold the lock across Frigate's timeouts.
        self.light_context = None

    async def _watch(self, cmd: str, fut: asyncio.Future, last: dict, rowid: int, logged: dict) -> None:
        """Confirm a background command; the audit row gets the outcome, the status stream gets `last`."""
        try:
            try:
                res = await self._confirm(cmd, fut)
            except Exception as exc:
                res = {"confirmed": None, "confirm": f"could not check ({exc})", "reply": None}
            last.update(confirmed=res["confirmed"], confirm=res["confirm"], done=True)
            reply = res.get("reply") or {}
            self.store.update_control_result(rowid, {**logged, "confirmed": res["confirmed"], "confirm": res["confirm"],
                                                     "state": reply.get("state"), "msg": reply.get("msg") or res["confirm"]})
            if res["confirmed"] is not None:
                self.store.event("command_confirmed" if res["confirmed"] else "command_unconfirmed",
                                 f"{cmd}: {res['confirm']}")
            if res["confirmed"] is False and not res.get("reply"):
                await self._watch_late(cmd, rowid, logged, res, last)
        except Exception:
            log.exception("confirming %s failed", cmd)
            last["done"] = True

    async def _watch_late(self, cmd: str, rowid: int, logged: dict, res: dict, last: dict) -> None:
        """After "no change seen": keep looking, quietly, up to LATE_WATCH_S from the send. In the weak patch the robot
        can act a minute late (a Return to dock marked unconfirmed at 45 s, with the robot heading home a minute later).
        The first verdict stands for anything that acted on it (the guards retry on it); this only sets the record
        straight. Nothing is sent."""
        timeout, test, meaning = CONFIRM.get(cmd, (15, None, ""))
        if test is None or self._state is None:
            return
        start = time.time() - timeout
        while time.time() - start < LATE_WATCH_S:
            await asyncio.sleep(self.poll_s)
            if test(self._state() or {}):
                took = time.time() - start
                note = f"{meaning}, late ({took:.0f} s)"
                last.update(confirmed=True, confirm=note)
                self.store.update_control_result(rowid, {**logged, "confirmed": True, "confirm": note, "late": True})
                self.store.event("command_confirmed_late", f"{cmd}: {note}")
                return

    async def _confirm(self, cmd: str, fut: asyncio.Future) -> dict:
        """Wait for the robot to show the command took effect (or to reject it in a reply). The robot normally sends
        no reply to run commands, so the state change is the confirmation."""
        timeout, test, meaning = CONFIRM.get(cmd, (15, None, ""))
        if self._state is None:
            test = None
        start = time.time()
        reply = None
        while time.time() - start < timeout:
            if fut.done() and reply is None:
                reply = fut.result()
                if reply.get("state") not in (0, None):
                    return {"confirmed": False, "reply": reply,
                            "confirm": f"the robot refused: {reply.get('msg') or reply.get('state')}"}
                if test is None:
                    return {"confirmed": True, "reply": reply, "confirm": "the robot replied OK"}
            if test is not None and test(self._state() or {}):
                return {"confirmed": True, "reply": reply,
                        "confirm": f"{meaning} ({time.time() - start:.0f} s)"}
            await asyncio.sleep(self.poll_s)
        if not fut.done():
            fut.cancel()
        return {"confirmed": False if test is not None else None, "reply": reply,
                "confirm": f"no change seen in {timeout} s" if test is not None else "no reply"}

    def enabled(self) -> bool:
        return bool(self.store.setting("control_enabled", False))

    async def keep_awake(self, actor: str = "user", start: bool = False) -> dict:
        """One keep-awake beat for the Cameras tile (§13), sent through send() and check() like any command.

        The server never repeats a beat: the open tile asks for one every 4 s, so closing it stops them. `start` (a
        person pressed Open, a camera, or Try again) opens a window of KEEP_AWAKE_MAX_S; check() refuses beats outside
        one, and a refusal for the time limit, the robot going offline or losing its route ends the window, so the
        person presses play again. At most one beat every KEEP_AWAKE_MIN_S, whoever asks: a request inside that is
        dropped quietly before send() (several open tabs would otherwise fill the audit log with refusals). Each beat
        waits a random 0..KEEP_AWAKE_JITTER_S first, so the phone app's own beats cannot stay in step with the panel's
        (recorder.own_echo). The start and the stop of the beats are each one event."""
        now = time.monotonic()
        if start and actor == "user":
            self._awake_since = now
        if self._beat_at is not None and now - self._beat_at < KEEP_AWAKE_MIN_S:
            return {"sent": False, "limited": True}
        self._beat_at = now
        if not self.enabled():
            # Nothing would go out: answered here, without an audit row per beat, as before send(). The window still
            # runs out, so a tile left open with Control off stops asking too.
            out = {"sent": False, "control_off": True, "refused": "control is switched off (Settings → Safety)"}
            if self._awake_since is None or now - self._awake_since >= KEEP_AWAKE_MAX_S:
                self._awake_since, out["ended"] = None, True
            return out
        await asyncio.sleep(random.uniform(0, KEEP_AWAKE_JITTER_S))
        token = _IN_BEAT.set(True)
        try:
            out = await self.send(KEEP_AWAKE, {}, actor=actor, wait=False)
        finally:
            _IN_BEAT.reset(token)
        failed = {c["name"] for c in out.get("checks") or [] if c["hard"] and c["ok"] is not True}
        # No route at all (the cloud signed out, say) ends it too: nothing can go out until a person tries again.
        if not out.get("sent") and (failed & set(KEEP_AWAKE_ENDS_ON) or out.get("error")):
            capped = "Within the time limit" in failed and self._awake_since is not None
            self._awake_since = None
            out["ended"] = True
            if self._beat_ok_at is not None:
                self._beat_ok_at = None
                self.store.event("keep_awake_stopped", "the panel stopped keeping the robot awake: "
                                 + ("its time was up" if capped else "the robot is offline or out of reach"))
        if not out.get("sent") and not self.enabled():
            out["control_off"] = True
        if out.get("sent"):
            if self._beat_ok_at is not None and now - self._beat_ok_at > KEEP_AWAKE_GAP_S:
                self._beat_stopped(self._beat_ok_at, end_window=False)   # noticed late: say it now (this press stands)
            if self._beat_ok_at is None:
                self.store.event("keep_awake_started", "the robot is being kept awake for the Cameras tile")
            self._beat_ok_at = time.monotonic()
        return out

    def _beat_stopped(self, last_at: float, end_window: bool = True) -> None:
        self._beat_ok_at = None
        if end_window:
            self._awake_since = None      # the window ends with the beats: a later beat needs a new press
        self.store.event("keep_awake_stopped", f"the Cameras tile stopped keeping the robot awake "
                                               f"(last beat {time.monotonic() - last_at:.0f} s ago)")

    def keep_awake_tick(self) -> None:
        """Called from an existing loop: the beats have stopped once none came for KEEP_AWAKE_GAP_S."""
        if self._beat_ok_at is not None and time.monotonic() - self._beat_ok_at > KEEP_AWAKE_GAP_S:
            self._beat_stopped(self._beat_ok_at)

    async def preview(self, cmd: str, args: dict, actor: str = "user") -> dict:
        ctx = await self._context(args)
        checks = check(cmd, args, ctx, gates(self.store), actor)
        ok, reason = verdict(checks, override=False)
        return {"cmd": cmd, "enabled": self.enabled(), "would_send": ok and self.enabled(), "reason": reason,
                "checks": checks,
                "why": why.from_checks(checks, self.enabled(), ctx.get("plans") if cmd == "start_plan" else None)}

    def start_settling(self) -> str | None:
        """Why a write to the robot must wait: a start or resume this panel sent has not shown in the robot's state
        yet (#69). The robot can take a minute to act, so this holds for LATE_WATCH_S from the send. Once the robot
        shows the plan the hold ends for good (a later pause does not bring it back) and the plan checks take over,
        the writer's own included. None = no start in the way."""
        s = self.start_out
        if not s:
            return None
        age = time.time() - s["at"]
        test = CONFIRM[s["cmd"]][1]
        if age >= LATE_WATCH_S or (self._state is not None and test(self._state() or {})):
            self.start_out = None
            return None
        return (f"{CATALOGUE[s['cmd']]['label']} was sent {age:.0f} s ago and the robot does not show the plan running "
                f"yet; try again in a moment (writes wait up to {LATE_WATCH_S // 60} min after a start)")

    def _last_word(self, cmd: str) -> None:
        """Asked just before the send, and again by the link right before anything goes out (the BLE route can wait
        for its write lock): Control still on, and no write to the robot started meanwhile (#69)."""
        if not self.enabled():
            raise Refused("control is switched off (Settings → Safety)")
        if cmd in ("start_plan", "resume") and self.writing():
            raise Refused("a write to the robot is in progress")

    def _cancelled_send(self, cmd: str, args: dict, actor: str, fut, payload=None, checks=None,
                        started: float | None = None) -> None:
        """The send's task was cancelled while the command was going out (a shutdown, say). On BLE part or all of it
        may be out, so it is audited like an uncertain delivery, and a person's command still counts as a takeover."""
        if actor != "guard" and cmd not in RUN_NEUTRAL:
            self.last_human_cmd_at = time.time()
        fut.cancel()
        result = {"sent": False, "cmd": cmd, "error": "cancelled while sending; it may or may not have been delivered",
                  "uncertain": True, "payload": payload, "checks": checks}
        if started is not None:
            result["latency_ms"] = round((time.time() - started) * 1000)
        try:
            self.store.log_control(actor, "unknown", cmd, json.dumps(args), result)
        except Exception:
            log.exception("could not write the audit row for a cancelled send")

    async def send(self, cmd: str, args: dict | None = None, actor: str = "user", override: bool = False,
                   wait: bool | str = True) -> dict:
        """wait=True waits for the robot's state to confirm it. wait=False returns as soon as it is out (the caller
        watches the state itself, see Ops guards). wait="background" returns at once and confirms in the background,
        publishing the outcome as `last` (the panel's buttons: a browser request is not held open for a minute)."""
        args = args or {}
        started = time.time()
        mine = payload = checks = None
        # The BLE send slot is taken before anything is decided: the context, the checks and the start's hold are
        # all made after any wait for another BLE message, with no await between them and the send but the write.
        slot = getattr(self.link, "send_slot", None)
        async with self._lock, (slot(cmd) if slot else contextlib.nullcontext()):
            try:
                if cmd in HARD_BLOCKED:
                    raise Refused(f"{cmd} is permanently blocked")
                if cmd not in CATALOGUE:
                    raise Refused(f"{cmd} is not in the control catalogue")
                missing = [a for a in CATALOGUE[cmd]["args"] if args.get(a) is None]
                if missing:
                    raise Refused(f"missing {', '.join(missing)}")
                if not self.enabled():
                    raise Refused("control is switched off (Settings → Safety)")
                if cmd == KEEP_AWAKE and self.light_context is not None:
                    ctx = dict(self.light_context())
                else:
                    fresh = FRESH_LABELS.set(cmd == "start_plan")
                    try:
                        ctx = await self._context(args)
                    finally:
                        FRESH_LABELS.reset(fresh)
                if cmd == KEEP_AWAKE:           # the window is the server's own record, never the request's
                    since = self._awake_since if _IN_BEAT.get() else None
                    ctx["awake_for_s"] = None if since is None else time.monotonic() - since
                    ctx["robot_video"] = bool(self.store.setting("robot_video_enabled", False))
                checks = check(cmd, args, ctx, gates(self.store), actor)
                ok, reason = verdict(checks, override=override and actor == "user")
                if not ok:
                    raise Refused(reason, checks)
                self._last_word(cmd)
                payload = payload_for(cmd, args)
                fut = self._expect(cmd)
                if cmd in ("start_plan", "resume"):
                    mine = self.start_out = {"cmd": cmd, "at": time.time()}   # before the send: a send that fails half-way holds too
                try:
                    # The link asks _last_word again right before anything goes out: on BLE this await can wait
                    # behind another send, and Control or a write can change meanwhile.
                    route = await self.link.acommand(cmd, payload, recheck=lambda: self._last_word(cmd))
                except asyncio.CancelledError:
                    self._cancelled_send(cmd, args, actor, fut, payload=payload, checks=checks, started=started)
                    raise
                except (Refused, NoRoute, BleBusy):
                    fut.cancel()
                    if mine is not None and self.start_out is mine:
                        self.start_out = None     # refused, or no route, before anything went: no start to wait for
                    raise
                # A run-neutral command (RUN_NEUTRAL) must not look like a person taking over (the guards,
                # ops._people_cmd_at, would stop retrying a pause or dock that didn't take).
                if actor != "guard" and cmd not in RUN_NEUTRAL:
                    self.last_human_cmd_at = time.time()
                result = {"sent": True, "cmd": cmd, "payload": payload, "checks": checks, "route": route}
            except Refused as r:
                result = {"sent": False, "cmd": cmd, "refused": r.reason, "checks": r.checks,
                          "why": ([why.control_off()] if not self.enabled() else [])
                          + (why.from_checks(r.checks, override=override and actor == "user") if r.checks else
                             [] if not self.enabled() and r.reason.startswith("control is switched off") else
                             [why.reason("refused", r.reason, "", source="control")])}
            except DeliveryUncertain as exc:
                # BLE only: it may still arrive. A person's run-affecting command then counts as taken over, as if sent.
                if actor != "guard" and cmd not in RUN_NEUTRAL:
                    self.last_human_cmd_at = time.time()
                result = {"sent": False, "cmd": cmd, "error": str(exc), "uncertain": True, "route": "ble",
                          "payload": payload, "checks": checks}
            except Exception as exc:
                result = {"sent": False, "cmd": cmd, "error": str(exc), "payload": payload, "checks": checks}
        # Confirmation runs outside the lock: a Pause pressed while a start is still being confirmed goes out now.
        background = result["sent"] and wait == "background"
        if background:
            last = {"cmd": cmd, "at": started, "actor": actor, "confirmed": None, "confirm": "checking", "done": False}
            if cmd not in RUN_NEUTRAL:
                self.last = last        # else a camera-on would hide a Pause's result from the panel's toast
            result.update(confirmed=None, confirm="checking", at=started)
        elif result["sent"] and not wait:
            fut.cancel()
            result.update(confirmed=None, confirm="not waited for")
        elif result["sent"]:
            result.update(await self._confirm(cmd, fut))
            reply = result.get("reply") or {}
            result.update(state=reply.get("state"), msg=reply.get("msg") or result["confirm"])
        result["latency_ms"] = round((time.time() - started) * 1000)
        rowid = self.store.log_control(actor, result.get("route") or "none", cmd, json.dumps(args), result)
        if background:
            task = asyncio.get_running_loop().create_task(self._watch(cmd, fut, last, rowid, dict(result)))
        elif result.get("confirmed") is False and not result.get("reply"):
            task = asyncio.get_running_loop().create_task(self._watch_late(cmd, rowid, dict(result), result, {}))
        else:
            task = None
        if task is not None:
            self._tasks.add(task)                       # keep a reference until it finishes
            task.add_done_callback(self._tasks.discard)
        return result
