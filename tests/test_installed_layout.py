"""An installed wheel is whole (#215): its bundled catalog, web UI and Help pages are found, not just the code.
Lays out what the wheel config in pyproject.toml ships, away from the checkout, and runs the panel's own imports
against that copy. The last test builds the wheel when hatchling is installed,."""
import os
import shutil
import subprocess
import sys
import tomllib
import zipfile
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


def _wheel_config() -> dict:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return config["tool"]["hatch"]["build"]["targets"]["wheel"]


def _install(site: Path) -> None:
    """The installed layout without a build: app/ plus each included folder at its `sources` destination and each
    force-include file, minus the wheel's `exclude` paths, copied where the wheel would put them."""
    wheel = _wheel_config()
    excluded = [ROOT / e for e in wheel["exclude"]]
    skip = lambda d, names: [n for n in names if n == "__pycache__" or Path(d, n) in excluded]  # noqa: E731
    shutil.copytree(ROOT / "app", site / "app", ignore=skip)
    for src in wheel["include"]:
        if src == "app":
            continue
        dest = wheel["sources"][src]
        assert dest.startswith("app/_data/"), dest        # nothing generic at the top of site-packages
        shutil.copytree(ROOT / src, site / dest, ignore=skip)
    for src, dest in wheel["force-include"].items():
        assert dest.startswith("app/_data/"), dest
        (site / dest).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / src, site / dest)


def test_an_installed_copy_finds_its_catalog_web_and_help(tmp_path):
    site = tmp_path / "site"
    _install(site)
    assert (site / "app/_data/web/index.html").is_file() and (site / "app/_data/CHANGELOG.md").is_file()
    assert list((site / "app/_data/catalog/sources").rglob("*.json"))
    assert list((site / "app/_data/docs/user").glob("*.md"))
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


def test_a_built_wheel_has_the_bundled_files_and_no_vendor(tmp_path):
    """web/vendor is fetched by the Dockerfile with its notices, so no wheel may carry it, even from a checkout that
    has it (the copy has no .gitignore, so only the wheel's own `exclude` keeps it out)."""
    from hatchling import build   # a dev requirement: this test builds the wheel (offline once installed)
    tree = tmp_path / "tree"
    ignore = shutil.ignore_patterns("__pycache__", "vendor")
    shutil.copytree(ROOT / "app", tree / "app", ignore=ignore)
    for name in ("catalog/schema.json", "web/index.html", "docs/user/setup.md"):   # a few stand-ins keep it quick
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tree / name)
    for name in ("pyproject.toml", "README.md", "LICENSE", "CHANGELOG.md"):
        shutil.copy(ROOT / name, tree / name)
    (tree / "web" / "vendor").mkdir()
    (tree / "web" / "vendor" / "maplibre-gl.js").write_text("// stand-in", encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    cwd = os.getcwd()
    os.chdir(tree)
    try:
        wheel = build.build_wheel(str(out))
    finally:
        os.chdir(cwd)
    names = zipfile.ZipFile(out / wheel).namelist()
    assert not [n for n in names if "vendor" in n.split("/")], names
    for must in ("app/_data/web/index.html", "app/_data/CHANGELOG.md", "app/_data/catalog/schema.json"):
        assert must in names, must
    assert "CHANGELOG.md" not in names and not [n for n in names if n.startswith(("web/", "catalog/"))]


def test_the_data_root_is_logged_and_a_thin_panel_data_root_warns(tmp_path, monkeypatch, caplog):
    import logging
    from app import paths
    log = logging.getLogger("test_paths")
    monkeypatch.setattr(paths, "ROOT", tmp_path)
    monkeypatch.setenv("PANEL_DATA_ROOT", str(tmp_path))
    with caplog.at_level(logging.INFO, logger="test_paths"):
        paths.report(log)
    assert any(r.levelno == logging.INFO and str(tmp_path) in r.getMessage() for r in caplog.records)
    warned = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warned) == 1 and "catalog/" in warned[0] and "docs/user/" in warned[0]
    caplog.clear()
    (tmp_path / "catalog").mkdir()
    (tmp_path / "docs/user").mkdir(parents=True)
    with caplog.at_level(logging.INFO, logger="test_paths"):
        paths.report(log)
    assert not [r for r in caplog.records if r.levelno == logging.WARNING]
