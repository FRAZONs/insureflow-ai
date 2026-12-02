"""Assistant endpoints under /api/agent (FR-AI-01..12)."""

from __future__ import annotations

import logging
import uuid

from flask import Response, current_app, g, stream_with_context
from flask_smorest import Blueprint
from prompts import suggested_prompts
from sqlalchemy import select

from app import store
from app.extensions import db
from app.models import Conversation
from app.schemas import (
    ConfirmResponseSchema,
    ConversationCreatedSchema,
    ConversationDetailSchema,
    ConversationPageSchema,
    InfoSchema,
    MessageInSchema,
    RejectResponseSchema,
)
from harness import actions, ratelimit
from harness.sse import format_event, iso_z
from insureflow_common.auth import current_principal, require_roles
from insureflow_common.pagination import PageQuerySchema, paginate

log = logging.getLogger(__name__)

blp = Blueprint("agent", __name__, url_prefix="/api/agent", description="InsureFlow AI assistant")
ROLES = ("CLIENT", "AGENT", "ADMIN")


def _runtime():
    return current_app.extensions["agent_runtime"]


@blp.route("/info", methods=["GET"])
@require_roles(*ROLES)
@blp.response(200, InfoSchema)
def info():
    rt = _runtime()
    role = current_principal().role
    return {
        "mode": rt.mode,
        "provider": rt.provider.name,
        "model": rt.provider.model,
        "suggested_prompts": suggested_prompts(role),
        "tools": [{"name": s.name, "tier": s.tier} for s in rt.registry.for_role(role)],
    }


@blp.route("/conversations", methods=["POST"])
@require_roles(*ROLES)
@blp.response(201, ConversationCreatedSchema)
def create_conversation():
    conv = Conversation(id=uuid.uuid4(), user_id=current_principal().sub)
    db.session.add(conv)
    db.session.commit()
    return {"id": str(conv.id), "title": None, "created_at": iso_z(conv.created_at)}


@blp.route("/conversations", methods=["GET"])
@require_roles(*ROLES)
@blp.arguments(PageQuerySchema, location="query")
@blp.response(200, ConversationPageSchema)
def list_conversations(query):
    stmt = (
        select(Conversation)
        .where(Conversation.user_id == current_principal().sub)
        .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
    )
    page = paginate(db.session, stmt, query["page"], query["per_page"])
    page["items"] = [{"id": str(c.id), "title": c.title, "updated_at": iso_z(c.updated_at)} for c in page["items"]]
    return page


@blp.route("/conversations/<uuid:conversation_id>", methods=["GET"])
@require_roles(*ROLES)
@blp.response(200, ConversationDetailSchema)
def get_conversation(conversation_id):
    conv = store.get_owned_conversation(conversation_id, current_principal().sub)
    from app.models import Message

    msgs = db.session.execute(
        select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at, Message.role.desc())
    ).scalars()
    return {
        "id": str(conv.id),
        "title": conv.title,
        "created_at": iso_z(conv.created_at),
        "messages": [store.message_dict(m) for m in msgs],
        "pending_actions": [
            {"action_id": str(p.id), "tool": p.tool, "summary": p.summary, "expires_at": iso_z(p.expires_at)}
            for p in store.pending_for(conv)
        ],
    }


@blp.route("/conversations/<uuid:conversation_id>", methods=["DELETE"])
@require_roles(*ROLES)
@blp.response(204)
def delete_conversation(conversation_id):
    conv = store.get_owned_conversation(conversation_id, current_principal().sub)
    db.session.delete(conv)
    db.session.commit()
    return ""


@blp.route("/conversations/<uuid:conversation_id>/messages", methods=["POST"])
@require_roles(*ROLES)
@blp.arguments(MessageInSchema)
@blp.doc(
    responses={200: {"description": "text/event-stream of tool_status, confirmation_required, message, error, done"}}
)
def post_message(data, conversation_id):
    principal = current_principal()
    conv = store.get_owned_conversation(conversation_id, principal.sub)
    cfg = current_app.config
    ratelimit.check(principal.sub, cfg["AGENT_RATE_PER_MIN"], cfg["AGENT_RATE_PER_DAY"])
    content = data["content"].strip()
    store.add_message(conv, "user", content)
    conv_id = conv.id
    rt = _runtime()

    @stream_with_context
    def generate():
        try:
            fresh = db.session.get(Conversation, conv_id)
            for name, payload in rt.loop.run_turn(principal, fresh, content):
                yield format_event(name, payload)
        except Exception:
            log.exception("agent turn failed", extra={"request_id": getattr(g, "request_id", None)})
            db.session.rollback()
            yield format_event(
                "error", {"code": "INTERNAL_ERROR", "message": "Something went wrong. Please try again."}
            )
            yield format_event("done", {})
        finally:
            db.session.remove()

    resp = Response(generate(), status=200, mimetype="text/event-stream")
    resp.headers["Cache-Control"] = "no-cache"
    resp.headers["X-Accel-Buffering"] = "no"
    return resp


@blp.route("/actions/<uuid:action_id>/confirm", methods=["POST"])
@require_roles(*ROLES)
@blp.response(200, ConfirmResponseSchema)
def confirm_action(action_id):
    rt = _runtime()
    return actions.confirm(current_principal(), action_id, rt.registry, rt.executor, getattr(g, "request_id", None))


@blp.route("/actions/<uuid:action_id>/reject", methods=["POST"])
@require_roles(*ROLES)
@blp.response(200, RejectResponseSchema)
def reject_action(action_id):
    return actions.reject(current_principal(), action_id)
