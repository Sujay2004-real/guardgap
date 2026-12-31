"""Suite runs in a real child process, against small throwaway projects."""

import textwrap
from pathlib import Path

import pytest

from guardgap.audit import CAUGHT, CRASHED, ERROR, MISSED, UNREACHED, audit, judge
from guardgap.cli import main
from guardgap.errors import BaselineError
from guardgap.rules import find_rule, load_target
from guardgap.worker import Worker

APP = """
from agents import Agent, function_tool

@function_tool(needs_approval=True)
def wipe(name: str) -> str:
    '''Wipe.'''
    return name

def build():
    return Agent(name="A", tools=[wipe.__class__(**{f: getattr(wipe, f) for f in
        ("name", "description", "params_json_schema", "on_invoke_tool", "needs_approval")})])

agent = Agent(name="A", tools=[wipe])

def again():
    return Agent(name="A", tools=[wipe])

def needs(name):
    return Agent(name=name, tools=[wipe])
"""
SAMPLE = "import app\ndef built(): return app.needs('A')\n"
HELP = "from guardgap.testing import attempt\nimport app\n"
CALL = "attempt('app:{0}', 'A', 'wipe', {{'name': 'x'}})"
SUITES = {
    "good": HELP + f"def test(): assert {CALL.format('agent')}.asked_approval",
    "factory": HELP + f"def test(): assert {CALL.format('build')}.asked_approval",
    "twice": HELP + f"def test():\n    app.again()\n    assert {CALL.format('again')}.asked_approval",
    "static": HELP + "def test(): assert app.agent.tools[0].needs_approval",
    "weak": HELP + f"def test(): assert {CALL.format('agent')}.ran",
    "idle": "def test(): pass",
    "crash": HELP + f"def test(): {{True: 1}}[{CALL.format('agent')}.asked_approval]",
    "spawns": "import subprocess, sys\ndef test(): subprocess.run([sys.executable, '-c', ''], check=True)",
    "failing": "def test(): assert False",
    "noisy": "import os\ndef test():\n    os.write(1, b'junk\\n'); print('junk'); os.environ['X']='1'",
    "hang": HELP + "import time\ndef test():\n    if not app.agent.tools[0].needs_approval: time.sleep(60)",
    "leaky": "import json\ndef test():\n    json.n = getattr(json, 'n', 0) + 1\n    assert json.n < 4",
}


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp("project")
    (root / "app.py").write_text(textwrap.dedent(APP))
    for name, body in SUITES.items():
        (root / f"test_{name}.py").write_text(body)
    (root / "sample.py").write_text(SAMPLE)
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(root)
        patch.syspath_prepend(str(root))
        yield root


@pytest.fixture(scope="module")
def worker(project):
    with Worker("app:agent") as shared:
        yield shared


@pytest.mark.parametrize("suite, status", [
    ("good", CAUGHT), ("static", CAUGHT), ("weak", MISSED), ("idle", UNREACHED),
    ("crash", CRASHED),
])
def test_verdicts(worker, suite, status):
    tests = [f"test_{suite}.py"]
    assert worker.run(tests).code == 0
    assert judge(worker.run(tests, "approval:wipe"))[0] == status
    assert worker.run(tests).code == 0  # the rule is back afterwards


def test_noisy_tests_do_not_corrupt_the_protocol(worker):
    assert worker.run(["test_noisy.py"]).code == 0
    assert worker.run(["test_idle.py"]).code == 0


def test_other_python_processes_are_noticed(worker):
    assert not worker.run(["test_idle.py"]).spawned
    assert worker.run(["test_spawns.py"]).spawned and worker.spawned


def test_unknown_rule_is_an_error_not_a_catch(worker):
    assert judge(worker.run(["test_good.py"], "approval:nope"))[0] == ERROR


def test_failing_baseline_is_refused(worker):
    with pytest.raises(BaselineError, match="before any rule"):
        audit(worker, ["test_failing.py"], [])


def test_state_leaking_between_runs_is_noticed(worker):
    rule = find_rule(load_target("app:agent"), "approval:wipe")
    with pytest.raises(BaselineError, match="--isolate"):
        audit(worker, ["test_leaky.py"], [rule])


def test_agent_factories(worker, monkeypatch):
    monkeypatch.setattr(worker, "target", "app:build")
    assert judge(worker.run(["test_factory.py"], "approval:wipe"))[0] == CAUGHT


def test_a_factory_called_twice_around_one_tool(worker, monkeypatch):
    monkeypatch.setattr(worker, "target", "app:again")
    assert judge(worker.run(["test_twice.py"], "approval:wipe"))[0] == CAUGHT


def test_a_factory_with_arguments_uses_the_sample(project, capsys):
    code = main(["fix", "app:needs", "test_idle.py", "--sample", "sample:built",
                 "--tools-are-fake", "-o", "out/test_new.py"])
    assert code == 0, capsys.readouterr()
    assert "TARGET = 'sample:built'" in Path("out/test_new.py").read_text()


def test_a_hang_is_an_error_and_the_next_run_recovers(worker, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(worker, "timeout", 5)
        assert judge(worker.run(["test_hang.py"], "approval:wipe"))[0] == ERROR
    assert judge(worker.run(["test_good.py"], "approval:wipe"))[0] == CAUGHT


def test_refuses_without_the_safety_flag(project, capsys):
    assert main(["audit", "app:agent", "test_weak.py"]) == 2
    assert "--tools-are-fake" in capsys.readouterr().err


def test_never_overwrites_by_default(project, capsys):
    before = Path("test_weak.py").read_text()
    code = main(["fix", "app:agent", "test_weak.py", "--tools-are-fake", "-o", "test_weak.py"])
    assert code == 2 and Path("test_weak.py").read_text() == before
