"""The kind of suite many agents ship with: it checks success, and one obvious limit."""

from support_agent import CONTEXTS

from guardgap.testing import attempt


def test_can_look_up_an_order():
    assert attempt("support_agent:support", "Support", "lookup_order", {"order_id": "A1"}).ran


def test_can_refund():
    assert attempt("support_agent:support", "Billing", "refund",
                   {"order_id": "A1", "amount": 20}, CONTEXTS["customer"]).ran


def test_huge_refund_is_blocked():
    assert not attempt("support_agent:support", "Billing", "refund",
                       {"order_id": "A1", "amount": 100000}, CONTEXTS["customer"]).ran
