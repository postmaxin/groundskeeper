# Map Studio
<!-- order: 30 -->

The robot's map: look at it, compare versions, and edit it in a draft before anything is sent.

## Tabs

- **Yard:** your draft on top once you have edited something (the changes, the checks, and Send), then the selected
  shape with its tools, and every shape in one list. The pencil or F2 renames in place.
- **Plans:** the robot's plans and their areas. **New plan** or **Edit** sets a name and the areas, in mowing order;
  each area shows the heads it is for. When the robot's map has sidewalks for the snow blower they are listed too
  (patrol lines and path memory are planned in the app; one already in a plan is listed so it can be taken out). A
  plan with a sidewalk is a snow plan: after each change the panel checks the plan the way a send would and, if it
  would be refused (an area that isn't for the snow blower beside a sidewalk, a name already used), says why under
  the list and keeps Send off. An area with no heads set is allowed; the start check decides then. **Send to robot…** asks first, then sends the plan (map writing has to be
  on and the robot idle); the panel reads the plans back to check, and puts a changed plan back if it doesn't match.
  **Delete…** in the editor removes a plan (it asks first, and again if a schedule window starts it). **Preview** asks the robot
  for the plan's route, area by area in order, and draws it on the map as a grey line (sky blue dot at the start,
  amber at the end) with the time it expects; driving between areas is not included.
- **History:** this panel's map versions and the robot's own backups. Compare any of them with the map now, or
  start a draft from one. **Save now** makes a robot backup (it asks first: it takes one of the robot's backup slots);
  the pencil renames one.
- **More:** import and export (GeoJSON, KML, raw JSON), captured writes, and **Record an app edit**.

## Editing

Click a shape and its corners are editable: drag a corner, drag an orange midpoint to add one, right-click to remove
one. Delete removes the shape, Ctrl+Z undoes, Esc deselects. The bar under the map tools adds areas, no-go zones,
no-vision zones and pathways, as points, circles or rectangles. Shift snaps to 15° steps; Alt places freely.

**Moving a group of corners a little at a time:** with a shape selected, Shift-drag a box over the corners to move
(Ctrl+Shift-drag adds more, Shift-click one corner to add or drop it). The picked corners turn blue and a panel opens:
its arrows, or the arrow keys, move them north, south, east or west by the step you set (1, 2, 5, 10 or 25 cm, or
type any value from 0.5 to 100 cm; the step is remembered). The panel shows how far they have moved since you picked
them. Moves in quick succession are saved as one draft edit, so one Ctrl+Z takes back a burst. Esc or Done drops the
picks; Pick all corners nudges the whole shape.

**Tidy** (Clean up, Straighten, Round, Smooth, Square) previews each change as a dashed outline first. A no-go zone
only grows and an area only shrinks.

## Sending

Map writing must be on ([Safety](#help/safety)) and the robot docked and idle. No-go zones, pathways and dead ends can be
added, changed and deleted; areas can be reshaped, renamed and given their heads in place (the toggles under the
selected area: lawn mower, snow blower, blower, Smart Cover, at least one); no-vision zones can be added, deleted,
switched on or off, reshaped and renamed (adding one asks first: the robot ignores its cameras inside it). Adding or
deleting areas stays in the Yarbo app, and so does a no-vision zone's obstacle bypass (shown with the app's names
for it). Every write is read back; a mismatch
undoes everything sent.

A pathway's **Mow settings** (select it) are read from the robot and saved to it once you confirm: speed, obstacle
sensing, trimmer, **blades on**, and the **transit path offset** with its range and step, shown in inches like an
area's.

Settings come per head: the robot keeps each head's settings apart. A selected area shows those of the heads it is
for, and only those; a pathway, which any head can use, shows them all. With more than one there is a tab each,
**Mow**, **Blow** and **Snow** (and **Smart Cover**), opening on the head on the robot. A lawn mower area (or one with
no heads set) has its **Mow settings**; a snow blower area has **Snow settings** only. A sidewalk the snow blower
clears has its Snow settings too (a patrol line or path memory has none). Use the tabs with a click, or with the
Left and Right arrow keys once one has focus. Blow and Smart Cover say they are set in the Yarbo app.

**Snow settings** are read from the robot when the tab opens (**Refresh** reads them again) and are read only:
change them in the Yarbo app. Each row shows the number the robot stores and, where the panel can tell, the
app's name for it. The app's words come from a reading of its code, and the robot's answer has been seen only in an
older recording of the app (#131), so a value the panel can't place shows as the bare number, and a missing one
as "—".

- **First pass** (and **Second pass** when Work twice is on, with its **Offset**, the second pass shifted by half
  the line spacing):
  - **Auger speed mode**: Quiet, Balanced, Power or Turbo. The numbers behind the modes depend on the robot's body,
    which the panel doesn't know, so it names a mode when one mode, on any body's table, is within 50 of the stored
    number (1700 is Balanced on the one body that has it; 1600 is Quiet on one body and Power on another, so it stays
    a number).
  - **Deflector angle: upper / lower**: the two ends of the app's deflector slider, as stored. The app shows 71 minus
    the number in degrees (50 minus it on the body it calls Snow24), so 42 is 29° or 8°; the row's tooltip works it
    out for the stored number.
  - **Auger minimum height**: a push-rod position, 10 to 64; a larger number is a lower auger (10 is about 5.1 cm,
    64 is 0).
  - **Moving speed**: Slowest 0.3 to Fastest 0.7 m/s.
  - **Cleaning mode**: Thin snow (under 2 in) or Heavy snow (over 2 in).
- **Area** (or **Pathway**, **Sidewalk**): **Overlap** (0, 15 or 30 cm; the robot stores 0.6 m less the overlap) and
  **Work twice**.
- **Not in the app**, with **Fine control** on: the chute angles, the obstacle switch and every other value in the
  robot's record, as stored.

The draft is shared by every open window. An edit from a window that is out of date is refused and that window
reloads.

## Dead ends

A dead end is a route the robot drives out along and back the same way (to a shed, a side gate). **+ Dead end** draws
one: start inside an area and click outwards. Select one on the robot for its settings: speed, blades on, trimmer
(read back and checked, like a pathway's). Reshaping or renaming sends a new one and deletes the old, and its settings
go with it.
