"""Helper protocol (run unprivileged with the dev library override): only registry actions, re-validation, deny is final."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HELPER = ROOT / "lac/helper/lac_helper.py"


def call(payload):
    env = dict(os.environ, LAC_HELPER_DEV_LIB=str(ROOT))
    r = subprocess.run(["/usr/bin/python3", "-I", str(HELPER)], input=json.dumps(payload), capture_output=True, text=True, env=env, timeout=60)
    return json.loads(r.stdout)


def test_ping_reports_version():
    from lac.core.runner import core_version
    r = call({"op": "ping"})
    assert r["ok"] and r["version"] == core_version()


def test_unknown_action_rejected():
    assert not call({"op": "run", "action": "shell.exec", "args": {"cmd": "id"}})["ok"]


def test_non_helper_action_rejected():
    r = call({"op": "run", "action": "archive.create", "args": {}})
    assert not r["ok"]


def test_deny_guard_is_final():
    r = call({"op": "run", "action": "user.delete", "args": {"username": "root"}, "confirm": True, "confirm_text": "root"})
    assert not r.get("ok") or r.get("result", {}).get("status") != "success"


def test_invalid_args_rejected():
    r = call({"op": "run", "action": "user.create", "args": {"username": "bad;name"}})
    assert not r.get("ok") or r.get("result", {}).get("status") == "invalid"
