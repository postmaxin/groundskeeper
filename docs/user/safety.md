# Safety
<!-- order: 2 -->

The panel watches by default. It can act on the robot only through its switches, all **off** on a new install, all
in [Settings → Safety](#settings/safety).

## The switches

- **Control** lets the panel start, pause, resume, stop and send the robot home. Switching it on means typing
  ENABLE, and it is logged in Events.
- **Map writing** lets Map Studio send no-go zones, pathways, area and no-vision zone edits and pathway mow
  settings to the robot. Also typed ENABLE, also logged.
- **Assistant commands** lets a connected AI assistant ([MCP](#help/mcp)) send the same commands as Control, when
  you ask it. Control must be on too, and an assistant can never override a check.

With control and map writing off, nothing the panel does can move the robot or change its map. Guards (below)
still notify.

## What every command passes

Only five run commands exist: start a plan, pause, resume, stop, return to dock. Two more serve only the Cameras tile,
and only for a person at the panel: switching the robot's cameras on, and a keep-awake (every 4 seconds while the tile
is open, at most 15 minutes per **Open**). Both go through the Yarbo cloud only, never on your network, and neither
can switch anything off. **Manual driving is blocked for good.**
Each one is checked, in order:

1. It is one of those commands.
2. Control is on.
3. The robot is online (data under 2 minutes old) and the panel can reach it through the Yarbo cloud.
4. For a start, also: the plan exists and is for the attached head, no active error, enough battery, not already
   running, no firmware update in progress, the yard is clear on the cameras, the phone app is not driving it, the
   lawn is dry, and someone is home.
   A start part-way through the plan (**Start at** in the start confirmation) faces the same checks, plus one: the
   start point is a whole number from 0 to 99 (0 is the beginning), or the start is refused.
5. For a start or a resume: no map, settings or Wi-Fi change is being written to the robot (a Wi-Fi join can take
   a minute). Pause, stop and return to dock never wait.

Hard checks can never be overridden. A wet lawn is a soft check you can override by hand; the scheduler cannot.
**No firmware update in progress** is soft too: it fails while the robot has reported update progress between 0 and
100 % in the last 10 minutes (an update can restart the robot mid-run). The scheduler and an assistant cannot
override it.
With the snow blower attached the lawn is not checked at all, for anyone: the list shows **Lawn dry** as "not for
the snow blower". That holds only while the robot has named the snow blower as its head within the last 2 minutes
(see Guards during a run). Every other check applies to every head.
**Plan is for the attached head** is hard. Each area carries labels saying which heads it is for, set in the Yarbo app
or in [Map Studio](#help/studio); a plan with an area labelled only for other heads than the one on the robot is
refused (a mow plan with the snow blower on, or a plan mixing lawn and snow areas with either head: split it in the
app). So is any start while the head isn't known (none reported in the last 2 minutes) or while an area's labels
can't be read. A start also checks the labels with the robot: if one was changed in the app since the panel last
read the map, that start is refused and the map is read again, so the next start judges the new labels.
Where the map itself can't say (a head with no label of its own such as the Plower, or no area of the plan
labelled) the check is listed as not known and doesn't block. A sidewalk in a plan counts as the snow blower's (a
Smart Cover patrol line as the Smart Cover's, a path memory as the trimmer's), and a plan with sidewalks needs their
head attached.
Every attempt, sent or refused, is in [Events](#events) with the checks it passed or failed.

## Guards during a run

Every 5 seconds while it mows: a person or pet on a yard camera, rain starting, or everyone leaving home can pause
it, dock it, or just notify ([Settings → Run rules](#settings/rules)). With control off they only notify.

**Two people rules:** *Yard must be clear to start* (Before a run starts) only stops a start. The *person guard*
(During a run) acts on a mow that is already running. Switching one off leaves the other as it is; Run rules says
so when only one is on, and a guard's alert and notice name the rule that acted.

**Your resume wins:** when you resume (from the panel or the app) while a guard is holding the robot for a person,
that guard leaves it alone until the detection ends; it applies again the next time someone appears.

**After dark:** a plan that stopped to charge heads back out by itself as soon as the battery is full, even at
night. When that happens between sunset and sunrise at your yard (worked out from the robot's map), the panel sends
it home again (Return to dock, the default) or just notifies you. Not when you sent it out yourself, and not when
it left before sunset. On the robot, Return to dock ends the plan; the next schedule window then starts it again
in the morning, once the run rules pass. If a plan stays open instead, every try to go out before sunrise is sent
home too.
Resuming after a guard is off unless you switch it on, because resuming spins the blades.

**With the snow blower attached:** sleet and wet snow read as rain, and that is when it is needed. So the rain
guard only notifies, whatever it is set to (set to ignore, it stays silent), and stopping the run is your call.
The other guards work as they do for mowing. This is fixed, not a setting, and it applies only while the robot has
named the snow blower as its head within the last 2 minutes: any other head, no head, or no such report gets the
mowing rules. With resume after a guard pause switched on, a pause is not resumed while rain is still reported.

## Map writes

The robot must be docked and idle. Every write is read back and compared; on any mismatch everything sent is undone.

A start and a write from this panel never overlap. A start or resume waits for a write in progress to finish, and
is refused if a write ran while its checks were being read (try it again). In the
other direction, after a start or resume goes out, writes wait until the robot shows the plan running (it can take a
few seconds), or for 3 minutes if it never does. Just before a write sends its first command, the panel also asks
again that no plan is running, since reading the map first can take a while. A write refused this way says so and
sends nothing. Once a write has started it is never cut short, and putting things back after a failed write is never
held back. Starts from the Yarbo app aren't covered: the panel only knows about them once the robot reports the plan.
