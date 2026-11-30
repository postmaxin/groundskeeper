# UI design: navigation, colours, charts and components

The rules behind the panel's navigation, top bar, palette, charts and the parts every page is built from. The palette
lives as tokens on `:root` in `web/style.css`; the JavaScript reads the same CSS variables, so the map, legends, chips
and charts never hard-code a colour. Type, spacing, radius and voice are in `brand/GUIDELINES.md`; the token values
in `brand/tokens.json`, which `tests/test_guards.py` keeps equal to `style.css` in both themes.

Older code doesn't follow every rule below yet. Don't copy a departure; bring code you touch in line.

## Navigation

Six items: **Live · Runs · Map Studio · Schedule · Robot · Settings**.

- **Robot** holds Health, Maintenance and Events as tabs. Health and Maintenance are both "the robot itself" (its
  condition now and its upkeep), visited rarely and never together with Live. Events is the log of everything, read
  after something happened, usually from a link (an alert, a refused command, a run).
- **Help** is not a nav item: a **?** beside every page title opens that page's help, and a Help link sits at the
  foot of the side nav (and in the phone menu's overflow).
- Old addresses keep working: `#insights` opens Runs and `#data` Settings → Raw data (`MOVED` in `web/app.js`).
  `#health`, `#maintenance` and `#events` are the Robot tabs' own addresses.
- Fewer items matter most on a phone, where a long nav row scrolls sideways and hides its last items.

## Top bar

- **Problems first**, tinted in their colour: a robot error, a charging problem, the robot not moving or waiting
  for an RTK fix, no data, a guard, a run waiting for the user.
- **Switches, not status chips:** Control (and Map writing while Map Studio is open) are buttons. Off → on asks the
  user to type ENABLE, the same confirmation as Settings → Safety; on → off is one click.
- **Status chips are links** to where the user can act: Cloud and broker → Settings → Robot; battery and RTK →
  Health; lawn → Settings → Lawn conditions.
- Nothing is repeated elsewhere on the page (the robot card does not repeat the Control state).

## Colours

The rule: **three families that never share a hue**. Status colours mean good or bad; map-shape colours name a kind
of feature; track and analysis colours describe a measurement. Neutral data is drawn in neutral colours.

| Family | Token | Colour (dark theme) | Used for |
|---|---|---|---|
| Status | `--ok` | green `#8BD49A` | ok, on, RTK fixed |
| | `--warn` | amber `#F0B955` | caution, held, RTK float |
| | `--bad` | coral `#F08A6E` | error, refused, not moving |
| | `--info` | sky `#79B8F0` | robot working, information |
| Map shapes | `--area` | white `#E8EEEA`, dashed | an area with no head set (others take their head's colour) |
| | `--nogo` | red `#E5484D`, hatched fill | no-go zones |
| | `--novis` | sky `#79B8F0`, dashed | no-vision zones |
| | `--fence` | yellow `#E8D44D` | electric fence |
| | `--road` | grey `#69736E` road | pathways |
| | `--sidewalk`, `--route` | pale grey | sidewalks; a planned route (Map Studio) |
| Heads | `--head-mower`, `-snow`, `-blower`, `-cover`, each `-fill` | green, ice blue, amber, violet | areas by head |
| Robot | `--robot` / `--robot-held` / `--robot-error` | sky / amber / coral | the marker: working, held, error |
| On the map | `--onmap`, `--nogo-label`, `--cam-label`, `--camera`, `--map-ink` | white … dark | labels, handles |
| Track | `--trk-fixed` / `--trk-float` | green / amber | RTK fixed / float |
| | `--trk-single` | red-orange `#F2784B` | single-point track (weak, not an error) |
| Analysis | `--gap` | pink `#FF5FA2`, dashed | gaps |
| | `--offplan` | pink `#FF5FA2` | off-plan stretches (both mean "missed the plan") |
| | `--edge` | violet `#B79CF0` | edge passes |
| Data | `--series-1..4` | sky, slate `#9AA7B4`, violet, teal `#4FD1C5` | neutral chart series |

Problems these rules prevent, all seen in an earlier palette:

1. **Two views disagreeing** on what a colour means (no-go amber on one map and coral on another).
2. **One colour meaning a shape and a measurement on the same map** (a mowing area and an RTK-fixed track both green,
   so the coverage swath merged with the area outline).
3. **The error colour on weak-but-normal data** (a single-point track drawn in the error colour reads as a fault).
4. **Status colours on neutral data** (one blade motor in amber, the other in coral, read as "bad").

The robot marker is sky blue with a pulsing ring while it works and amber when held mid-plan. The Problem areas
overlay keeps its own five colours (`--prob-*`), because it is shown on its own. The 3D map's robot model has its own
`--robot-body`, `-frame`, `-track`, `-trim`, `-stop` and `-light`, used nowhere else.

**Selection and edits are states, not shapes.** Hover, selection, a shape being drawn, and a draft's added or removed
parts must not reuse a shape's, the robot's or a status colour: a selected no-vision zone has to look different from
an unselected one. Give them their own tokens when that code is next changed (Map Studio still draws selection in
sky, the no-vision and robot colour).

**Live and Map Studio draw a shape the same way**, swatches and legends included: the `.sw` classes are the legend
for every map.

**Light theme:** follows from the tokens (`prefers-color-scheme`, plus a switch in Settings → This panel and a
sun/moon button), with darker variants of the same hues for contrast on white. Text contrast on the dark background
is about 8:1 (muted `#A3B1AA` on `#0E1311`). Low-opacity fills (10–18 %) are hard to see on bright roofs and
concrete in aerial photos; shapes rely on outlines and hatching, not fill alone.

## Charts

One chart component draws everything on Health, Runs and Lawn conditions:

- a y-axis with min, mid and max ticks, and a time axis;
- a hover (or touch) readout of value and time, with a crosshair;
- neutral series in the data colours; status colours only where the value itself is good or bad;
- no two series with different units on one axis;
- long tables (such as firmware history) folded behind a fold that gives the count ("History (5)") so they do not
  push the useful cards down;
- one set of time ranges, **24 h · 7 days · 30 days** (a `.seg`), wherever a chart can change its range;
- no data in the range says so in the chart's place ("No samples in the last 24 h"); a failed request is the error
  state (States), never an empty axis or "collecting".

## Components

Build from these; a one-off button, card or dialog is a bug. Sizes are the CSS's; on a phone (≤ 700 px) every
target is at least 32 px tall. Type, spacing and radius come from the scale variables (`brand/GUIDELINES.md` →
Space, radius, borders); a small layout tweak uses a utility class (`web/AGENTS.md`), not `style:`.

| Part | Class or helper | Use |
|---|---|---|
| Button | `btn(label, onclick, cls, extra)`, `.btn` (40 px) | any action; `.slim` (32 px) inside lists and rows |
| Primary | `.btn.pri` (`ok` fill) | the one action a card or dialog is for; at most one per group, placed first |
| Danger | `.btn.danger` (`bad` fill) | Pause in the emergency card; a destructive confirm |
| Stop | `.btn.stopbtn` (`bad` outline) | Stop, beside Pause |
| Big | `.btn.huge` (76 px) | the emergency card only |
| Text action | `.linkbtn` | an action inside a sentence ("check again") |
| Choice of a few | `.seg` (buttons with `.on` and `aria-pressed`) | one-of-n views and ranges |
| Map tool | `.tool` in `.maptools` | map overlays; less used ones go behind More on a phone |
| Page tab | `.subtab` (`aria-current`) | Robot's Health · Maintenance · Events, Live's Map · Camera |
| Icon button | `.ibtn` + `aria-label` | an action with an outline icon and no word |
| On/off | `.switch` (`switchCtl`) | a setting; the master switches (Control, Map writing) are the typed ENABLE below |
| Chip | `.chip`, `.chipgroup` | top-bar status, each a link to where you act |
| Badge | `.badge` | a short tag on a row (free, key, sharp) |
| Card | `.card`, `cardHead(title, ...aside)` | every block of content; its header row is `cardHead`, not hand-built |
| State | `stateLine(kind, text, retry)` | a card's loading, empty or error line (States below) |
| Server call | `sendJSON`, `getJSON`, `putJSON`, `postJSON` | every request; a refusal throws the reason |
| Stat | `.stat` | a value with its name, in a grid |
| Attention | `.card.attention` | a card that needs the user now (a run waiting to start) |
| Message | `toast()` | the result of an action; the only floating element |
| Dialog | `confirmDialog()`, or `openDialog()` for a big one | a question or short form; Esc closes |
| Settings row | `srow(name, help, control)` | every setting |
| Help | `.tip` (ⓘ) | one sentence; a tap shows it in the toast on a touch screen |

- **Disabled** buttons say why in a line next to them, not only in `title` (a disabled button gets no tap or hover).
- **Selected or on** is shown by the class and by the matching ARIA state (`aria-pressed`, `aria-current` or
  `aria-selected`), never by colour alone.
- **Icons** are outline SVG on the 24 grid (`brand/GUIDELINES.md` → Iconography). Text glyphs (▶ ■ ▾ ✓) are a
  departure; replace them when the control is touched.

## Confirming

- **Moving the robot or writing its map never happens on one click.** The emergency card's Pause, Resume, Stop and
  Return to dock, and a scheduled run's Start it, are two taps on the same button (`.armed`, 4 s); the Control card's
  commands open a confirm dialog with the checks. Sending a draft, saving a shape's settings or undoing that save,
  restoring or saving a backup, and saving or deleting a plan confirm with `confirmDialog`. The server's checks decide
  either way; the JS shows the reason it returns.
- **Switching Control or Map writing on** asks for the typed word ENABLE in one dialog used everywhere,
  `askEnable(name, what)`. A wrong word says so and keeps the dialog open. Switching off is one click.
- **Destructive panel actions** (delete a backup, revoke a token, forget a network) confirm in the dialog with a
  `.btn.danger` (`confirmDialog({ danger: true })`; every question starts focus on Cancel, so Enter alone never
  confirms), not the browser's `confirm()`. The title asks the question; one sentence under it says what goes and whether it can be
  undone; a list says what a send or a restore will do.
- Nothing else confirms. A change that can be undone in one step is not asked about.

## States

Every card that loads something has four states, worded the same way everywhere, drawn with `stateLine()`:

- **Loading:** the card's frame with "Loading…" in `muted`. No spinners.
- **Empty:** what isn't there yet, and what will fill it.
- **Error:** "Could not load *X*: *reason*." in `bad`, with **Try again**. A failed request never shows as an empty
  card or a chart that is still "collecting".
- **Stale:** a value older than its refresh says how old ("12 min ago") in `muted`.

## Saving

- A setting saves when it changes and the toast says "Saved." A refused value says why and keeps what the user typed.
- A form whose fields only make sense together (a schedule window, an integration address and token) has a Save
  button and saves nothing until it is pressed.
- A change that reaches the robot goes through Confirming above.

## Copy

- A label (button, tab, field, column) is one to three words. A button is a verb ("Send to robot"), not a noun.
- Help under a setting or behind ⓘ is one sentence. More goes in the Help pages (`docs/user/`), linked.
- An error says what failed, then why, then what to do: "Could not save the window: the end is before the start."
  A refusal from the server is shown as it comes, since it already names the check and where to change it.
- "Settings → *Section*" in copy is always a link to `#settings/<section>`; so is "Map Studio", "Health" or any other
  page named as a place to go.
- No capitals for emphasis ("could NOT"); say why it matters instead.

## Formats

- **Dates and times** go through the helpers in `app.js` (`when`, `clock`, `dur`), which follow the viewer's locale,
  so 12 or 24 hours is the browser's choice. Don't call `toLocaleString` with options of your own.
- **Today and yesterday** are words; older dates are "Nov 27"; a date in another year adds the year.
- **Durations:** "45 s", "12 min", "2.4 h" (`dur`); a countdown or time left, "about 79 min left".
- **Units** take a space ("15 cm", "2.4 km", "12.6 V", "410 m²"); **percent** doesn't ("72%").
- **No value** is "—", not 0, "n/a" or blank.
- **Measured values** (coordinates, voltages, raw readings) are set in `mono`; words and labels never are.

## Words

The panel's nouns are in `brand/GUIDELINES.md` → Voice. One verb per action:

| Action | Say | Not |
|---|---|---|
| Put something on the robot | Send to robot | Save to robot, push |
| Read again from the robot or a source | Refresh | Reload, Fetch, Read now |
| Take away something the panel holds | Delete | Remove, Clear (except clearing a field) |
| End a token's access | Revoke | Delete |
| Turn a switch | Switch on / Switch off | Enable, Disable, ON |
| What must pass before a command | checks | gates, interlocks, start rules (in UI copy) |
| After a failure | Try again | Retry, Again |

A button that opens a dialog ends in "…"; one that acts at once doesn't. Sentence case; "on" and "off" lower case.

## Layout and screen sizes

| Width | Layout |
|---|---|
| > 900 px | side nav, one- or two-row top bar, Live's map beside a 420 px panel |
| 701–900 px, or a phone on its side | nav row at the top, one-row top bar; "Links ok" until a link isn't |
| ≤ 700 px | bottom nav (always in view), top bar of at most two rows, everything stacked |

- No sideways page scroll at 375 px. A row that may not fit (chips, map tools) either wraps or folds behind More;
  a sideways scroller needs a visible fade.
- On a phone the thing you came for leads: Live's run controls, the section you opened in Settings.
- Information in a `title` doesn't exist on a touch screen. Anything a user needs to act is on screen or a tap away.
- Map editing works with touch as well as a mouse: every right-click, Shift-drag or key has a button too.

## Accessibility

- Focus: the 2 px `info` outline on every interactive part (`brand/GUIDELINES.md` → Colour).
- Every control has a name a screen reader can say: the visible word, or an `aria-label` that names the item
  ("Show Back lawn on the map", not "Show"). Never the setting's key.
- Status is a word as well as a colour. A live region announces changes, not every redraw.
- Tabs that switch content are `role="tab"` with `aria-selected` and arrow keys, or links with `aria-current`.
- Redraws keep focus (`fill()` and a stable `data-key`; `web/AGENTS.md`).
- Motion: only the robot's ring and an armed button's countdown bar, and the ring stops under reduced motion. No
  smooth scrolling, nothing slides in.
