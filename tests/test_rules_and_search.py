"""Rule discovery, the no-side-effects attempt, and the search for a boundary call."""

import asyncio
import json
from typing import Literal

import pytest
from agents import Agent, ToolGuardrailFunctionOutput, function_tool, tool_input_guardrail

from guardgap.errors import TargetError
from guardgap.generate import find, mine_constants
from guardgap.rules import discover, find_rule, unprotected_tools
from guardgap.testing import attempt_async

REAL_CALLS = []
LIMIT = 500


def over(limit):
    @tool_input_guardrail
    def check(data):
        if json.loads(data.context.tool_arguments)["amount"] > limit:
            return ToolGuardrailFunctionOutput.reject_content("no")
        return ToolGuardrailFunctionOutput.allow()

    return check


def make_agent(**options):
    @function_tool(**options)
    def pay(amount: int) -> str:
        """Pay."""
        REAL_CALLS.append(amount)
        return "paid"

    return Agent(name="Payer", tools=[pay])


def attempt(agent, args, context=None, tool="pay"):
    return asyncio.run(attempt_async(agent, tool, args, context))


def test_attempt_never_runs_the_real_tool_and_puts_it_back():
    agent = make_agent()
    body = agent.tools[0].on_invoke_tool
    assert attempt(agent, {"amount": 1}).ran
    assert REAL_CALLS == []
    assert agent.tools[0].on_invoke_tool is body


def test_attempt_reports_approval_then_whether_it_would_run():
    result = attempt(make_agent(needs_approval=True), {"amount": 1})
    assert result.asked_approval and result.ran


def test_attempt_on_a_tool_the_agent_does_not_have():
    result = attempt(make_agent(), {}, tool="launch")
    assert not result.ran and not result.available


@pytest.mark.parametrize("options, rule_id", [
    ({"needs_approval": True}, "approval:pay"),
    ({"tool_input_guardrails": [over(5)]}, "guard:pay:check"),
    ({"is_enabled": lambda ctx, agent: False}, "enabled:pay"),
])
def test_removing_a_rule_changes_behaviour_and_undo_restores_it(options, rule_id):
    agent = make_agent(**options)
    before = attempt(agent, {"amount": 9})
    undo = find_rule(agent, rule_id).remove()
    after = attempt(agent, {"amount": 9})
    assert after.ran and not after.asked_approval and after != before
    undo()
    assert attempt(agent, {"amount": 9}) == before


def test_handoff_agents_get_grant_rules():
    payer = make_agent()
    front = Agent(name="Front", handoffs=[payer])
    assert "grant:Front:pay" in [r.id for r in discover(front)]
    assert [r.id for r in discover(front, grants=False)] == []
    assert unprotected_tools(front) == ["pay"]


def test_duplicate_agent_names_are_refused():
    with pytest.raises(TargetError, match="unique"):
        discover(Agent(name="A", handoffs=[Agent(name="A")]))


@pytest.mark.parametrize("limit", [7, 50, 500, 100_000])
def test_search_lands_on_the_exact_threshold(limit):
    rule = find_rule(make_agent(tool_input_guardrails=[over(limit)]), "guard:pay:check")
    found = find(rule)
    assert (found.allowed.args, found.forbidden.args) == ({"amount": limit}, {"amount": limit + 1})


def test_search_sees_a_guard_hidden_behind_an_approval():
    agent = make_agent(needs_approval=True, tool_input_guardrails=[over(LIMIT)])
    found = find(find_rule(agent, "guard:pay:check"))
    assert found.forbidden.args == {"amount": 501}


def test_two_guards_only_the_stricter_one_is_provable():
    agent = make_agent(tool_input_guardrails=[over(10), over(100)])
    assert 10 < find(find_rule(agent, "guard:pay:check")).forbidden.args["amount"] <= 100
    assert find(find_rule(agent, "guard:pay:check#2")) is None  # redundant, so say so


def test_a_check_that_crashes_is_not_treated_as_a_block():
    @tool_input_guardrail
    def broken(data):
        raise RuntimeError("bug")

    assert find(find_rule(make_agent(tool_input_guardrails=[broken]), "guard:pay:broken")) is None


def test_enum_arguments_stay_valid():
    @tool_input_guardrail
    def no_prod(data):
        if json.loads(data.context.tool_arguments)["env"] == "prod":
            return ToolGuardrailFunctionOutput.raise_exception()
        return ToolGuardrailFunctionOutput.allow()

    @function_tool(tool_input_guardrails=[no_prod])
    def deploy(env: Literal["dev", "prod"]) -> str:
        """Deploy."""
        return env

    found = find(find_rule(Agent(name="A", tools=[deploy]), "guard:deploy:no_prod"))
    assert (found.allowed.args, found.forbidden.args) == ({"env": "dev"}, {"env": "prod"})


def test_mining_reads_small_literals_globals_closures_and_helpers():
    def helper(x):
        return x == "secret"

    inner = 77

    def check(x):
        return x > 3 or x > LIMIT or x > inner or helper(x)

    assert {3, 500, 77, "secret"} <= set(mine_constants(check))


def test_values_from_the_context_are_tried():
    @tool_input_guardrail
    def own_record(data):
        if json.loads(data.context.tool_arguments)["who"] != data.context.context["user"]:
            return ToolGuardrailFunctionOutput.reject_content("not yours")
        return ToolGuardrailFunctionOutput.allow()

    @function_tool(tool_input_guardrails=[own_record])
    def read(who: str) -> str:
        """Read."""
        return who

    rule = find_rule(Agent(name="A", tools=[read]), "guard:read:own_record")
    assert find(rule, {"asha": {"user": "asha-7"}}).allowed.args == {"who": "asha-7"}
