# Live
<!-- order: 10 -->

The robot now: where it is, what it is doing, and the last 24 hours of its track.

**Map / Camera** (beside the title) switches the layout; this browser remembers the choice. **Camera** puts the
follow-cam where the map was, with the camera chips top left, the yard check top right and the robot's state along
the foot; the map becomes a small card in the panel (the map's legend and imagery line are left out there). While a
run is going (or the robot's state is not known), the panel then starts with the emergency buttons:
a big red **Pause** (it turns into **Resume** while the plan is paused), with **Stop** and **Return to dock** under
it, and the small map right under them. Each needs two taps: the first arms it for 4 seconds (it turns amber and says "Tap again"), the second sends. They go through the same checks as the
Control card and need control on. Once a button is armed, keyboard focus leaves it, so a stray Space or Enter cannot
send it, and a second tap within 0.6 s of the first is ignored as a bounce, a held key or a double-click.
Keyboard focus otherwise stays on the control you used when Live refreshes.
Drawing camera coverage and aligning the imagery switch back to the big map while
they last. When no camera's coverage holds the robot (it has driven out of every camera's view, or no position yet),
the big slot shows the map again and the camera comes back when the robot drives into view; both changes wait 10 s so
one stray position does not flip the picture. Pinning a camera with its chip keeps the camera up regardless.

Docked or idle there are no emergency buttons in either layout: none of them would do anything, and the Control card
has Start (and, for a robot stopped out in the yard, Return to dock).

On a phone, in either layout, while a run is going the emergency buttons are pinned to the foot of the screen in one
row (**Pause** or **Resume**, **Stop**, **Dock**), just above the page bar, so they stay one tap away wherever you
have scrolled; the Control card then has nothing left to show and steps aside. Docked or
idle there is no bar. At rest there is no status card either: the robot's state and battery are in the top bar and
the Control card's header. It stays while charging has something to say (a charging problem or a no-charging
period) or a firmware update is under way. **Lawn conditions** folds to one line on a phone (the state and what it
means); tap it for the rules and readings.

The bar at the top of every page: problems first, tinted in their colour (a robot error, a guard, a run waiting
for you). Then the switches, **Control** (and **Map writing** in Map Studio): click to switch one off; switching it
on asks you to type ENABLE. Then the lawn. At the right, the connections in one pill (Cloud, Broker, RTK; on a
narrower screen just the word and its dot, with the detail when you hover) and, at the far right, the robot: its
state and battery. Each part opens where you can act on it (battery and RTK → Health, lawn → Lawn conditions, cloud
and broker → Settings → Robot). On a phone or a tablet the connections have a row of their own; while every one is fine they
shrink to a single **Links ok** chip beside the theme button (it opens Settings → Robot), and as soon as one is not,
they are all spelled out again, and the ones that aren't fine say why. A grey RTK on the dock counts as fine: no fix there is normal.

In the **Camera** layout the small map always shows the whole yard: it refits whenever its card changes size and
cannot be panned or zoomed. **Map layout** gives the full map.

Map colours: areas take the colour of the heads they are for (their labels in the Yarbo app or Map Studio): lawn
mower green, snow blower ice blue, blower amber, Smart Cover violet; an area for two heads has the second dashed over
the first, and one with no heads set a dashed white line. Live fades the areas that aren't for the head on the robot
(Map Studio shows them all alike). No-go zones red hatched, no-vision zones blue dashed, the electric fence yellow,
pathways grey roads. A snow-throw direction line, drawn along an area's, pathway's or sidewalk's edge in the Yarbo
app, is an ice-blue line with small arrowheads pointing the way it was drawn (the legend's **Snow throw**, shown when
the map has one; Map Studio draws it the same way). The track: green RTK fixed, amber float, red-orange single point.
Gaps and off-plan stretches are pink, edge passes violet.

- **Map:** the robot (sky blue and pulsing while it works, amber when held mid-plan, with an arrowhead pointing
  where it is heading), its areas, no-go zones, pathways and today's track. **Colour** switches the track between RTK fix quality and edge passes; the legend at
  the foot of the map explains the colours.
- **Map tools** (top right): layers (imagery, zones, labels, track, cameras), Problem areas, Signal, 3D and
  Fit yard. On a phone the row keeps Imagery, Zones and Track; the rest are under **More** (tap outside it or press
  Esc to close it). **Align**, next to the imagery credit just above the legend, lines the aerial photo up with the
  robot's map (also in [Settings → Map imagery](#settings/imagery)).
- **3D:** tilts the map and raises the ground: the robot's own heights over the lawns (they sharpen with every mow),
  public lidar elevation (USGS 3DEP) around them. The **Height** menu next to it (1× to 3×) draws it taller so small slopes show. Right-drag, or two fingers on
  a phone, turns and tilts; the compass resets north. The same view works in Runs, for replay. In 3D the robot is a
  small 3D model of a Yarbo with the Lawn Mower Pro: it faces where it is heading, leans with its own tilt, stands on
  a soft shadow and glides between updates instead of jumping. The mower in front follows the drawn ground under it
  (the panel works that out from the ground; the robot does not report it), and the beacon on top shows the status
  colour. With the Snow Blower attached the model carries that instead (in a replay, the head the run was driven
  with); its chute is drawn in one place and does not turn with the real one.
  A single stray position is ignored; a real jump (the
  robot carried, or back after a long gap) is taken once the next update agrees. In a replay it drives the run. **Follow** (in 3D) puts the camera behind the robot and a little to one
  side and keeps it there as the robot turns; right-drag moves the camera round it, and a drag or Fit yard lets go.
- **Signal:** HaLow strength, RTK fixed share or satellites across the yard (30 days of runs, 2 m cells), or
  **Wi-Fi (survey)**: one network's signal in 4 m cells, picked from the networks the robot heard. Wi-Fi needs the
  survey on in [Settings → Robot](#settings/robot).
- **Problem areas:** a weak-positioning spot also says when HaLow was weak there (−77 dBm or lower) or corrections
  came late. A good link there points at the sky view instead: trees, walls, the house.
- **Cameras:** the robot's own cameras (front, left, right, back), not the yard cameras of the follow-cam. The tile
  is there only when [Settings → Robot → Robot video](#settings/robot) is on. **Open**
  switches the robot's cameras on (needs Control on) and shows one camera at a time: pick Front, Left, Right or
  Back (each pick switches the cameras on again: the robot stops its video when the last viewer leaves a camera).
  The state beside the title is *Connecting*, *Waiting for the robot*, *Live* or an error with **Try again**.
  An error says which step failed and a short reason, such as "Joining failed: OperationError".
  - The tile works with the panel opened over plain http at its LAN address (`http://<server>:8425`) as well as
    over https: it only watches, so it never asks for the browser's camera or microphone, which browsers allow
    only on https or localhost. Over plain http the panel hands the browser the stream's token and key
    unencrypted, as it does everything else, so anyone on the same network can read them: use https on a network
    you do not trust.
  - **Control is off** (hover the note for this): the panel cannot switch the cameras on, so it plays only if they
    are already on, for example from the Yarbo app. Switch Control on, then **Close** and **Open** the tile again:
    an open tile does not send the camera switch again when Control comes on.
  - **Asleep, or cameras off** (and **Cameras off, or asleep** when the video stops): the robot may be asleep or its
    cameras off. Open the Yarbo app, or switch Control on, then **Close** and **Open** the tile again.
  - The video comes from Agora's network to your browser and plays only while the tile is open: **Close**, another
    page, a hidden tab or a closed page stop it. The panel never switches the cameras off, because that would cut the
    Yarbo app's view too; the robot does that itself.
  - The panel asks Agora's SDK not to send usage statistics or upload logs, and switches off its remote
    configuration (which could turn those back on). A network check while video played saw the browser talk only
    to Agora's gateway, edge and media servers. Agora's servers see the panel's address (the `Origin` and
    `Referer` of the SDK's requests) and your browser's address. The SDK also keeps a few items of its own in this
    browser's storage; the panel clears them when the SDK has loaded and when the tile leaves the channel.
  - While the tile is open your browser also asks the panel for a **keep-awake** every 4 seconds, the same
    `set_working_state` the Yarbo app sends while it is open: the robot publishes video only while someone does.
    Each request makes the panel send one, only for a signed-in person, only with Robot video and Control on, so
    closing the tile (or the tab) stops it (a beat already on its way can still arrive just after Close).
  - One press of **Open** keeps the robot awake for at most **15 minutes**. Then, or if the robot goes offline, the
    tile stops and says "Stopped. Open to watch again." Picking a camera or **Try again** counts as a press too.
  - The Events list notes who opened a camera (*robot video: front camera opened by …*), at most once per person per
    camera per 10 minutes. With the password the panel can't tell people apart, so it says "someone signed in with the
    password"; with OIDC it names the account. It never holds the stream's token, key or address.
  - The Events list notes when the keep-awake starts and stops, not each beat. The Yarbo app switches the cameras off
    when it goes to the background, so opening the app and then leaving it stops the panel's video until you
    **Close** and **Open** the tile again.
  - The video library needs `*.agora.io` and `*.sd-rtn.com` allowed in ad blockers and privacy extensions; if one
    blocks them, the tile shows an error.
  - The stream's secret is longer than Agora's Web SDK can wrap, so the panel writes it into the SDK's join
    message and access-point request itself, on the SDK's own connections to Agora only, unwrapped inside TLS to
    Agora, whose servers decrypt the stream for your browser anyway. A stopgap until Agora fixes their SDK
    (AgoraIO/agora-rtc-web#15).
  - Under the video, one line shows what this browser is receiving, refreshed every 2 seconds, for example
    `640×480 · 15 fps · 1.2 Mbps · 2% loss · RTT 180 ms`. It is read from the video library's own counters in your
    browser and sent nowhere. **weak link** means 5% or more of the packets were lost, the picture froze for 10% of
    the time, or the library rates the robot's upload poor: look at the robot's signal (HaLow, 4G) first. **slow to
    draw** means frames arrive but this browser shows far fewer: try another tab or device.
  - The demo shows a placeholder, "No cameras in the demo", with a made-up example line.
  - It has played the back camera during a run while the Yarbo app was also open. **Known limitations**, from one
    robot so far:
    - Waking a docked, sleeping robot is not shown to work: with the Yarbo app closed, no video arrived within about
      35 seconds. Opening the Yarbo app once, or a running plan, may be needed first.
    - Only the back camera has been seen. The front camera may depend on the head (mower, snow blower, leaf blower);
      left and right are untried.
    - The Yarbo app going to the background switches the cameras off; **Close** and **Open** the tile again.
    - Ad blockers must allow `*.agora.io` and `*.sd-rtn.com`.
    - The secret swap is a stopgap: Agora Web SDK 4.24.9 can wrap at most 62 bytes and the robot's secret is 64
      ([AgoraIO/agora-rtc-web#15](https://github.com/AgoraIO/agora-rtc-web/issues/15)).
    - Not yet looked at on a phone.
    - Tried with one robot and one viewer at a time.
- **Control card:** shows only what the robot can do now. Docked or idle: the plan, its areas, **Start** and the start
  checks. During a run: the plan's progress, **Pause** (or **Resume** while it is paused, then the main button) and
  **Return to dock**, and **Stop** on a row of its own. A button the state rules out is left out, not greyed; when the
  robot's state is not known, every button shows and the checks decide. Where the emergency buttons are on screen (the
  Camera layout, a phone during a run), the card leaves its run buttons out. The plan list holds only the plans that can
  run with the head on the robot, named with the heads their areas are labelled for in the Yarbo app or in [Map
  Studio](#help/studio) (a mow plan isn't offered with the snow blower on, nor a plan mixing heads). A plan whose
  areas have no labels stays listed.
  When no plan fits the head, the card says so. Schedule lists every plan with its heads. The start confirmation
  has **Start at**, to start the plan part-way through and finish a mow that was stopped: **The beginning** (the
  default, 0 %) or **Part-way**, which opens a box for the percentage, a whole number from 1 to 99. When the newest run
  was this plan and ended early, the box is filled in with how far it got. That figure is the robot's own last progress
  reading (area done of the plan's area, read once a minute), rounded down. Whether the robot measures a start point the
  same way has not been checked on a robot yet, so type a little less for more overlap. It is not offered after a run
  this panel started part-way, or one the panel stopped watching before it ended. Typing a start point runs the checks
  again for it, and it holds for that one start: the next confirmation is back at the beginning. Scheduled starts always
  begin at the beginning. Only a stopped or ended plan needs this: a paused one has **Resume**. The checks show as one
  line: a green dot and "All *n* start checks pass" (a start point adds one; a check you switched off is still listed
  and says so), or how many pass, with each one that fails spelled out under it with its reason (a soft one says you can
  start anyway). **Show all** opens the full list. Needs control switched on ([Safety](#help/safety)).
- **Ready to start:** runs every check a start would face and sends nothing. When a start would be refused it says
  why and what fixes it ("Can't start: the lawn is not dry"), with every check one click further.
- **Why it stopped:** when the robot paused itself (bumper, emergency stop, rain, a fault) or the last run ended
  before its plan finished, a card says why and what to do.
- **Pending start:** when a schedule window is ready, confirm or dismiss it here.
- **Follow-cam:** live video (5 frames a second) from the Frigate camera whose coverage contains the robot. It
  plays only while Live is on screen; if the video fails it shows a still every 3 seconds and tries again. "Camera
  layout" under it switches to the camera-first layout.
- **Lawn:** Dry, Damp or Wet, and when it should be dry.
