"""What each command does. Imported after the worker has started."""

from __future__ import annotations

import argparse
import importlib
import json
import tempfile
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .audit import CAUGHT, ERROR, Verdict, audit, judge
from .errors import BaselineError
from .generate import Finding, find, render, test_names
from .rules import Rule, TargetError, discover, load_target, split_target, unprotected_tools
from .worker import Worker


def _load_contexts(target: str | None) -> dict[str, Any]:
    if not target:
        return {}
    module, attr = split_target(target)
    value = getattr(importlib.import_module(module), attr, None)
    if not isinstance(value, dict) or not value:
        raise TargetError(f"{target!r} must be a non-empty dict of named contexts")
    return value


def _print_verdicts(verdicts: list[Verdict]) -> None:
    width = max((len(v.rule_id) for v in verdicts), default=0)
    for v in verdicts:
        print(f"  {v.status.upper():<13} {v.rule_id:<{width}}  {v.description}")
        if v.status == ERROR:
            print(f"      {v.detail}")
    counts = Counter(v.status for v in verdicts)
    print(f"\nYour tests caught {counts[CAUGHT]} of {len(verdicts)} removed rules.")


def _prove(
    worker: Worker, findings: list[Finding], built: str, contexts: str | None
) -> tuple[list[Finding], dict[str, str]]:
    """Keep tests that pass on the current agent and fail when their own rule is removed."""
    proven: list[Finding] = []
    rejected: dict[str, str] = {}
    if not findings:
        return proven, rejected
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test_guardgap_proof.py"
        path.write_text(render(findings, built, contexts), encoding="utf-8")
        all_pass = worker.run([str(path)], rootdir=tmp).code == 0
        for finding, name in zip(findings, test_names(findings)):
            only = [f"{path}::{name}"]
            if not all_pass and worker.run(only, rootdir=tmp).code != 0:
                rejected[finding.rule.id] = "its generated test fails on the current agent"
            elif judge(worker.run(only, finding.rule.id, rootdir=tmp))[0] != CAUGHT:
                rejected[finding.rule.id] = "its generated test does not fail without the rule"
            else:
                proven.append(finding)
    return proven, rejected


def _fix(
    args: argparse.Namespace, worker: Worker, rules: list[Rule], verdicts: list[Verdict]
) -> dict[str, Any]:
    contexts = _load_contexts(args.contexts)
    gaps = {v.rule_id for v in verdicts if v.status not in (CAUGHT, ERROR)}
    findings: list[Finding] = []
    unsolved: dict[str, str] = {}
    for rule in rules:
        if rule.id in gaps:
            finding = find(rule, contexts)
            if finding:
                findings.append(finding)
            else:
                unsolved[rule.id] = "no call found that this rule alone stops"
    proven, rejected = _prove(worker, findings, args.built, args.contexts)
    unsolved |= rejected
    output = Path(args.output)
    if proven:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(render(proven, args.built, args.contexts), encoding="utf-8")
        # Your conftest.py and settings apply there, so check the file where it will live.
        final = worker.run([str(output)])
        if final.code != 0:
            raise BaselineError(f"{output} was written, but fails in place:\n{final.output}")
    return {"written": [f.rule.id for f in proven], "unsolved": unsolved,
            "output": str(output) if proven else None}


def run(args: argparse.Namespace, worker: Worker | None) -> int:
    args.built = args.sample or args.target  # where an agent can be had without arguments
    root = load_target(args.built)
    rules = discover(root, grants=not args.no_grants)
    unprotected = unprotected_tools(root)
    report: dict[str, Any] = {
        "target": args.target,
        "rules": [{"id": r.id, "description": r.description} for r in rules],
        "unprotected_tools": unprotected,
    }
    if worker is None:
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            for rule in rules:
                print(f"  {rule.id}  {rule.description}")
            if unprotected:
                print(f"\nNo enforced rule at all: {', '.join(unprotected)}")
        return 0

    with worker:
        if not args.json:
            print(f"Running your tests with each of {len(rules)} rules removed in turn...")
        verdicts = audit(worker, args.tests, rules)
        report["verdicts"] = [asdict(v) for v in verdicts]
        report["tests_start_other_processes"] = worker.spawned
        remaining = sum(v.status != CAUGHT for v in verdicts)
        if not args.json:
            _print_verdicts(verdicts)
            if worker.spawned:
                print("Note: your tests start other Python processes. Rules are not removed "
                      "there,\nso a rule marked MISSED may in fact be tested. Check those by hand.")
            if unprotected:
                print(f"No enforced rule at all: {', '.join(unprotected)}")
        if args.command == "fix":
            fixed = report["fix"] = _fix(args, worker, rules, verdicts)
            remaining -= len(fixed["written"])
            if not args.json:
                if fixed["output"]:
                    print(f"\nWrote {len(fixed['written'])} proven tests to {fixed['output']}")
                for rule_id, reason in fixed["unsolved"].items():
                    print(f"  UNSOLVED {rule_id}: {reason}")
    if args.json:
        print(json.dumps(report, indent=2))
    return 1 if remaining else 0
