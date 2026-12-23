import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT))


@pytest.fixture
def load_fixture():
    def load(name: str) -> dict:
        return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    return load


def pytest_runtest_logreport(report):
    """On GitHub, name each failed test on the run's page, not only in the log."""
    if report.failed and os.environ.get("GITHUB_ACTIONS"):
        reason = str(report.longrepr).strip().splitlines()[-1:] or [""]
        sys.__stdout__.write(f"\n::error title={report.nodeid}::{reason[0][:300]}\n")
        sys.__stdout__.flush()
