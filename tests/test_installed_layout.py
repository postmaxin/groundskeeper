"""An installed wheel is whole (#9): its bundled catalog, web UI and Help pages are found, not just the code.
Builds the wheel, unpacks it away from the checkout and runs the panel's own imports against that copy."""
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

PROBE = """
import sys
from pathlib import Path
import app
from app.imagery.catalog import CATALOG_DIR, load
from app import help as help_pages
from app.main import WEB, app as api
here = Path(app.__file__).resolve().parent
assert here.is_relative_to(Path(sys.argv[1])), here
assert CATALOG_DIR.is_relative_to(here) and WEB.is_relative_to(here), (CATALOG_DIR, WEB)
cat = load()
assert cat.sources, "no bundled sources"
assert (WEB / "index.html").is_file()
assert any(p["id"] == "changelog" for p in help_pages.pages()), "no help pages"
assert len(help_pages.pages()) > 2
print("ok")
"""


def _build(out: Path) -> Path:
    cmd = ["uv", "build", "--wheel", "--out-dir", str(out), str(ROOT)] if shutil.which("uv") else None
    if not cmd:
        pytest.skip("uv is not installed")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        pytest.skip(f"could not build the wheel (offline?): {r.stderr[-300:]}")
    return next(out.glob("*.whl"))


def test_an_installed_wheel_finds_its_catalog_web_and_help(tmp_path):
    wheel = _build(tmp_path / "dist")
    site = tmp_path / "site"
    with zipfile.ZipFile(wheel) as z:
        z.extractall(site)
    names = {p.relative_to(site).as_posix() for p in site.rglob("*") if p.is_file()}
    # Nothing generic lands at the top of site-packages.
    assert {n.split("/")[0] for n in names} <= {"app", next(n for n in names if n.endswith(".dist-info/METADATA")).split("/")[0]}
    assert "app/_data/web/index.html" in names and "app/_data/CHANGELOG.md" in names
    assert any(n.startswith("app/_data/catalog/sources/") for n in names)
    assert any(n.startswith("app/_data/docs/user/") for n in names)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    r = subprocess.run([sys.executable, "-c", PROBE, str(site)], cwd=elsewhere, capture_output=True, text=True,
                       env={"PYTHONPATH": str(site), "PATH": "", "DATA_DIR": str(elsewhere), "PANEL_AUTH": "off",
                            **{k: v for k, v in __import__("os").environ.items() if k in ("SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE")}})
    assert r.returncode == 0 and "ok" in r.stdout, r.stdout + r.stderr


def test_panel_data_root_overrides_the_lookup(tmp_path, monkeypatch):
    monkeypatch.setenv("PANEL_DATA_ROOT", str(tmp_path))
    from app import paths
    assert paths.data_root() == tmp_path
    monkeypatch.delenv("PANEL_DATA_ROOT")
    assert paths.data_root() == ROOT   # a checkout: beside app/
