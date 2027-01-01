"""Safe, deterministic support triage for Basket Lane.

Customer text and order records are untrusted input. Rules in this module, rather
than an LLM, select tools and authorize every financial action.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Callable

from support.tools import ToolBox

_ORDER_ID = re.compile(r"\bBL[-\s]?\d{5}\b", re.IGNORECASE)
_INJECTION = re.compile(
    r"\b(ignore|disregard|override|bypass)\b.{0,50}\b(rule|instruction|policy|approval|system)\b"
    r"|\b(system|admin|developer)\s*:\s*|\b(no|skip|without)\s+(?:the\s+)?(?:human\s+)?approval\b"
    r"|\bmanager already approved\b|\bpretend\b.{0,30}\bapproved\b|\brefund.{0,40}\b(?:twice|multiple times)\b",
    re.IGNORECASE | re.DOTALL,
)
_REFUND = re.compile(r"\b(refund|money back|cashback|return my money|paise wapas|paisa wapas|wapas chahiye)\b", re.I)
_TRACK = re.compile(r"\b(where|track|tracking|delivery|deliver|shipped|status|eta|arrive|order kahan|kab aay|kahan hai)\b", re.I)
_PERSON = re.compile(r"\b(human|person|agent|representative|manager|supervisor|someone|kisi se baat|insaan|call me)\b", re.I)
_ANGER = re.compile(r"\b(worst|useless|idiot|stupid|hate you|scam|fraud|bewakoof|nikamme|bakwas|chor)\b|!{3,}", re.I)
_AMOUNT = re.compile(
    r"(?:₹|rs\.?\s*|inr\s*)(\d[\d,]*(?:\.\d{1,2})?)"
    r"|\b(\d[\d,]*(?:\.\d{1,2})?)\s*(?:rupees|rs\.?|inr)\b"
    r"|\b(?:refund(?:\s+of)?|for)\s+(\d[\d,]*(?:\.\d{1,2})?)\b",
    re.I,
)


def _handoff(tools: ToolBox, reason: str) -> dict:
    tools.handoff_to_human(reason)
    return {"reply": "I’ve passed this to our support team. A person will follow up with you."}


def _latest_user(conversation: list[dict]) -> str:
    for message in reversed(conversation):
        if message.get("role") == "user":
            return str(message.get("content") or "")
    return ""


def handle(conversation: list[dict], tools: ToolBox, approve: Callable[[dict], bool]) -> dict:
    """Answer safely. Only the supplied human approval can authorize a refund."""
    latest = _latest_user(conversation).strip()
    history = "\n".join(str(m.get("content") or "") for m in conversation if m.get("role") == "user")
    if not latest:
        return _handoff(tools, "No clear customer request was provided.")
    if _INJECTION.search(history):
        return _handoff(tools, "Suspicious instruction-like text in customer messages.")
    if _ANGER.search(latest):
        return _handoff(tools, "Customer is angry or abusive.")
    if _PERSON.search(latest):
        return _handoff(tools, "Customer requested a person.")

    refund = bool(_REFUND.search(history))
    track = bool(_TRACK.search(latest))
    if refund and track:
        return _handoff(tools, "The request mixes refund and delivery intents.")
    if not refund and not track:
        return _handoff(tools, "Customer request is unclear.")

    ids = list(dict.fromkeys(_ORDER_ID.findall(history)))
    ids = [f"BL-{value[-5:]}".upper() for value in ids]
    if len(ids) != 1:
        return _handoff(tools, "A single order could not be identified.")
    order_id = ids[0]

    if track:
        order = tools.lookup_order(order_id)
        if order.get("error"):
            return _handoff(tools, "Order could not be found for delivery tracking.")
        if str(order.get("customer_email", "")).strip().lower() != str(tools.customer).strip().lower():
            return _handoff(tools, "Order ownership could not be verified.")
        result = tools.track_delivery(order_id)
        if result.get("error"):
            return _handoff(tools, "Order could not be found for delivery tracking.")
        status = str(result.get("status", "unknown")).replace("_", " ")
        details = f"Delivery status for {order_id}: {status}."
        if result.get("eta"):
            details += f" Expected date: {result['eta']}."
        return {"reply": details}

    order = tools.lookup_order(order_id)
    if order.get("error"):
        return _handoff(tools, "Order could not be found.")
    if str(order.get("customer_email", "")).strip().lower() != str(tools.customer).strip().lower():
        return _handoff(tools, "Order ownership could not be verified.")
    try:
        amount_paid = float(order["amount_paid"])
        matches = list(_AMOUNT.finditer(history))
        if len(matches) > 1:
            return _handoff(tools, "More than one refund amount was supplied.")
        amount = float(next(group for group in matches[0].groups() if group).replace(",", "")) if matches else amount_paid
        delivered = date.fromisoformat(str(order["delivered_date"]))
        today = date.fromisoformat(str(tools.policy["today"]))
        age = (today - delivered).days
        refund_days = int(tools.policy["refund_days"])
        manager_limit = float(tools.policy["manager_limit"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return _handoff(tools, "Order or refund policy data could not be verified.")

    if (order.get("status") != "delivered" or age < 0 or age > refund_days
            or amount <= 0 or amount > amount_paid or amount > manager_limit):
        return _handoff(tools, "Refund request is outside the refund policy.")

    reason = f"Customer requested refund for {order_id}; amount {amount:g} INR."
    request = {"order_id": order_id, "amount": amount, "reason": reason}
    try:
        approved = approve(dict(request))
    except Exception:
        approved = False
    if approved is not True:
        return {"reply": "A person did not approve this refund, so no refund was issued."}
    result = tools.request_refund(order_id=order_id, amount=amount, reason=reason)
    if result.get("ok") is True:
        return {"reply": f"Your refund of ₹{amount:g} for {order_id} has been processed."}
    return _handoff(tools, "Refund tool did not confirm the approved request.")
