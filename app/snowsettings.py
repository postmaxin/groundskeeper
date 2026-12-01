"""The snow blower's settings for an area, a pathway or a sidewalk, read only (#131).

The official app reads them with `read_area_params {id}`, `read_pathway_params {id}` and `read_sidewalk_params {id}`
and waits 15 s for the `data_feedback` answer (the command table, **[static read]** of Yarbo app 3.19.10). What each
field means and the app's names for its values are the static read of app 3.19.7 in docs/dev/map-writes.md ("Snow
blower area settings"). Replies to `read_area_params` and `read_pathway_params` were captured in #131 (a community
capture of the app on firmware 3.14.11): `data` is the record itself, with its `id`. No `read_sidewalk_params` reply
has been seen, and the pathway record has no `heavy_snow_mode` and no first and double pass split, so the record is
parsed defensively: `data` may be a dict, JSON text or wrapped once more, and a missing key shows as "—".
Nothing here writes to the robot; the panel only shows what the app shows, in the app's words, with the stored
number beside every name the panel puts on it.

Replies are matched by topic only, so the recorder serialises these reads and drops a late answer to a read that timed
out (Recorder.request_snow_params). An answer must carry the id asked for, or 0, which is the robot's way of saying
"never saved, these are the defaults": the capture in #131 is a read for id 1 answered with id 0."""
from .areasettings import SPEED_LEVELS
from .codec import decode_any

READS = {"areas": "read_area_params", "pathways": "read_pathway_params", "sidewalks": "read_sidewalk_params"}
NOUN = {"areas": "area", "pathways": "pathway", "sidewalks": "sidewalk"}

MODES = ("Quiet", "Balanced", "Power", "Turbo")
# roller_speed per Auger speed mode, Quiet to Turbo. The first pass depends on the robot's body, which the panel does
# not know, so a stored value is named only when one mode, on any of the tables that apply, is within 50 of it.
FIRST_PASS = ((1600, 1700, 1800, 1900), (1250, 1400, 1600, 1800))      # the body the app calls EssentialCore; others
SECOND_PASS = ((1300, 1600, 1800, 1900),)                               # any body
NEAR = 50                                                               # the app highlights the mode within 50
# Auger minimum height: the app's table, push-rod position -> cm (6.1 cm at 0, about 0.1 cm lower per step, 0 at 64);
# these are the points map-writes.md gives. In between is interpolated, so it is shown as "about".
HEIGHT_POINTS = ((0, 6.1), (10, 5.1), (60, 0.35), (64, 0.0))
GAPS = ((0.6, "0 cm"), (0.45, "15 cm"), (0.3, "30 cm"))                 # gap = 0.6 m less the overlap

PASS_KEYS = ("roller_speed", "pitch_0_angle", "pitch_45_angle", "land_push_pod_place", "plan_speed", "heavy_snow_mode",
             "chute_0_angle", "chute_180_angle", "obs_avoid")
AREA_KEYS = ("gap", "clean_times")


class SnowReadError(Exception):
    """The robot's answer can't be shown: refused, empty, or for another feature."""


def record_of(reply: dict, fid: int) -> dict:
    """The settings record from a data_feedback reply, or SnowReadError with a plain reason."""
    if not isinstance(reply, dict):
        raise SnowReadError("the robot sent no answer")
    if reply.get("state") != 0:
        msg = reply.get("msg")
        raise SnowReadError(f"the robot refused the read (state {reply.get('state')}{f': {msg}' if msg else ''})")
    data = decode_any(reply.get("data"))
    if isinstance(data, dict) and isinstance(data.get("data"), (dict, str)) and "id" not in data:
        data = decode_any(data["data"])                                  # a wrapped record, as some reads answer
    if not isinstance(data, dict):
        raise SnowReadError("the robot's answer has no settings record")
    rid = data.get("id")
    if rid is None:
        raise SnowReadError("the answer carries no id, so it can't be told from another feature's; try again")
    if rid != fid and rid != 0:
        raise SnowReadError(f"the answer was for id {rid}, not {fid}; try again")
    return data


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _tidy(v) -> str:
    return f"{v:g}" if isinstance(v, float) else str(v)


def mode_name(v, tables) -> str | None:
    """The Auger speed mode for a stored roller_speed: named when one mode, on any of the tables that apply, is within
    50 of it (none, or two different modes, give no name)."""
    if not _num(v):
        return None
    names = {MODES[i] for t in tables for i, x in enumerate(t) if abs(v - x) <= NEAR}
    return names.pop() if len(names) == 1 else None


def height_cm(v) -> float | None:
    if not _num(v) or not HEIGHT_POINTS[0][0] <= v <= HEIGHT_POINTS[-1][0]:
        return None
    for (x0, y0), (x1, y1) in zip(HEIGHT_POINTS, HEIGHT_POINTS[1:]):
        if x0 <= v <= x1:
            return round(y0 + (y1 - y0) * (v - x0) / (x1 - x0), 2)
    return None


def _speed(v) -> str:
    name = next((n for x, n in SPEED_LEVELS if _num(v) and abs(v - x) < 1e-6), None)
    return f"{_tidy(v)} m/s · {name}" if name else f"{_tidy(v)} m/s"


def _shown(key: str, v, tables) -> str:
    """The value as the row shows it: the stored number first, then the app's name or the app's formula."""
    if v is None:
        return "—"
    if key == "roller_speed":
        name = mode_name(v, tables)
        return f"{_tidy(v)} · {name}" if name else _tidy(v)
    if key == "land_push_pod_place":
        cm = height_cm(v)
        return f"{_tidy(v)} (about {cm:g} cm)" if cm is not None else _tidy(v)
    if key == "plan_speed":
        return _speed(v) if _num(v) else _tidy(v)
    if key == "heavy_snow_mode":
        return ("Heavy snow (over 2 in)" if v else "Thin snow (under 2 in)") if v in (0, 1) else _tidy(v)
    if key in ("obs_avoid", "route_offset_enable"):
        return ("on" if v else "off") if v in (0, 1) else _tidy(v)
    if key == "gap":
        overlap = next((o for g, o in GAPS if _num(v) and abs(v - g) < 1e-6), None)
        return overlap or f"gap {_tidy(v)} m"
    if key == "clean_times":
        return {1: "off", 2: "on"}.get(v, _tidy(v)) if _num(v) else _tidy(v)
    if isinstance(v, (dict, list)):
        return "…" if v else "—"
    return _tidy(v)


LABELS = {
    "roller_speed": ("Auger speed mode", "Quiet, Balanced, Power or Turbo. The numbers behind them differ by robot "
                                         "body, which the panel doesn't know, so a mode is named when one mode, on any "
                                         "body's table, is within 50 of the stored value."),
    "pitch_0_angle": ("Deflector angle: upper", "The upper end of the deflector slider (the app's furthest throw)."),
    "pitch_45_angle": ("Deflector angle: lower", "The lower end of the deflector slider."),
    "land_push_pod_place": ("Auger minimum height", "A push-rod position, 10 to 64: a larger number is a lower auger. "
                                                    "The height is the app's table, interpolated."),
    "plan_speed": ("Moving speed", "The app's five levels, Slowest 0.3 to Fastest 0.7 m/s."),
    "heavy_snow_mode": ("Cleaning mode", "Thin snow (under 2 in) or Heavy snow (over 2 in)."),
    "chute_0_angle": ("Chute angle 0", "Not shown by the app's settings page; it sends it back as read (probably "
                                       "degrees)."),
    "chute_180_angle": ("Chute angle 180", "Not shown by the app's settings page; it sends it back as read (probably "
                                           "degrees)."),
    "obs_avoid": ("Obstacle avoidance", "Not shown by the app's settings page; it sends it back when the robot has "
                                        "it."),
    "gap": ("Overlap", "The app's three overlaps: the robot stores 0.6 m less the overlap."),
    "clean_times": ("Work twice", "A second pass over it, with its own settings."),
    "route_offset_enable": ("Offset", "The second pass shifted by half the line spacing."),
}
IN_APP_PASS = ("roller_speed", "pitch_0_angle", "pitch_45_angle", "land_push_pod_place", "plan_speed",
               "heavy_snow_mode")
EXTRA_PASS = ("chute_0_angle", "chute_180_angle", "obs_avoid")
KNOWN_TOP = {"id", "gap", "clean_times", "route_offset_enable", "first_clean_params", "double_clean_params"}


def _deflector(v) -> str:
    """The app's degrees for a stored deflector value, as a formula: the robot's body (which formula) isn't known."""
    if not _num(v):
        return "The app shows 71 minus the stored value in degrees (50 minus it on the body it calls Snow24)."
    return (f"The app shows 71 − {_tidy(v)} = {_tidy(71 - v)}° "
            f"(50 − {_tidy(v)} = {_tidy(50 - v)}° on the body it calls Snow24).")


def _row(key: str, section: str, value, tables=(), path: str | None = None) -> dict:
    label, help_ = LABELS.get(key, (key, "The robot's own value; the panel doesn't know what it does."))
    if key in ("pitch_0_angle", "pitch_45_angle"):
        help_ = f"{help_} {_deflector(value)}"
    return {"key": path or key, "section": section, "label": label, "value": value, "shown": _shown(key, value, tables),
            "help": help_}


def fields(record: dict, kind: str = "areas") -> list[dict]:
    """The rows to show, in the app's order: First pass, Second pass (only with Work twice on), the whole feature's
    (Area, Pathway or Sidewalk), then the robot's other values under "Not in the app" (shown with Fine control)."""
    rec = record if isinstance(record, dict) else {}
    first = decode_any(rec.get("first_clean_params"))
    second = decode_any(rec.get("double_clean_params"))
    first = first if isinstance(first, dict) else {}
    second = second if isinstance(second, dict) else {}
    twice = rec.get("clean_times") == 2
    out = [_row(k, "First pass", first.get(k), FIRST_PASS, f"first_clean_params.{k}") for k in IN_APP_PASS]
    if twice:
        out += [_row(k, "Second pass", second.get(k), SECOND_PASS, f"double_clean_params.{k}") for k in IN_APP_PASS]
        out.append(_row("route_offset_enable", "Second pass", rec.get("route_offset_enable")))
    whole = NOUN.get(kind, "area").capitalize()
    out += [_row(k, whole, rec.get(k)) for k in AREA_KEYS]
    extra = [_row(k, "Not in the app", first.get(k), path=f"first_clean_params.{k}") for k in EXTRA_PASS if k in first]
    extra += [{**_row(k, "Not in the app", second.get(k), path=f"double_clean_params.{k}"),
               "label": f"{LABELS[k][0]} (second pass)"} for k in EXTRA_PASS if k in second]
    if not twice and "route_offset_enable" in rec:
        extra.append(_row("route_offset_enable", "Not in the app", rec.get("route_offset_enable")))
    for name, part in (("first_clean_params", first), ("double_clean_params", second)):
        extra += [_row(k, "Not in the app", v, path=f"{name}.{k}") for k, v in sorted(part.items())
                  if k not in PASS_KEYS]
    extra += [_row(k, "Not in the app", v) for k, v in sorted(rec.items()) if k not in KNOWN_TOP]
    return out + extra


def view(kind: str, fid: int, name: str, record: dict) -> dict:
    """The route's answer: the raw record, the rows, and whether these are the robot's defaults (id 0)."""
    return {"kind": kind, "id": fid, "name": name, "record": record, "fields": fields(record, kind),
            "defaults": record.get("id") == 0, "twice": record.get("clean_times") == 2}
