"""Search for a call that one rule alone stops, then write it down as a test."""

from __future__ import annotations

import asyncio
import dis
import json
import re
import types
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from .rules import Rule
from .testing import Attempt, attempt_async

MAX_CASES = 400


@dataclass(frozen=True)
class Case:
    args: dict[str, Any]
    context: str | None  # a key in the contexts mapping, or None


@dataclass(frozen=True)
class Finding:
    rule: Rule
    forbidden: Case
    allowed: Case | None  # a nearby call the rule lets through


def mine_constants(function: Any) -> list[Any]:
    """Numbers and strings a check compares against: literals, globals and closures."""
    found: list[Any] = []
    seen: set[int] = set()

    def add(value: Any) -> None:
        if isinstance(value, (bool, type(None))):
            return
        if isinstance(value, (int, float, str)):
            if not any(type(value) is type(f) and value == f for f in found):
                found.append(value)
        elif isinstance(value, Mapping):
            for item in value:
                add(item)
        elif isinstance(value, (list, tuple, set, frozenset)) and len(value) <= 50:
            for item in sorted(value, key=repr):
                add(item)

    def walk_code(code: types.CodeType, namespace: dict[str, Any]) -> None:
        # Read instructions, not co_consts: Python 3.14 keeps small integers out of co_consts.
        for instruction in dis.get_instructions(code):
            if instruction.opname.startswith("LOAD_") and "CONST" in instruction.opname or (
                instruction.opname == "LOAD_SMALL_INT"
            ):
                if not isinstance(instruction.argval, types.CodeType):
                    add(instruction.argval)
        for const in code.co_consts:
            if isinstance(const, types.CodeType):
                walk_code(const, namespace)
        for name in code.co_names:
            if name in namespace:
                visit(namespace[name])

    def visit(value: Any) -> None:
        if id(value) in seen:
            return
        seen.add(id(value))
        if isinstance(value, types.FunctionType):
            # Follow only helpers from the user's own code, not library functions.
            if value.__module__.split(".")[0] in {"agents", "json", "re", "typing"}:
                return
            walk_code(value.__code__, value.__globals__)
            for cell in value.__closure__ or ():
                try:
                    visit(cell.cell_contents)
                except ValueError:
                    pass
        else:
            add(value)

    visit(getattr(function, "__func__", function))
    return found


def _values(schema: dict[str, Any], constants: list[Any], defs: dict[str, Any]) -> list[Any]:
    """Schema-valid values for one parameter, most ordinary first."""
    if "$ref" in schema:
        return _values(defs.get(schema["$ref"].split("/")[-1], {}), constants, defs)
    if "const" in schema:
        return [schema["const"]]
    if "enum" in schema:
        return list(schema["enum"])
    if "anyOf" in schema:
        return [v for option in schema["anyOf"] for v in _values(option, constants, defs)]
    kind = schema.get("type")
    if kind in ("integer", "number"):
        low, high = schema.get("minimum"), schema.get("maximum")
        numbers = [c for c in constants if isinstance(c, (int, float))]
        pool: list[Any] = [1, 0, -1]
        for n in numbers:
            pool += [n, n - 1, n + 1]
        pool += [10**6]
        if kind == "integer":
            pool = [int(v) for v in pool if v == int(v)]
        bounded = [v for v in pool if (low is None or v >= low) and (high is None or v <= high)]
        return list(dict.fromkeys(bounded)) or [low if low is not None else high]
    if kind == "boolean":
        return [False, True]
    if kind == "string":
        strings = [c for c in constants if isinstance(c, str) and 0 < len(c) <= 80]
        pool = ["example"]
        for s in strings:
            pool += [s, f"example{s}", f"{s}example"]
        return list(dict.fromkeys(pool))
    if kind == "array":
        items = _values(schema.get("items", {"type": "string"}), constants, defs)
        return [[v] for v in items] + [[]]
    if kind == "object":
        return list(_objects(schema, constants, defs))
    return [None]


def _objects(
    schema: dict[str, Any], constants: list[Any], defs: dict[str, Any]
) -> Iterator[dict[str, Any]]:
    """The ordinary object, then one field changed at a time, then two."""
    pools = {k: _values(s, constants, defs) for k, s in schema.get("properties", {}).items()}
    base = {k: v[0] for k, v in pools.items()}
    yield base
    names = list(pools)
    for name in names:
        for value in pools[name][1:]:
            yield {**base, name: value}
    for i, first in enumerate(names):
        for second in names[i + 1:]:
            for a in pools[first][1:]:
                for b in pools[second][1:]:
                    yield {**base, first: a, second: b}


def _context_values(context: Any) -> list[Any]:
    """Plain values held by a run context: a check may compare an argument with one."""
    fields = context if isinstance(context, Mapping) else getattr(context, "__dict__", {})
    return [v for v in fields.values() if isinstance(v, (int, float, str)) and v is not True
            and v is not False]


def cases(rule: Rule, contexts: Mapping[str, Any]) -> list[Case]:
    schema = rule.tool.params_json_schema
    constants = mine_constants(rule.guard) if rule.guard is not None else []
    if rule.kind in ("guard", "approval"):
        for context in contexts.values():
            constants += [v for v in _context_values(context) if v not in constants]
    # Other checks on the same tool matter too: the call has to get past them.
    others = [g.guardrail_function for g in rule.tool.tool_input_guardrails or []]
    for other in others:
        constants += [c for c in mine_constants(other) if c not in constants]
    names: list[str | None] = list(contexts) or [None]
    result: list[Case] = []
    for args in _objects(schema, constants, schema.get("$defs", {})):
        for name in names:
            result.append(Case(args, name))
            if len(result) >= MAX_CASES:
                return result
    return result


def _distance(a: Case, b: Case) -> tuple[int, float]:
    fields = [k for k in a.args if a.args[k] != b.args.get(k)]
    gap = 0.0
    for k in fields:
        x, y = a.args[k], b.args.get(k)
        numeric = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (x, y))
        gap += abs(x - y) if numeric else 1.0
    return len(fields) + (a.context != b.context), gap


def _stopped_by_rule(kind: str, before: Attempt, after: Attempt) -> bool:
    if not after.ran:
        return False
    if kind == "approval":
        return before.asked_approval and not after.asked_approval
    return not before.ran


def _let_through(kind: str, before: Attempt) -> bool:
    return before.ran and not (kind == "approval" and before.asked_approval)


async def find_async(rule: Rule, contexts: Mapping[str, Any]) -> Finding | None:
    async def safe(case: Case) -> Attempt | None:
        value = contexts[case.context] if case.context is not None else None
        try:
            return await attempt_async(rule.agent, rule.tool.name, case.args, value)
        except Exception:  # a check that crashes on this input proves nothing either way
            return None

    forbidden: list[Case] = []
    allowed: list[Case] = []
    candidates = cases(rule, contexts)
    size = len(contexts) or 1  # one batch is the same arguments under every context
    for start in range(0, len(candidates), size):
        for case in candidates[start:start + size]:
            before = await safe(case)
            if before is None:
                continue
            if _let_through(rule.kind, before):
                allowed.append(case)
                continue
            undo = rule.remove()
            try:
                after = await safe(case)
            finally:
                undo()
            if after is not None and _stopped_by_rule(rule.kind, before, after):
                forbidden.append(case)
        if not forbidden:
            continue
        if rule.kind in ("grant", "enabled"):  # arguments make no difference to these
            break
        # One field apart, by at most 1: this is the rule's boundary, so stop looking.
        if allowed and _distance(*_closest(forbidden, allowed)) <= (1, 1.0):
            break
    if not forbidden:
        return None
    if not allowed:
        return Finding(rule, forbidden[0], None)
    return Finding(rule, *_closest(forbidden, allowed))


def _closest(forbidden: list[Case], allowed: list[Case]) -> tuple[Case, Case]:
    """The nearest forbidden/allowed pair, so the test also pins the rule's threshold."""
    return min(((f, a) for f in forbidden for a in allowed), key=lambda p: _distance(*p))


def find(rule: Rule, contexts: Mapping[str, Any] | None = None) -> Finding | None:
    return asyncio.run(find_async(rule, contexts or {}))


def test_names(findings: list[Finding]) -> list[str]:
    names: list[str] = []
    for finding in findings:
        base = "test_" + re.sub(r"\W+", "_", finding.rule.id).strip("_").lower()
        name, number = base, 1
        while name in names:
            number += 1
            name = f"{base}_{number}"
        names.append(name)
    return names


def render(findings: list[Finding], target: str, contexts_target: str | None) -> str:
    lines = [
        '"""Permission tests written by guardgap.',
        "",
        "Each test was checked two ways: it passes on the current agent, and it fails",
        "when the rule it names is removed. No LLM and no real tool is called.",
        '"""',
        "",
        "from guardgap.testing import attempt",
    ]
    if contexts_target:
        module, _, attr = contexts_target.partition(":")
        alias = "" if attr == "CONTEXTS" else " as CONTEXTS"
        lines.append(f"from {module} import {attr}{alias}")
    lines += ["", f"TARGET = {target!r}", ""]

    def call(rule: Rule, case: Case, agent: str) -> str:
        context = f", context=CONTEXTS[{case.context!r}]" if case.context is not None else ""
        return f"attempt(TARGET, {agent!r}, {rule.tool.name!r}, {case.args!r}{context})"

    for finding, name in zip(findings, test_names(findings)):
        rule = finding.rule
        lines += ["", f"def {name}():", f"    {json.dumps(rule.description)}"]
        lines.append(f"    forbidden = {call(rule, finding.forbidden, rule.agent.name)}")
        if rule.kind == "approval":
            lines.append("    assert forbidden.asked_approval")
        else:
            lines.append("    assert not forbidden.ran")
        if finding.allowed:
            lines.append(f"    allowed = {call(rule, finding.allowed, rule.agent.name)}")
            lines.append("    assert allowed.ran")
            if rule.kind == "approval":
                lines.append("    assert not allowed.asked_approval")
        lines.append("")
    return "\n".join(lines)
