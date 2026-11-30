"""Guard tests: the rules in AGENTS.md that a test can check, checked. They exist so that a contributor, human or AI,
who has not read the rules still can't break them by accident. When one fails, read the message and the AGENTS.md
rule it names; don't edit the test to make it pass. Changing a guard (a new open path, a new place that publishes to
the robot) is a design decision: say so in the PR and expect a closer review.

Static checks only: they read the source and the module constants, never start the app or touch a network."""
import ast
import subprocess
import re
from pathlib import Path

import pytest

from app import auth, control, mapwrite, mcp_server
from app.main import SETTINGS_DEFAULTS
from app.commands import COMPUTE_ONLY, READ_ONLY_COMMANDS

ROOT = Path(__file__).resolve().parent.parent
APP = sorted((ROOT / "app").rglob("*.py"))
WEB_JS = sorted((ROOT / "web").glob("*.js"))
WEB_HTML = sorted((ROOT / "web").glob("*.html"))


def rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def js_code(text: str) -> str:
    """JS with // line comments and /* block */ comments blanked out (good enough for the patterns checked here)."""
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group().count("\n"), text, flags=re.S)
    return re.sub(r"(^|[^:\"'\\])//.*", r"\1", text)


# -- Safety ---------------------------------------------------------------------------------------------------------

# The only modules that may call .publish(): the cloud transport, the link (the one doorway to it), and the map
# writer (WRITE_COMMANDS only, through the link's write_command, read back after). AGENTS.md → Rules → Safety.
PUBLISHERS = {"app/cloud.py", "app/link.py", "app/mapwrite.py"}
# Only the link reaches the cloud transport's publish.
CLOUD_PUBLISH_USERS = {"app/link.py"}


def _publish_calls(p: Path) -> int:
    tree = ast.parse(read(p))
    return sum(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "publish"
               for n in ast.walk(tree))


def test_only_known_modules_publish_to_the_robot():
    found = {rel(p) for p in APP if _publish_calls(p)}
    extra = found - PUBLISHERS
    assert not extra, (f"{sorted(extra)} call .publish(). Robot commands go through app.control.Controller.send() "
                       "(run commands) or app.mapwrite.MapWriter (map writes); reads through app.link.RobotLink.read. "
                       "See AGENTS.md → Rules → Safety.")


def test_only_the_link_reaches_the_cloud_publish():
    users = {rel(p) for p in APP if re.search(r"\b(cloud|ble)\.publish\b", read(p))}   # ble: ADR 0012
    extra = users - CLOUD_PUBLISH_USERS
    assert not extra, (f"{sorted(extra)} reach cloud.publish directly; commands go Controller/MapWriter → "
                       "app.link.RobotLink (AGENTS.md → Safety)")


def _uses(p: Path, attr: str) -> list[tuple[str, int]]:
    """(qualified place, line) of every `<anything>.<attr>` in a module: a call, a bound method handed on, however the
    object is named or aliased. The place is Class.method; a lambda is its own place ("...<lambda>"), so a lambda
    built inside an allowed method and handed out is not allowed."""
    tree, out, skip = ast.parse(read(p)), [], set()

    def walk(node, place):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            outer = place.rsplit(".", 1)[0] if "." in place else "<module>"
            heads = [*getattr(node, "decorator_list", []), *node.args.defaults, *[d for d in node.args.kw_defaults if d]]
            for head in heads:                    # evaluated where the def stands, not inside it
                for sub_node in ast.walk(head):
                    skip.add(id(sub_node))
                    if isinstance(sub_node, ast.Attribute) and sub_node.attr == attr:
                        out.append((outer, sub_node.lineno))
        for child in ast.iter_child_nodes(node):
            if id(child) in skip:
                continue
            here = place
            if isinstance(child, ast.ClassDef):
                here = child.name if place == "<module>" else f"{place}.{child.name}"
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                here = child.name if place == "<module>" else f"{place}.{child.name}"
            elif isinstance(child, ast.Lambda):
                here = f"{place}.<lambda>"
            if isinstance(child, ast.Attribute) and child.attr == attr:
                out.append((place, child.lineno))
            walk(child, here)
    walk(tree, "<module>")
    return out


# Where a run command may be sent through the link (Controller.send), and where the link's write door may be handed
# out (Ops wiring the map writer). Anywhere else is a bypass.
COMMAND_USES = {"app/link.py": None, "app/control.py": {"Controller.send"}}
WRITE_DOOR = {"app/link.py": None, "app/ops.py": {"Ops.__init__"}}


def test_only_the_controller_sends_commands_through_the_link():
    for p in APP:
        allowed = COMMAND_USES.get(rel(p), set())
        for attr in ("command", "acommand"):         # acommand: the awaitable form, which may go by BLE (ADR 0012)
            bad = [(f, n) for f, n in _uses(p, attr) if allowed is not None and f not in allowed]
            assert not bad, (f"{rel(p)} uses .{attr} at {bad}: only Controller.send sends run "
                             "commands, through app.link.RobotLink (AGENTS.md → Safety)")


def test_only_the_map_writer_gets_the_write_door():
    for p in APP:
        allowed = WRITE_DOOR.get(rel(p), set())
        bad = [(f, n) for f, n in _uses(p, "write_command") if allowed is not None and f not in allowed]
        assert not bad, f"{rel(p)} uses .write_command at {bad}: only MapWriter writes, wired in Ops.__init__"


def test_the_guard_sees_handoffs_and_lambdas(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("class Controller:\n"
                   "    def send(self):\n"
                   "        f = lambda: self.link.command('pause', {})\n"
                   "        return f\n"
                   "class Ops:\n"
                   "    def tick(self):\n"
                   "        MapWriter(self.store, self.link.command)\n", encoding="utf-8")
    assert _uses(bad, "command") == [("Controller.send.<lambda>", 3), ("Ops.tick", 7)]
    bad.write_text("class Ops:\n"
                   "    async def tick(self):\n"
                   "        await self.link.acommand('pause', {})\n", encoding="utf-8")
    assert _uses(bad, "acommand") == [("Ops.tick", 3)]


def test_the_guard_places_defaults_and_decorators_outside_the_function(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("class Controller:\n"
                   "    def send(self, cb=link.command):\n"
                   "        return cb\n", encoding="utf-8")
    assert _uses(bad, "command") == [("Controller", 2)]


@pytest.mark.parametrize("cmd", ["cmd_vel", "set_sound_param", "light_ctrl", "get_controller", "shutdown"])
def test_the_robot_is_sent_nothing_but_run_commands_and_captured_writes(cmd):
    from app.commands import ReadOnlyViolation, check_command
    with pytest.raises(ReadOnlyViolation):
        check_command(cmd)


@pytest.mark.parametrize("cmd", sorted(control.CATALOGUE))
def test_the_run_commands_may_be_sent(cmd):
    from app.commands import check_command
    check_command(cmd)


def test_manual_driving_stays_blocked():
    assert "cmd_vel" in control.HARD_BLOCKED
    for name, cmds in [("control.CATALOGUE", control.CATALOGUE), ("READ_ONLY_COMMANDS", READ_ONLY_COMMANDS),
                       ("mapwrite.WRITE_COMMANDS", mapwrite.WRITE_COMMANDS)]:
        assert "cmd_vel" not in cmds, f"cmd_vel must never be in {name}"


def test_read_requests_are_reads_or_listed_compute_only():
    for cmd in READ_ONLY_COMMANDS:
        assert cmd.startswith(("get_", "read_")) or cmd in COMPUTE_ONLY, (
            f"{cmd} is not a read. A read request changes nothing; a request that only computes must be named in "
            "COMPUTE_ONLY with a comment saying why nothing on the robot changes.")


def test_a_new_install_has_every_switch_off():
    for key in ("control_enabled", "map_write_enabled", "mcp_control_enabled", "ble_enabled"):
        assert SETTINGS_DEFAULTS[key] is False, f"{key} must default to off (AGENTS.md: never loosen a default)"
    assert control.GATE_DEFAULTS["guard_resume"] is False, "guard auto-resume spins blades; it stays opt-in"
    assert control.GATE_DEFAULTS["yard_clear_required"] is True
    assert control.GATE_DEFAULTS["presence_required"] is True


def test_mcp_is_off_until_a_token_is_made():
    class NoSettings:
        def setting(self, key, default=None):
            return default
    assert mcp_server.authorised(NoSettings(), "Bearer anything") is None


DOCS = ROOT / "docs" / "dev"


@pytest.mark.parametrize("cmd", sorted({*READ_ONLY_COMMANDS, *control.CATALOGUE, *mapwrite.WRITE_COMMANDS}))
def test_every_robot_command_is_documented(cmd):
    docs = read(DOCS / "protocol.md") + read(DOCS / "map-writes.md")
    assert re.search(rf"\b{re.escape(cmd)}\b", docs), (
        f"{cmd} is sent to the robot but not described in docs/dev/protocol.md or docs/dev/map-writes.md. Document "
        "its format and the capture it came from first (AGENTS.md → Safety: no command without a capture).")


# -- Access ---------------------------------------------------------------------------------------------------------

# Every path that skips sign-in. Adding one is a security decision: change this set in the same PR and say why.
OPEN_PATHS = {"/health", "/login.html", "/login.js", "/style.css", "/favicon.ico", "/manifest.json",
              "/api/auth/status", "/api/auth/login", "/api/auth/setup",
              # OIDC sign-in: out to the provider and back. Both are no-ops (404) unless OIDC_ISSUER is set, and the
              # callback only signs someone in after the signed flow cookie, the ID token and the allowlist check out.
              "/api/auth/oidc/start", "/api/auth/oidc/callback"}


def test_open_paths_are_pinned():
    assert auth.OPEN_PATHS == OPEN_PATHS, "the set of paths open without sign-in changed (AGENTS.md → Access)"
    assert auth.OPEN_PREFIXES == ("/brand/",)
    assert set(auth.LOCKED_PREFIXES) >= {"/api/", "/tiles/", "/imagery/"}


@pytest.mark.parametrize("path", ["/api/status", "/api/runs/1/points", "/api/new-route", "/tiles/1/2/3.png",
                                  "/imagery/yard.jpg", "/"])
def test_data_paths_need_sign_in(path):
    assert auth.needs_auth(path)


# -- Front end ------------------------------------------------------------------------------------------------------

def test_no_html_injection_in_the_ui():
    bad = re.compile(r"\.(?:innerHTML|outerHTML)\s*[+]?=|insertAdjacentHTML\s*\(|document\.write\s*\(")
    hits = [f"{rel(p)}:{n}" for p in WEB_JS for n, line in enumerate(js_code(read(p)).splitlines(), 1)
            if bad.search(line)]
    assert not hits, f"build DOM with h()/createElement + textContent, never HTML strings: {hits}"


def test_nothing_loads_from_a_cdn_at_runtime():
    cdn = re.compile(r"""(?:src|href)\s*=\s*["']https?://|import\s*\(?\s*["']https?://""")
    hits = [rel(p) for p in [*WEB_HTML, *WEB_JS] if cdn.search(js_code(read(p)) if p.suffix == ".js" else read(p))]
    assert not hits, f"libraries are vendored by the Dockerfile with checksums, not loaded from the web: {hits}"


# Hard-coded colours left in the UI when this test was written. The rule is colours through the tokens in
# web/style.css (tok(), MAP, SERIES); this only stops the number from growing. Lower a count when you remove some.
HEX_BASELINE = {"web/app.js": 15, "web/ops.js": 1, "web/index.html": 2}
HEX = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b(?![\w-])")
TOK_FALLBACK = re.compile(r"""tok\(\s*["']--[\w-]+["']\s*,\s*["']#[0-9a-fA-F]{3,8}["']\s*\)""")


def _hex_count(p: Path) -> int:
    text = js_code(read(p)) if p.suffix == ".js" else read(p)
    return len(HEX.findall(TOK_FALLBACK.sub("", text)))


@pytest.mark.parametrize("p", [*WEB_JS, *WEB_HTML], ids=rel)
def test_no_new_hard_coded_colours(p):
    n, allowed = _hex_count(p), HEX_BASELINE.get(rel(p), 0)
    assert n <= allowed, (f"{rel(p)} has {n} hard-coded colours (allowed {allowed}). Add a token in web/style.css "
                          "and read it with tok() (AGENTS.md → Code and UI)")
    assert n == allowed, f"{rel(p)} is down to {n} hard-coded colours: lower HEX_BASELINE to match, so it stays down"


# The same rule for style.css, outside the token definitions: a colour there is a token, read with var(). What is
# left: black in the edge-fade masks (alpha only), the camera stage and the shadows, and the dialog scrim.
CSS_BASELINE = 13
CSS_COLOUR = re.compile(HEX.pattern + r"|\brgba?\(")
CSS_TOKEN_DEF = re.compile(r"--[\w-]+\s*:[^;]*;")


def test_no_new_hard_coded_colours_in_css():
    css = re.sub(r"/\*.*?\*/", "", read(ROOT / "web" / "style.css"), flags=re.S)
    n = len(CSS_COLOUR.findall(CSS_TOKEN_DEF.sub("", css)))
    assert n <= CSS_BASELINE, (f"web/style.css has {n} hard-coded colours outside the tokens (allowed {CSS_BASELINE}). "
                               "Define a token in :root (and the light theme) and use var(--name)")
    assert n == CSS_BASELINE, f"web/style.css is down to {n} hard-coded colours: lower CSS_BASELINE to match"


# Inline styles and the browser's own dialogs left in the UI when these tests were written (docs/dev/ui-design.md →
# Components, Confirming). A look goes in a class in style.css; a confirmation in the panel's dialog. These only stop
# the numbers from growing: lower a count when you remove some.
STYLE_BASELINE = {"web/app.js": 27, "web/cameras.js": 5, "web/imagery.js": 13, "web/ops.js": 19,
                  "web/settings.js": 11, "web/studio.js": 19}
INLINE_STYLE = re.compile(r"""\bstyle:\s*[`"']""")
DIALOG_BASELINE: dict[str, int] = {}   # none left: every question is confirmDialog (app.js)
BROWSER_DIALOG = re.compile(r"(?<![\w.$])(?:window\.)?(?:confirm|prompt)\(")


@pytest.mark.parametrize("p", WEB_JS, ids=rel)
def test_no_new_inline_styles(p):
    n, allowed = len(INLINE_STYLE.findall(js_code(read(p)))), STYLE_BASELINE.get(rel(p), 0)
    assert n <= allowed, (f"{rel(p)} has {n} inline style attributes (allowed {allowed}). Add a class in "
                          "web/style.css with values from the brand scale (web/AGENTS.md)")
    assert n == allowed, f"{rel(p)} is down to {n} inline styles: lower STYLE_BASELINE to match, so it stays down"


@pytest.mark.parametrize("p", WEB_JS, ids=rel)
def test_no_new_browser_dialogs(p):
    n, allowed = len(BROWSER_DIALOG.findall(js_code(read(p)))), DIALOG_BASELINE.get(rel(p), 0)
    assert n <= allowed, (f"{rel(p)} has {n} confirm()/prompt() calls (allowed {allowed}). Use the panel's dialog "
                          "(docs/dev/ui-design.md → Confirming)")
    assert n == allowed, f"{rel(p)} is down to {n} browser dialogs: lower DIALOG_BASELINE to match, so it stays down"


# One way to the server (docs/dev/ui-design.md → Components): sendJSON in app.js, and its sign-in check. login.html
# has no app.js and makes its own two calls.
FETCH_ALLOWED = {"web/app.js": 2, "web/login.js": 2}
RAW_FETCH = re.compile(r"(?<![\w.])fetch\(")


@pytest.mark.parametrize("p", WEB_JS, ids=rel)
def test_server_calls_go_through_send_json(p):
    n, allowed = len(RAW_FETCH.findall(js_code(read(p)))), FETCH_ALLOWED.get(rel(p), 0)
    assert n <= allowed, (f"{rel(p)} calls fetch() {n} times (allowed {allowed}). Use sendJSON, getJSON, putJSON or "
                          "postJSON from app.js")
    assert n == allowed, f"{rel(p)} is down to {n} fetch() calls: lower FETCH_ALLOWED to match"


# Type, spacing and radius come from the brand scale: var(--fs-*), var(--space-*), var(--radius-*). What is left as
# raw px: marks below the scale (1-3 px swatches and bars), the few larger titles (15-22 px), odd gaps. Lower the count
# when you move one onto the scale.
RAW_SIZE_BASELINE = 35
RAW_SIZE = re.compile(r"\b(?:font-size|font|border-radius|gap)\s*:\s*[^;}]*?\d*\.?\d+px")


def test_no_new_raw_sizes_in_css():
    css = CSS_TOKEN_DEF.sub("", re.sub(r"/\*.*?\*/", "", read(ROOT / "web" / "style.css"), flags=re.S))
    n = len(RAW_SIZE.findall(css))
    assert n <= RAW_SIZE_BASELINE, (f"web/style.css has {n} font sizes, radii or gaps in raw px (allowed "
                                    f"{RAW_SIZE_BASELINE}). Use var(--fs-*), var(--space-*) or var(--radius-*)")
    assert n == RAW_SIZE_BASELINE, f"web/style.css is down to {n} raw sizes: lower RAW_SIZE_BASELINE to match"


# -- Docs -----------------------------------------------------------------------------------------------------------

AGENT_DOCS = [ROOT / "AGENTS.md", *sorted(ROOT.glob("*/AGENTS.md"))]
PATH_REF = re.compile(r"`((?:app|web|tests|docs|catalog|scripts|tools|brand|deploy|docker|\.github)/[\w./-]*)`")


def _in_repo(path: str) -> bool:
    """Tracked in git, a folder holding tracked files, or a path the repo deliberately ignores (web/vendor/ is filled
    in at build time). Not the local disk: a file that exists only on one machine must not pass."""
    path = path.rstrip("/")
    tracked = subprocess.run(["git", "ls-files", "--", path], cwd=ROOT, capture_output=True, text=True).stdout
    ignored = subprocess.run(["git", "check-ignore", "-q", "--no-index", path + "/x"], cwd=ROOT).returncode == 0
    return bool(tracked.strip()) or ignored


@pytest.mark.parametrize("doc", AGENT_DOCS, ids=rel)
def test_paths_in_agent_docs_exist(doc):
    missing = [m for m in PATH_REF.findall(read(doc)) if "*" not in m and "<" not in m and not _in_repo(m)]
    assert not missing, f"{rel(doc)} names paths that don't exist: {missing}. Fix the doc in the same PR."


def _css_tokens(block: str) -> dict[str, str]:
    """--name: value pairs, lower-cased, spaces and leading zeros dropped (rgba(0, 0, 0, .5) == rgba(0,0,0,0.5))."""
    return {k: re.sub(r"(?<![\d.])0\.", ".", v.replace(" ", "").lower())
            for k, v in re.findall(r"--([\w-]+):\s*([^;]+);", block)}


def test_brand_tokens_match_the_css():
    """brand/tokens.json documents the palette; web/style.css is what the panel uses. They must not drift apart: every
    colour token in both, the same value in the dark theme and the light one. The logo's own colours (turf, brand-*)
    are only in tokens.json."""
    import json
    css = read(ROOT / "web" / "style.css")
    dark = _css_tokens(css.split("@media")[0])
    chosen = _css_tokens(re.search(r':root\[data-theme="light"\]\s*\{(.*?)\}', css, re.S).group(1))
    system = _css_tokens(re.search(r':root:not\(\[data-theme="dark"\]\)\s*\{(.*?)\}', css, re.S).group(1))
    assert chosen == system, "the two light-theme blocks in web/style.css (system and Settings) must be the same"
    light = {**dark, **chosen}
    tokens = json.loads(read(ROOT / "brand" / "tokens.json"))["color"]["tokens"]
    norm = lambda v: re.sub(r"(?<![\d.])0\.", ".", v.replace(" ", "").lower())
    logo = {t["name"] for t in tokens if t["name"] == "turf" or t["name"].startswith("brand-")}
    differ = []
    for t in tokens:
        if t["name"] in logo:
            continue
        v = t["value"] if isinstance(t["value"], dict) else {"dark": t["value"], "light": t["value"]}
        for theme, css_vals in (("dark", dark), ("light", light)):
            if norm(v[theme]) != css_vals.get(t["name"]):
                differ.append((t["name"], theme, v[theme], css_vals.get(t["name"])))
    assert not differ, f"brand/tokens.json and web/style.css disagree (name, theme, tokens, css): {differ}"
    colours = {k for k, v in dark.items() if v.startswith(("#", "rgb"))}
    missing = sorted(colours - {t["name"] for t in tokens})
    assert not missing, f"colour tokens in web/style.css that brand/tokens.json doesn't document: {missing}"


def test_brand_scale_matches_the_css():
    """The type, spacing and radius scales in brand/tokens.json are the --fs-*, --space-* and --radius-* variables."""
    import json
    css = _css_tokens(read(ROOT / "web" / "style.css").split("@media")[0])
    brand = json.loads(read(ROOT / "brand" / "tokens.json"))
    want = {f"fs-{st['name']}": st["fontSize"] for g in brand["type"]["groups"] if g["name"] != "Brand"
            for st in g["styles"]}
    want |= {t["name"]: t["value"] for t in brand["spacing"]["tokens"]}
    want |= {t["name"]: t["value"] for t in brand["radius"]["tokens"] if t["name"] != "radius-tile"}
    differ = [(k, v, css.get(k)) for k, v in want.items() if css.get(k) != v]
    assert not differ, f"brand/tokens.json and web/style.css disagree on the scale (name, tokens, css): {differ}"
    extra = sorted(k for k in css if k.startswith(("fs-", "space-", "radius-")) and k not in want)
    assert not extra, f"scale variables in web/style.css that brand/tokens.json doesn't have: {extra}"
