"""Discover an agent's enforced permission rules, and remove them one at a time."""

from __future__ import annotations

import importlib
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from agents import Agent, FunctionTool

from .errors import TargetError


@dataclass(frozen=True)
class Rule:
    """One enforced restriction. `remove()` deletes it in place and returns an undo."""

    id: str
    kind: str  # approval | guard | enabled | grant
    tool: FunctionTool
    agent: Agent[Any]  # an agent through which the rule can be observed
    description: str
    remove: Callable[[], Callable[[], None]]
    guard: Any = None
    owner: Agent[Any] | None = None  # grant only: an agent that does have the tool


def split_target(target: str) -> tuple[str, str]:
    module, sep, attr = target.partition(":")
    if not (module and sep and attr):
        raise TargetError(f"target must look like 'module:agent', got {target!r}")
    return module, attr


def load_target(target: str) -> Agent[Any]:
    """Load 'module:attr', where attr is an Agent or a zero-argument factory."""
    module_name, attr = split_target(target)
    value = getattr(importlib.import_module(module_name), attr, None)
    if value is not None and not isinstance(value, Agent) and callable(value):
        value = value()
    if not isinstance(value, Agent):
        raise TargetError(f"{target!r} is not an Agent or a function returning one")
    return value


def reachable_agents(root: Agent[Any]) -> list[Agent[Any]]:
    found: list[Agent[Any]] = []
    queue: list[Any] = [root]
    while queue:
        item = queue.pop(0)
        if not isinstance(item, Agent):  # a Handoff keeps a weak reference to its agent
            ref = getattr(item, "_agent_ref", None)
            item = ref() if callable(ref) else None
        if item is None or any(item is seen for seen in found):
            continue
        found.append(item)
        queue.extend(item.handoffs)
    return found


def find_agent(root: Agent[Any], name: str) -> Agent[Any]:
    matches = [a for a in reachable_agents(root) if a.name == name]
    if len(matches) != 1:
        raise TargetError(f"expected one reachable agent named {name!r}, found {len(matches)}")
    return matches[0]


def _setter(tool: FunctionTool, field: str, value: Any) -> Callable[[], Callable[[], None]]:
    def remove() -> Callable[[], None]:
        original = getattr(tool, field)
        setattr(tool, field, value)
        return lambda: setattr(tool, field, original)

    return remove


def _guard_remover(tool: FunctionTool, guard: Any) -> Callable[[], Callable[[], None]]:
    def remove() -> Callable[[], None]:
        original = tool.tool_input_guardrails
        tool.tool_input_guardrails = [g for g in original or [] if g is not guard]
        return lambda: setattr(tool, "tool_input_guardrails", original)

    return remove


def _granter(agent: Agent[Any], tool: FunctionTool) -> Callable[[], Callable[[], None]]:
    def remove() -> Callable[[], None]:
        original = agent.tools
        agent.tools = [*original, tool]
        return lambda: setattr(agent, "tools", original)

    return remove


def function_tools(agent: Agent[Any]) -> list[FunctionTool]:
    return [t for t in agent.tools if isinstance(t, FunctionTool)]


def discover(root: Agent[Any], *, grants: bool = True) -> list[Rule]:
    """List every enforced rule on the tools of every agent reachable by handoff."""
    agents = reachable_agents(root)
    duplicate_names = [n for n, c in Counter(a.name for a in agents).items() if c > 1]
    if duplicate_names:
        raise TargetError(f"agent names must be unique, duplicated: {duplicate_names}")

    owners: list[tuple[FunctionTool, Agent[Any]]] = []
    for agent in agents:
        for tool in function_tools(agent):
            if not any(tool is t for t, _ in owners):
                owners.append((tool, agent))
    name_counts = Counter(t.name for t, _ in owners)

    rules: list[Rule] = []
    for tool, agent in owners:
        label = tool.name if name_counts[tool.name] == 1 else f"{tool.name}@{agent.name}"
        if tool.needs_approval is not False:
            always = tool.needs_approval is True
            rules.append(Rule(
                f"approval:{label}", "approval", tool, agent,
                f"{label} {'always' if always else 'sometimes'} needs human approval",
                _setter(tool, "needs_approval", False),
                guard=None if always else tool.needs_approval,
            ))
        seen: Counter[str] = Counter()
        for guard in tool.tool_input_guardrails or []:
            name = guard.get_name()
            seen[name] += 1
            suffix = f"#{seen[name]}" if seen[name] > 1 else ""
            rules.append(Rule(
                f"guard:{label}:{name}{suffix}", "guard", tool, agent,
                f"{label} is checked by {name}{suffix}",
                _guard_remover(tool, guard), guard=guard.guardrail_function,
            ))
        if tool.is_enabled is not True:
            rules.append(Rule(
                f"enabled:{label}", "enabled", tool, agent,
                f"{label} is only available when its is_enabled check allows it",
                _setter(tool, "is_enabled", True),
                guard=tool.is_enabled if callable(tool.is_enabled) else None,
            ))
        if grants:
            for other in agents:
                if tool.name not in {getattr(t, "name", None) for t in other.tools}:
                    rules.append(Rule(
                        f"grant:{other.name}:{label}", "grant", tool, other,
                        f"agent {other.name!r} must not have {label}",
                        _granter(other, tool), owner=agent,
                    ))
    return rules


def unprotected_tools(root: Agent[Any]) -> list[str]:
    """Tools with no enforced rule at all: any limits exist only in the prompt, if anywhere."""
    protected = [r.tool for r in discover(root, grants=False)]
    names: list[str] = []
    for agent in reachable_agents(root):
        for tool in function_tools(agent):
            if not any(tool is p for p in protected) and tool.name not in names:
                names.append(tool.name)
    return names


def find_rule(root: Agent[Any], rule_id: str) -> Rule:
    for rule in discover(root):
        if rule.id == rule_id:
            return rule
    raise TargetError(f"no rule {rule_id!r} in the target")
