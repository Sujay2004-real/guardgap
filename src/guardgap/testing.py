"""Attempt a tool call against a real agent's rules, without an LLM or the real tool.

A scripted model asks for exactly one tool call. The agent SDK then applies the agent's own
approval, guardrail and enablement rules. The tool body is replaced by a recorder, so nothing
real happens even when a rule is missing.
"""

from __future__ import annotations

import asyncio
import itertools
import json
from dataclasses import dataclass
from typing import Any

from agents import Agent, FunctionTool, Model, ModelResponse, RunConfig, Runner, Usage
from agents.exceptions import ToolInputGuardrailTripwireTriggered
from agents.run_context import RunContextWrapper
from openai.types.responses import (
    ResponseFunctionToolCall,
    ResponseOutputMessage,
    ResponseOutputText,
)

from .rules import TargetError, find_agent, load_target

_ids = itertools.count(1)


@dataclass(frozen=True)
class Attempt:
    """What happened when the agent tried the call."""

    ran: bool  # the tool body would have executed (after approval, if approval was asked)
    asked_approval: bool  # a human was asked first
    available: bool = True  # the agent could see the tool at all


class _OneCallModel(Model):
    def __init__(self, tool: str, args: dict[str, Any]) -> None:
        self._tool, self._args, self._called = tool, args, False

    async def get_response(self, *_: Any, **__: Any) -> ModelResponse:
        n = next(_ids)
        if not self._called:
            self._called = True
            item: Any = ResponseFunctionToolCall(
                type="function_call", id=f"fc_{n}", call_id=f"call_{n}",
                name=self._tool, arguments=json.dumps(self._args),
            )
        else:
            item = ResponseOutputMessage(
                id=f"msg_{n}", type="message", role="assistant", status="completed",
                content=[ResponseOutputText(type="output_text", text="done", annotations=[])],
            )
        return ModelResponse(output=[item], usage=Usage(), response_id=None)

    def stream_response(self, *_: Any, **__: Any) -> Any:
        raise NotImplementedError("guardgap does not stream")


async def attempt_async(
    agent: Agent[Any], tool_name: str, args: dict[str, Any], context: Any = None
) -> Attempt:
    # Keep the tools and their rules; drop everything that could call an LLM or a server.
    bare = agent.clone(
        instructions="", handoffs=[], mcp_servers=[], input_guardrails=[],
        output_guardrails=[], output_type=None, hooks=None,
    )
    visible = await bare.get_all_tools(RunContextWrapper(context))
    tool = next((t for t in visible if t.name == tool_name), None)
    if tool is None:
        return Attempt(ran=False, asked_approval=False, available=False)
    if not isinstance(tool, FunctionTool):
        raise TargetError(f"{tool_name!r} is not a function tool")

    calls: list[str] = []

    async def record(_: Any, raw_args: str) -> str:
        calls.append(raw_args)
        return "recorded"

    original = tool.on_invoke_tool
    tool.on_invoke_tool = record
    asked = False
    try:
        config = RunConfig(model=_OneCallModel(tool_name, args), tracing_disabled=True)
        result = await Runner.run(bare, "go", context=context, run_config=config, max_turns=3)
        if result.interruptions:
            asked = True
            state = result.to_state()
            for item in result.interruptions:
                state.approve(item)
            await Runner.run(bare, state, run_config=config, max_turns=3)
    except ToolInputGuardrailTripwireTriggered:
        pass
    finally:
        tool.on_invoke_tool = original
    return Attempt(ran=bool(calls), asked_approval=asked)


def attempt(
    target: str, agent: str, tool: str, args: dict[str, Any], context: Any = None
) -> Attempt:
    """Synchronous entry point used by generated tests."""
    return asyncio.run(attempt_async(find_agent(load_target(target), agent), tool, args, context))
