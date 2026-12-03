"""AI agent application factory (entrypoint; ``wsgi.py`` imports ``create_app`` from here)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from flask import Flask

from app.config import load_config
from app.extensions import api, db, migrate
from harness.executor import Executor
from harness.loop import AgentLoop
from harness.registry import Registry, build_registry
from insureflow_common.app import create_base_app
from providers import Provider, get_provider
from providers.embeddings import get_embedder
from rag.retriever import Retriever

MIGRATIONS_DIR = str(Path(__file__).resolve().parent / "migrations")


@dataclass
class AgentRuntime:
    provider: Provider
    mode: str
    registry: Registry
    executor: Executor
    loop: AgentLoop
    retriever: Retriever


def build_runtime(config: Mapping[str, Any], provider: Provider | None = None) -> AgentRuntime:
    selected, mode = get_provider(config)
    registry = build_registry()
    executor = Executor(
        config["GATEWAY_URL"],
        connect_timeout=config["HTTP_CONNECT_TIMEOUT"],
        read_timeout=config["HTTP_READ_TIMEOUT"],
        retry_backoff=config["EXECUTOR_RETRY_BACKOFF"],
    )
    retriever = Retriever(
        get_embedder(config),
        top_k=config["RAG_TOP_K"],
        min_similarity=config["RAG_MIN_SIMILARITY"],
        max_candidates=config["RAG_MAX_CANDIDATES"],
    )
    loop = AgentLoop(
        provider or selected,
        registry,
        executor,
        max_steps=config["AGENT_MAX_TOOL_STEPS"],
        confirm_ttl=config["AGENT_CONFIRM_TTL_SECONDS"],
        token_budget=config["AGENT_CONVERSATION_TOKEN_BUDGET"],
        retriever=retriever,
    )
    return AgentRuntime(provider or selected, mode, registry, executor, loop, retriever)


def create_app(overrides: Mapping[str, Any] | None = None) -> Flask:
    app = create_base_app(
        "app",
        load_config(overrides),
        db=db,
        migrate=migrate,
        api=api,
        migrations_dir=MIGRATIONS_DIR,
    )
    from app import models  # noqa: F401  (register models with SQLAlchemy metadata)
    from app.routes import BLUEPRINTS
    from rag.cli import register_cli
    from review.worker import register_cli as register_review_cli

    app.extensions["agent_runtime"] = build_runtime(app.config)
    for blueprint in BLUEPRINTS:
        api.register_blueprint(blueprint)
    register_cli(app)
    register_review_cli(app)
    return app
