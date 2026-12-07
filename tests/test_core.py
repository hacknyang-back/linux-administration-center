"""Core: validators, cron, registry rules, runner secret handling."""
import pytest

from lac.core import cronexpr
from lac.core import registry as R
from lac.core import validators as V
from lac.core.registry import Step
from lac.core.runner import SecretLeak, assert_no_secret_in_argv


@pytest.mark.parametrize("bad", ["", "-rf", "a b", "Root", "x" * 40, "a;b", "../x", "$(id)"])
def test_name_rejects(bad):
    with pytest.raises(V.ValidationError):
        V.name(bad)


@pytest.mark.parametrize("good", ["lac-test-user", "alice", "_svc", "web01"])
def test_name_accepts(good):
    assert V.name(good) == good


@pytest.mark.parametrize("m,ok", [("0755", True), ("4755", True), ("u+x,g-w", True), ("a=r", True), ("999", False), ("rm -rf", False), ("u+z", False)])
def test_mode(m, ok):
    if ok:
        assert V.mode(m)
    else:
        with pytest.raises(V.ValidationError):
            V.mode(m)


def test_abs_path_rejects_relative_and_nul():
    for bad in ["etc/passwd", "/tmp/a\x00b", ""]:
        with pytest.raises(V.ValidationError):
            V.abs_path(bad)


def test_port_and_cidr():
    assert V.port_spec("9999") == "9999"
    assert V.port_spec("9000:9010")
    for bad in ["0", "70000", "22;ls", "a"]:
        with pytest.raises(V.ValidationError):
            V.port_spec(bad)
    assert V.cidr("10.250.0.1/24")
    with pytest.raises(V.ValidationError):
        V.cidr("10.0.0.1")


def test_cron_describe_and_next():
    assert "5" in cronexpr.describe("*/5 * * * *", "en")
    assert "분" in cronexpr.describe("*/5 * * * *", "ko")
    assert cronexpr.describe("@reboot", "en")
    assert len(cronexpr.next_runs("0 9 * * 1", 3)) == 3
    with pytest.raises(Exception):
        cronexpr.validate("61 * * * *")


def test_registry_loaded_and_consistent():
    R.load_all()
    assert len(R.REGISTRY) >= 70
    for a in R.REGISTRY.values():
        assert a.area and a.plan and a.title
        names = [p.name for p in a.params]
        assert len(names) == len(set(names)), a.id


def test_unknown_argument_rejected(runner):
    p = runner.preview("file.mkdir", {"path": "/tmp/lac-test-x", "evil": "1"})
    assert not p["ok"]


def test_secret_never_in_argv():
    with pytest.raises(SecretLeak):
        assert_no_secret_in_argv([Step(["7z", "a", "-pS3cretPass", "x.7z"])], ["S3cretPass"])
    assert_no_secret_in_argv([Step(["chpasswd"], stdin="u:S3cretPass")], ["S3cretPass"])


def test_password_actions_use_stdin(runner):
    p = runner.preview("user.password", {"username": "lac-test-nobody", "password": "Very-Secret-123"})
    # validation may fail (user does not exist) but the secret must never be echoed anywhere
    assert "Very-Secret-123" not in str(p)


def test_ufw_delete_spec_plan_without_comment():
    # rule_delete_spec has no "comment" param; planning it must not KeyError
    a = {"rule": "allow", "direction": "in", "interface": "", "proto": "tcp", "source": "", "destination": "", "port": "9999"}
    steps = R.REGISTRY["firewall.rule_delete_spec"].plan(a, None)
    assert steps[0].argv == ["ufw", "delete", "allow", "in", "proto", "tcp", "from", "any", "to", "any", "port", "9999"]
