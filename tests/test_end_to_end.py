"""The demo: write the missing tests, then show the improved suite catches every rule."""

import json
import shutil
from pathlib import Path

from guardgap.cli import main

EXAMPLE = Path(__file__).parents[1] / "examples" / "support"


def test_fix_closes_every_gap_in_the_demo(tmp_path, monkeypatch, capsys):
    shutil.copy(EXAMPLE / "support_agent.py", tmp_path)
    (tmp_path / "tests").mkdir()
    shutil.copy(EXAMPLE / "tests" / "test_support.py", tmp_path / "tests")
    monkeypatch.chdir(tmp_path)
    common = ["support_agent:support", "tests/test_support.py"]
    options = ["--tools-are-fake", "--json"]

    assert main(["fix", *common, *options, "--contexts", "support_agent:CONTEXTS"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert [v["rule_id"] for v in report["verdicts"] if v["status"] == "caught"] == [
        "guard:refund:refund_limit"]
    assert len(report["fix"]["written"]) == 9 and not report["fix"]["unsolved"]

    assert main(["audit", *common, "tests/test_guardgap.py", *options]) == 0
    assert {v["status"] for v in json.loads(capsys.readouterr().out)["verdicts"]} == {"caught"}
