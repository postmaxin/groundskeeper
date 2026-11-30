# web/: the front end

Local rules for the UI. The top-level `AGENTS.md` comes first; the design rules (palette, charts, components,
confirming, states, saving, words, screen sizes, accessibility) are in `docs/dev/ui-design.md`, and
the name, logo, voice and palette in `brand/GUIDELINES.md` (tokens in `brand/tokens.json`, kept equal to `style.css`).

- **Plain JS, no build step, no framework.** Files are served as they are. `web/vendor/` (MapLibre, three.js) is
  git-ignored and vendored by the Dockerfile with checksums; never load from a CDN.
  The Agora Web SDK is vendored there the same way.
- **Shared helpers in `app.js`:** `btn()`, `cardHead()`, `stateLine()`, `confirmDialog()`, and `sendJSON()` for every
  server call (the guard tests count raw `fetch()`). Use them; don't build a one-off.
- **DOM through `h(tag, attrs, ...children)`** (`app.js`) or `createElement` + `textContent`. Never `innerHTML`,
  `outerHTML`, `insertAdjacentHTML` or `document.write`: robot and map names are user data.
- **Colours through tokens.** Define them in `style.css` (`:root`, plus the light theme block) and read them with
  `tok("--name", "#fallback")`; map colours via `MAP`, chart series via `SERIES`. Map colours are the same in both
  themes. `tests/test_guards.py` fails if a JS, HTML or CSS file gains a hard-coded colour,
  or if `brand/tokens.json` and `style.css` disagree in either theme.
- **Less text, more tooltips.** Labels are short; the explanation goes in a `title` tooltip or the Help pages
  (`docs/user/`). A paragraph on screen won't be read.
- **Settings rows** are `srow(name, help, control)` inside the right `sec*` function in `settings.js`; every
  "Settings → X" in copy is a deep link (`#settings/<section>`).
- **Redraws keep keyboard focus.** Draw through `fill()`; it hands focus back to the control with the same
  `data-key`, so give a control that a redraw rebuilds a stable `data-key`. A two-tap control (the emergency buttons)
  is marked `data-nofocus` while armed, so focus is never given back to it: a stray Space or Enter would be its
  second tap.
- **Robot-moving buttons** never act on one click: the server's interlocks decide, and the UI shows the reason it
  returns. Don't duplicate interlock logic in JS.
- **No inline styles for a look.** Colour, font size, spacing and radius go in a class in `style.css`, with values
  from the scale variables (`var(--fs-*)`, `var(--space-*)`, `var(--radius-*)`). A margin or flex tweak uses the
  utility classes at the end of `style.css` (`m-0`, `mt-8`, `between`, `items-center`, `grow`, …). `style:` is for
  values computed at run time (a bar's width, a position). The guard tests hold today's counts of inline styles per
  file and of raw px sizes in `style.css`, and fail if either grows.
- **No browser dialogs.** Ask with `confirmDialog()` (a yes or no, a typed word, a short text) or `askEnable()`
  from `app.js`, never `confirm()` or `prompt()`; the guard tests fail if a file gains one (`docs/dev/ui-design.md` →
  Confirming).
- **Works on a phone.** Check at 375 px wide: no horizontal scroll, tap targets at least 32 px.
- **Map interactions can't be tested in a hidden browser.** Use `scripts/e2e_studio.py` or `scripts/screenshots.py`
  (headless Edge or Chrome with Playwright) against the demo, never against a panel connected to a robot.
- After a visible change, run `scripts/screenshots.py` and look at every image you affected.
- **A new page, card or dialog is done when:** it is built from the components in `docs/dev/ui-design.md`; it was
  looked at 375 px wide and in the light theme; every control works with a keyboard and with touch; its loading,
  empty and error states are drawn; and the copy follows Copy, Formats and Words there.
