"""An installed wheel is whole (#9): its bundled catalog, web UI and Help pages are found, not just the code.
Lays out what the wheel config in pyproject.toml ships, away from the checkout, and runs the panel's own imports
against that copy. (Offline: building the wheel itself needs the network for hatchling.)"""
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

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


def _install(site: Path) -> None:
    """The installed layout without a build (a build needs the network for hatchling): app/ plus every
    force-include entry of the wheel config in pyproject.toml, copied where the wheel would put it."""
    wheel = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert wheel["packages"] == ["app"]
    shutil.copytree(ROOT / "app", site / "app", ignore=shutil.ignore_patterns("__pycache__"))
    for src, dest in wheel["force-include"].items():
        assert dest.startswith("app/_data/"), dest        # nothing generic at the top of site-packages
        (site / dest).parent.mkdir(parents=True, exist_ok=True)
        if (ROOT / src).is_dir():
            shutil.copytree(ROOT / src, site / dest, ignore=shutil.ignore_patterns("vendor", "__pycache__"))
        else:
            shutil.copy(ROOT / src, site / dest)


def test_an_installed_copy_finds_its_catalog_web_and_help(tmp_path):
    site = tmp_path / "site"
    _install(site)
    assert (site / "app/_data/web/index.html").is_file() and (site / "app/_data/CHANGELOG.md").is_file()
    assert list((site / "app/_data/catalog/sources").rglob("*.json")) and list((site / "app/_data/docs/user").glob("*.md"))
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    keep = {k: v for k, v in os.environ.items() if k in ("SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE")}
    r = subprocess.run([sys.executable, "-c", PROBE, str(site)], cwd=elsewhere, capture_output=True, text=True,
                       env={"PYTHONPATH": str(site), "DATA_DIR": str(elsewhere), "PANEL_AUTH": "off", **keep})
    assert r.returncode == 0 and "ok" in r.stdout, r.stdout + r.stderr


def test_panel_data_root_overrides_the_lookup(tmp_path, monkeypatch):
    monkeypatch.setenv("PANEL_DATA_ROOT", str(tmp_path))
    from app import paths
    assert paths.data_root() == tmp_path
    monkeypatch.delenv("PANEL_DATA_ROOT")
    assert paths.data_root() == ROOT   # a checkout: beside app/
