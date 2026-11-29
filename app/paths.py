"""Where the panel's bundled files (catalog/, web/, docs/user/, CHANGELOG.md) live, found one way for every module
(#215).

In a checkout or the container they sit beside app/. A wheel carries the same layout under app/_data/ (pyproject.toml
force-include), so an installed copy is whole too. PANEL_DATA_ROOT points at a folder with that layout instead."""
import os
from pathlib import Path


def data_root() -> Path:
    env = os.environ.get("PANEL_DATA_ROOT", "").strip()
    if env:
        return Path(env)
    bundled = Path(__file__).resolve().parent / "_data"   # only a built wheel has this
    return bundled if bundled.is_dir() else Path(__file__).resolve().parent.parent


ROOT = data_root()


def report(log) -> None:
    """Say once at startup which copy is in use, and warn when PANEL_DATA_ROOT lacks the catalog or Help pages
    (the panel then starts with no imagery sources and no Help pages; the folder is used as given)."""
    log.info("bundled files (catalog/, web/, docs/user/) are read from %s", ROOT)
    if os.environ.get("PANEL_DATA_ROOT", "").strip():
        missing = [d for d in ("catalog", "docs/user") if not (ROOT / d).is_dir()]
        if missing:
            log.warning("PANEL_DATA_ROOT %s has no %s: the panel runs without its imagery sources / Help pages",
                        ROOT, " or ".join(m + "/" for m in missing))
