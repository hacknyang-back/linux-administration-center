import getpass
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture
def tmp_data(tmp_path, monkeypatch):
    monkeypatch.setenv("LAC_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LAC_CONFIG", str(tmp_path / "config.json"))   # never the user's real ~/.config/lac/config.json
    return tmp_path


@pytest.fixture
def runner(tmp_path):
    from lac.core.audit import AuditLog
    from lac.core.executor import LocalExecutor
    from lac.core.runner import Runner
    from lac.core import registry as R
    R.load_all()
    ex = LocalExecutor("/nonexistent/lac-helper")   # never escalate in tests
    return Runner(ex, AuditLog(tmp_path / "audit.db"), getpass.getuser(), str(tmp_path / "state"), None)
