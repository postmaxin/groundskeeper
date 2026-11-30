"""scripts/check_public.py: a run cited by its number is refused (AGENTS.md -> Privacy); the same words used for
durations, ranges and the verb "runs" are not. The cited forms are built from parts, so this file never holds one."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import check_public  # noqa: E402

RUN = "r" + "un"


@pytest.mark.parametrize("text", [f"see {RUN} 23 at the dock", f"{RUN.title()} 23 showed gaps",
                                  f"{RUN}s 41 and 42 stayed apart", f"{RUN}s 41/42", f"{RUN} #23", f"{RUN.upper()} 23",
                                  f"{RUN}  23", f"{RUN}\u00a023", f"{RUN}-23", f"{RUN} 23 to the dock", f"{RUN} 23..."])
def test_a_run_cited_by_its_number_is_caught(text):
    assert check_public.RUN_CITE.search(text)


@pytest.mark.parametrize("text", ["an upkeep task runs 30 s after start", f"it {RUN}s 1\u00d7 to 300\u00d7",
                                  "each runs 0 to 42", "runs 2 times a day", "progress 0..100 to run 0..100",
                                  "a run of 10% more", "the run's id", "rerun 3", "a run -39 error"])
def test_durations_ranges_and_the_verb_are_not(text):
    assert not check_public.RUN_CITE.search(text)
