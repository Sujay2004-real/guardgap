"""Run the existing suite against each rule-removed copy of the agent."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .errors import BaselineError
from .rules import Rule
from .worker import SuiteRun, Worker

CAUGHT, MISSED, UNREACHED, ERROR = "caught", "missed", "not exercised", "error"
CRASHED = "only crashed"  # a test broke by accident; nothing checked the rule


@dataclass(frozen=True)
class Verdict:
    rule_id: str
    description: str
    status: str
    detail: str = ""


def check_baseline(worker: Worker, tests: Sequence[str], when: str) -> None:
    result = worker.run(tests)
    if result.code != 0:
        raise BaselineError(
            f"the suite must pass on the unmodified agent, but it failed {when} "
            f"(pytest exit {result.code}):\n{result.output[-3000:]}"
        )


def judge(run: SuiteRun) -> tuple[str, str]:
    if run.code == 1:
        failed = [x for x in run.output.splitlines() if x.startswith(("FAILED", "ERROR"))]
        return (CAUGHT if run.asserted else CRASHED), failed[0] if failed else ""
    if run.code == 0:
        return (MISSED, "") if run.reached else (UNREACHED, "no test ran an agent with this tool")
    return ERROR, run.output[-600:].strip()


def audit(worker: Worker, tests: Sequence[str], rules: Sequence[Rule]) -> list[Verdict]:
    check_baseline(worker, tests, "before any rule was removed")
    check_baseline(worker, tests, "on a second identical run, so it is flaky")
    verdicts = []
    for rule in rules:
        status, detail = judge(worker.run(tests, rule.id))
        verdicts.append(Verdict(rule.id, rule.description, status, detail))
    check_baseline(worker, tests, "after the audit, so state leaked between runs; use --isolate")
    return verdicts
