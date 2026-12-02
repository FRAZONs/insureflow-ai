"""The agent loop: model proposes, harness validates / authorizes / confirms / executes / audits (ARCHITECTURE §8)."""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Iterator
from typing import Any

from flask import g, has_request_context

from app import store
from app.models import Conversation
from insureflow_common.auth import Principal
from providers.base import Provider, ProviderError

from . import audit, confirmations, guard, permissions
from .context import LIFETIME_FACTOR, build_history, build_system
from .executor import Executor
from .registry import Registry
from .types import CONFIRM, ArgError, ToolContext, ToolResult
from .validator import RepairTracker, validate_args

log = logging.getLogger(__name__)

Event = tuple[str, dict[str, Any]]

LIMIT_TEXT = (
    "I reached the maximum number of steps for one message. Here is what I have so far; please ask again to continue."
)
GIVE_UP_TEXT = (
    "I wasn't able to put together a valid request for that. Could you rephrase or give me a bit more detail?"
)
EMPTY_TEXT = "I'm sorry, I couldn't produce an answer for that. Please try rephrasing."


def with_rupees(obj: Any) -> Any:
    """Add a pre-formatted ``rupees`` string next to every INR money object (amount in paise).

    Models misread paise as rupees (a 100x error the output guard then has to remove); giving them the
    converted figure avoids it. The grounding check still uses the raw tool data, so nothing new is trusted.
    """
    from tools.common import inr

    if isinstance(obj, dict):
        out = {k: with_rupees(v) for k, v in obj.items()}
        amount = obj.get("amount")
        if obj.get("currency") == "INR" and isinstance(amount, int) and not isinstance(amount, bool):
            out["rupees"] = inr(amount).lstrip("₹")
        return out
    if isinstance(obj, list | tuple):
        return [with_rupees(v) for v in obj]
    return obj


def wrap_tool_result(tool: str, payload: dict[str, Any]) -> str:
    """Tool output is untrusted data: delimited, and unable to close its own delimiter."""
    body = json.dumps(with_rupees(payload), ensure_ascii=True, separators=(",", ":")).replace("</", "<\\/")
    return f'<tool_result untrusted="true" tool="{tool}">{body}</tool_result>'


class AgentLoop:
    def __init__(
        self,
        provider: Provider,
        registry: Registry,
        executor: Executor,
        *,
        max_steps: int = 6,
        confirm_ttl: int = 300,
        token_budget: int = 6000,
        retriever: Any = None,
    ):
        self.provider = provider
        self.registry = registry
        self.executor = executor
        self.max_steps = max_steps
        self.confirm_ttl = confirm_ttl
        self.token_budget = token_budget
        self.retriever = retriever

    # ------------------------------------------------------------------ public
    def run_turn(self, principal: Principal, conversation: Conversation, user_text: str) -> Iterator[Event]:
        history, history_cards, total_tokens = build_history(conversation.id, self.token_budget)
        if total_tokens > self.token_budget * LIFETIME_FACTOR:
            yield (
                "error",
                {"code": "BUDGET_EXCEEDED", "message": "This conversation is too long. Please start a new one."},
            )
            yield "done", {}
            return
        request_id = getattr(g, "request_id", None) if has_request_context() else None
        ctx = ToolContext(principal.sub, principal.role, principal.token, self.executor, request_id, self.retriever)
        system = build_system(principal.role)
        messages = [*history, {"role": "user", "content": user_text}]
        tool_schemas = self.registry.schemas_for_role(principal.role)
        turn_cards: list[dict[str, Any]] = []
        sources: list[Any] = list(history_cards)
        repairs = RepairTracker()
        steps = 0
        text = ""
        for _round in range(self.max_steps + 2):
            try:
                resp = self.provider.complete(system, messages, tool_schemas)
            except ProviderError as exc:
                log.warning("provider error", extra={"error_type": str(exc)})
                yield (
                    "error",
                    {"code": "PROVIDER_ERROR", "message": "The assistant is unavailable right now. Please try again."},
                )
                yield "done", {}
                return
            if not resp.tool_calls:
                text = resp.text
                break
            if steps >= self.max_steps:
                text = LIMIT_TEXT
                break
            messages.append(
                {
                    "role": "assistant",
                    "content": resp.text,
                    "tool_calls": [{"id": c.id, "name": c.name, "args": c.args} for c in resp.tool_calls],
                }
            )
            give_up = False
            for call in resp.tool_calls:
                call_id = call.id or uuid.uuid4().hex
                if steps >= self.max_steps:
                    payload = {
                        "ok": False,
                        "error": {"code": "TOOL_STEP_LIMIT", "message": "Too many tool calls in one turn."},
                    }
                    audit.record(
                        user_id=principal.sub,
                        role=principal.role,
                        tool=str(call.name),
                        args=call.args,
                        outcome="LIMIT",
                        conversation_id=conversation.id,
                    )
                else:
                    steps += 1
                    payload, ok_to_continue = yield from self._handle_call(
                        ctx,
                        principal,
                        conversation,
                        call_id,
                        call.name,
                        call.args,
                        repairs,
                        turn_cards,
                        sources,
                        user_text,
                        history_cards,
                    )
                    give_up = give_up or not ok_to_continue
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "name": call.name,
                        "content": wrap_tool_result(str(call.name), payload),
                        "result": payload,
                    }
                )
            if give_up:
                text = GIVE_UP_TEXT
                break
        else:
            text = LIMIT_TEXT
        text = text.strip() or ("Here is what I found." if turn_cards else EMPTY_TEXT)
        result = guard.finalize(text, turn_cards, sources, user_text=user_text, user_sub=principal.sub)
        msg = store.add_message(conversation, "assistant", result.text, turn_cards, result.disclaimer)
        yield "message", {**store.assistant_event_payload(msg), "disclaimer": result.disclaimer}
        yield "done", {}

    # ------------------------------------------------------------------ one tool call
    def _handle_call(
        self,
        ctx: ToolContext,
        principal: Principal,
        conversation: Conversation,
        call_id: str,
        name: Any,
        raw_args: Any,
        repairs: RepairTracker,
        turn_cards: list[dict[str, Any]],
        sources: list[Any],
        user_text: str,
        history_cards: list[dict[str, Any]],
    ) -> Iterator[Event]:
        """Handle one proposed call. Returns ``(payload_for_model, may_continue)``."""
        spec = self.registry.get(name)
        label = spec.label if spec else "Checking request…"
        tool_name = str(name)[:64]
        base = {"id": call_id, "tool": tool_name, "label": label}
        yield "tool_status", {**base, "state": "running", "summary": None}

        def _audit(outcome: str, **kw: Any) -> None:
            audit.record(
                user_id=principal.sub,
                role=principal.role,
                tool=tool_name,
                args=raw_args,
                outcome=outcome,
                conversation_id=conversation.id,
                hide=spec.audit_redact if spec else (),
                **kw,
            )

        decision = permissions.check(self.registry, principal.role, name)
        if decision.verdict == permissions.DENY:
            _audit("DENIED")
            yield "tool_status", {**base, "state": "error", "summary": "Not permitted"}
            return {
                "ok": False,
                "error": {"code": "TOOL_DENIED", "message": "That tool is not available to you."},
            }, True
        assert spec is not None

        errors = validate_args(spec.schema, raw_args)
        args: dict[str, Any] = {}
        if not errors:
            try:
                args = spec.prepare(raw_args)
            except ArgError as exc:
                errors = [{"field": "", "issue": str(exc)}]
        if errors:
            _audit("INVALID_ARGS")
            may_retry = repairs.record_invalid(tool_name)
            yield "tool_status", {**base, "state": "error", "summary": "Invalid arguments"}
            payload = {
                "ok": False,
                "error": {
                    "code": "INVALID_ARGUMENTS",
                    "message": "Fix the arguments and try again.",
                    "details": errors,
                },
            }
            return payload, may_retry

        if decision.verdict == permissions.NEEDS_CONFIRMATION:
            summary = spec.confirm_summary(args) if spec.confirm_summary else f"Run {spec.name}"
            summary += _quote_context(spec.name, args, history_cards, turn_cards)
            row = confirmations.create(principal.sub, conversation.id, spec.name, args, summary, self.confirm_ttl)
            _audit("PENDING_CONFIRMATION", confirmation_id=row.id)
            yield "tool_status", {**base, "state": "done", "summary": "Awaiting your confirmation"}
            yield (
                "confirmation_required",
                {
                    "action_id": str(row.id),
                    "tool": spec.name,
                    "summary": summary,
                    "args": audit.sanitize_args(args),
                    "expires_at": _iso(row.expires_at),
                },
            )
            payload = {
                "ok": True,
                "data": {
                    "status": "PENDING_USER_CONFIRMATION",
                    "note": "Not executed. The user must press Confirm in the UI; tell them nothing has happened yet.",
                },
            }
            return payload, True

        ctx_started = time.perf_counter()
        result = _safe_run(spec, ctx, args)
        latency = int((time.perf_counter() - ctx_started) * 1000)
        _audit("OK" if result.ok else "ERROR", status_code=result.status_code, latency_ms=latency)
        yield "tool_status", {**base, "state": "done" if result.ok else "error", "summary": result.summary}
        if result.ok and result.card:
            turn_cards.append(result.card)
        payload = result.model_payload()
        sources.append(payload.get("data") if result.ok else payload)
        return payload, True


def _safe_run(spec, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    try:
        return spec.run(ctx, args)
    except Exception:
        log.exception("tool crashed", extra={"tool": spec.name})
        return ToolResult(
            ok=False, error_code="TOOL_FAILED", error_message="The tool failed unexpectedly.", summary="Tool failed"
        )


def _iso(dt) -> str:
    from .sse import iso_z

    return iso_z(dt) or ""


def _quote_context(
    tool: str, args: dict[str, Any], history_cards: list[dict[str, Any]], turn_cards: list[dict[str, Any]]
) -> str:
    """Add the product and premium of the quote being applied for (harness-built, from earlier quote cards)."""
    if tool != "start_policy_application":
        return ""
    from tools.common import inr

    for card in [*turn_cards, *history_cards]:
        q = card.get("quote") if card.get("type") == "quote" else None
        if q and str(q.get("id", "")).lower() == args["quote_id"]:
            return (
                f" ({q.get('product_code')}, cover {inr(q['sum_insured']['amount'])}, "
                f"premium {inr(q['premium']['amount'])} for {q.get('term_years')} year(s))"
            )
    return ""


__all__ = ["CONFIRM", "AgentLoop", "wrap_tool_result"]
