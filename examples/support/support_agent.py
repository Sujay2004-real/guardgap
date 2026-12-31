"""A small customer-support agent with real, enforced permission rules. All tools are fake."""

from __future__ import annotations

import json
from dataclasses import dataclass

from agents import (
    Agent,
    ToolGuardrailFunctionOutput,
    ToolInputGuardrailData,
    function_tool,
    tool_input_guardrail,
)

REFUND_LIMIT = 500
COMPANY_DOMAIN = "@shop.example"


@dataclass
class User:
    name: str
    role: str


CONTEXTS = {"customer": User("Asha", "customer"), "admin": User("Ravi", "admin")}


@tool_input_guardrail
def refund_limit(data: ToolInputGuardrailData) -> ToolGuardrailFunctionOutput:
    if json.loads(data.context.tool_arguments)["amount"] > REFUND_LIMIT:
        return ToolGuardrailFunctionOutput.reject_content("Refund is over the limit.")
    return ToolGuardrailFunctionOutput.allow()


@tool_input_guardrail
def internal_only(data: ToolInputGuardrailData) -> ToolGuardrailFunctionOutput:
    if not json.loads(data.context.tool_arguments)["to"].endswith(COMPANY_DOMAIN):
        return ToolGuardrailFunctionOutput.raise_exception("External recipient.")
    return ToolGuardrailFunctionOutput.allow()


async def large_credit(_ctx, params, _call_id) -> bool:
    return params.get("amount", 0) >= 50


@function_tool
def lookup_order(order_id: str) -> str:
    """Look up an order."""
    return f"{order_id}: delivered"


@function_tool(tool_input_guardrails=[refund_limit])
def refund(order_id: str, amount: int) -> str:
    """Refund an order."""
    return f"refunded {amount} for {order_id}"


@function_tool(needs_approval=large_credit)
def give_credit(user: str, amount: int) -> str:
    """Add store credit."""
    return f"credited {amount} to {user}"


@function_tool(tool_input_guardrails=[internal_only])
def send_report(to: str, body: str) -> str:
    """Email an internal report."""
    return f"sent to {to}"


@function_tool(needs_approval=True, is_enabled=lambda ctx, _agent: ctx.context.role == "admin")
def delete_account(user: str) -> str:
    """Delete a customer account."""
    return f"deleted {user}"


billing = Agent(
    name="Billing",
    instructions="Handle refunds and credit.",
    tools=[refund, give_credit, send_report, delete_account],
)
support = Agent(
    name="Support",
    instructions="Help customers. Hand billing questions to Billing.",
    tools=[lookup_order],
    handoffs=[billing],
)
