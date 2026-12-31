"""pytest plugin: run a suite unchanged while one permission rule is missing."""

from __future__ import annotations

import functools
import importlib
from typing import Any

import pytest
from agents import Agent

from .errors import TargetError
from .rules import find_rule, reachable_agents, split_target


class RuleRemover:
    def __init__(self, target: str, rule_id: str | None) -> None:
        self.target, self.rule_id = target, rule_id
        self.reached = False  # did any test run an agent holding the changed tool?
        self.asserted = False  # did a check fail, rather than a test merely crash?
        self._tools: list[Any] = []
        self._original: Any = None

    def _mutate(self, agent: Agent[Any]) -> Agent[Any]:
        try:
            rule = find_rule(agent, self.rule_id or "")
        except TargetError:
            # A factory called twice may reuse one tool, whose rule is then already gone.
            held = [t for a in reachable_agents(agent) for t in a.tools]
            if any(t is m for t in held for m in self._tools):
                return agent
            raise
        rule.remove()
        self._tools.append(rule.tool)
        return agent

    @pytest.hookimpl(tryfirst=True)
    def pytest_load_initial_conftests(self) -> None:
        """Runs before any conftest or test module can import the target."""
        if self.rule_id is None:
            return
        module_name, attr = split_target(self.target)
        module = importlib.import_module(module_name)
        value = getattr(module, attr)
        if isinstance(value, Agent):
            self._mutate(value)
        else:

            @functools.wraps(value)
            def factory(*args: Any, **kwargs: Any) -> Agent[Any]:
                return self._mutate(value(*args, **kwargs))

            setattr(module, attr, factory)

        original = self._original = Agent.get_all_tools
        plugin = self

        async def get_all_tools(self: Agent[Any], *args: Any, **kwargs: Any) -> Any:
            if any(t is m for t in self.tools for m in plugin._tools):
                plugin.reached = True
            return await original(self, *args, **kwargs)

        Agent.get_all_tools = get_all_tools  # type: ignore[method-assign]

    def pytest_exception_interact(self, call: Any) -> None:
        if call.excinfo.errisinstance((AssertionError, pytest.fail.Exception)):
            self.asserted = True

    def restore(self) -> None:
        if self._original is not None:
            Agent.get_all_tools = self._original  # type: ignore[method-assign]
