"""Transactional outbox, relay, RabbitMQ publisher/consumer and idempotent handling (ADR-08).

Producers:  add_event(session, OutboxEvent, ...) inside the business transaction.
Relay:      relay_pending(...) publishes unpublished rows and marks them sent.
Consumers:  handle_once(session, ProcessedEvent, envelope, fn) applies an effect exactly once.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

from flask import g, has_request_context
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

log = logging.getLogger(__name__)

MAX_DELIVERY_ATTEMPTS = 5


def make_envelope(event_type: str, data: dict[str, Any], producer: str, correlation_id: str | None = None) -> dict:
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "event_version": 1,
        "occurred_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "producer": producer,
        "correlation_id": correlation_id or (getattr(g, "request_id", None) if has_request_context() else None),
        "data": data,
    }


def add_event(session, outbox_model, event_type: str, data: dict[str, Any], producer: str) -> dict:
    envelope = make_envelope(event_type, json.loads(json.dumps(data, default=str)), producer)
    session.add(outbox_model(id=uuid.UUID(envelope["event_id"]), event_type=event_type, envelope=envelope))
    return envelope


def handle_once(session, processed_model, envelope: dict[str, Any], effect: Callable[[dict[str, Any]], None]) -> bool:
    """Run ``effect`` and record the event id in one transaction. Returns False for duplicates."""
    event_id = uuid.UUID(envelope["event_id"])
    if session.get(processed_model, event_id) is not None:
        return False
    try:
        session.add(processed_model(event_id=event_id, event_type=envelope["event_type"]))
        session.flush()
        effect(envelope)
        session.commit()
        return True
    except IntegrityError:
        session.rollback()
        return False
    except Exception:
        session.rollback()
        raise


class RabbitPublisher:
    def __init__(self, url: str, exchange: str):
        import pika

        self._pika = pika
        self.url = url
        self.exchange = exchange
        self._connection = None
        self._channel = None

    def _ensure(self):
        if self._channel is None or self._channel.is_closed:
            self._connection = self._pika.BlockingConnection(self._pika.URLParameters(self.url))
            self._channel = self._connection.channel()
            self._channel.exchange_declare(self.exchange, exchange_type="topic", durable=True)
            self._channel.confirm_delivery()
        return self._channel

    def publish(self, envelope: dict[str, Any]) -> None:
        channel = self._ensure()
        channel.basic_publish(
            exchange=self.exchange,
            routing_key=envelope["event_type"],
            body=json.dumps(envelope).encode(),
            properties=self._pika.BasicProperties(
                content_type="application/json",
                delivery_mode=2,
                message_id=envelope["event_id"],
                correlation_id=envelope.get("correlation_id") or "",
            ),
            mandatory=False,
        )

    def close(self) -> None:
        if self._connection is not None and self._connection.is_open:
            self._connection.close()


def relay_pending(session, outbox_model, publisher, batch_size: int = 100) -> int:
    """Publish unpublished outbox rows. Safe with multiple relays (SKIP LOCKED)."""
    rows = (
        session.execute(
            select(outbox_model)
            .where(outbox_model.published_at.is_(None))
            .order_by(outbox_model.created_at)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
        .scalars()
        .all()
    )
    sent = 0
    for row in rows:
        publisher.publish(row.envelope)
        row.published_at = datetime.now(UTC)
        sent += 1
    session.commit()
    return sent


def declare_consumer_topology(channel, exchange: str, queue: str, routing_keys: Iterable[str]) -> None:
    """Declare (idempotently) a consumer queue and its own dead-letter queue.

    Each service queue dead-letters to the shared fanout ``<exchange>.dlx`` (queue arguments are immutable in
    RabbitMQ, so that stays as it was). The fanout forwards to the headers exchange ``<exchange>.dlx.by-queue``,
    where ``<queue>.dlq`` is bound on the ``x-first-death-queue`` header that RabbitMQ sets when it dead-letters a
    message. Every dead letter therefore lands only in the DLQ of the queue it failed in. Older brokers had each
    DLQ bound directly to the fanout (one copy per DLQ); that binding is removed here, so they migrate on start.
    """
    dlx = f"{exchange}.dlx"
    by_queue = f"{exchange}.dlx.by-queue"
    dlq = f"{queue}.dlq"
    channel.exchange_declare(exchange, exchange_type="topic", durable=True)
    channel.exchange_declare(dlx, exchange_type="fanout", durable=True)
    channel.exchange_declare(by_queue, exchange_type="headers", durable=True)
    channel.exchange_bind(destination=by_queue, source=dlx)
    channel.queue_declare(dlq, durable=True)
    # "all-with-x" (RabbitMQ 3.10+): with plain "all" a headers exchange ignores x- arguments, so the binding
    # would match every message and each DLQ would again receive every dead letter.
    channel.queue_bind(dlq, by_queue, arguments={"x-match": "all-with-x", "x-first-death-queue": queue})
    channel.queue_unbind(dlq, dlx, routing_key=dlq)  # pre-0.3.0 fanout binding; a no-op when absent
    channel.queue_declare(queue, durable=True, arguments={"x-dead-letter-exchange": dlx})
    for key in routing_keys:
        channel.queue_bind(queue, exchange, routing_key=key)


def run_consumer(
    url: str,
    exchange: str,
    queue: str,
    routing_keys: Iterable[str],
    handler: Callable[[dict[str, Any]], None],
) -> None:
    """Blocking consume loop with retry-by-republish and a dead-letter queue."""
    import pika

    while True:
        try:
            connection = pika.BlockingConnection(pika.URLParameters(url))
            channel = connection.channel()
            declare_consumer_topology(channel, exchange, queue, routing_keys)
            channel.basic_qos(prefetch_count=10)

            def _on_message(ch, method, properties, body):
                attempts = int((properties.headers or {}).get("x-attempts", 0)) + 1
                try:
                    handler(json.loads(body))
                    ch.basic_ack(method.delivery_tag)
                except Exception:
                    log.exception("event handling failed", extra={"queue": queue, "attempt": attempts})
                    if attempts < MAX_DELIVERY_ATTEMPTS:
                        time.sleep(min(2**attempts, 30))
                        ch.basic_publish(
                            exchange="",
                            routing_key=queue,
                            body=body,
                            properties=pika.BasicProperties(
                                content_type="application/json",
                                delivery_mode=2,
                                headers={"x-attempts": attempts},
                            ),
                        )
                        ch.basic_ack(method.delivery_tag)
                    else:
                        ch.basic_nack(method.delivery_tag, requeue=False)  # -> DLQ

            channel.basic_consume(queue, _on_message)
            log.info("consumer started", extra={"queue": queue})
            channel.start_consuming()
        except pika.exceptions.AMQPConnectionError:
            log.warning("broker unavailable, retrying in 5s", extra={"queue": queue})
            time.sleep(5)


def run_worker(app, outbox_model=None, consumer: dict[str, Any] | None = None, poll_seconds: float = 1.0) -> None:
    """Run the outbox relay (main thread) and an optional consumer (background thread).

    ``consumer`` = {"queue": str, "routing_keys": [...], "handler": callable(envelope)}.
    The handler is invoked inside an app context.
    """
    import threading

    url = app.config.get("RABBITMQ_URL")
    exchange = app.config.get("EVENT_EXCHANGE", "insureflow.events")
    if not url:
        raise RuntimeError("RABBITMQ_URL is required for the worker")

    if consumer:

        def _wrapped(envelope: dict[str, Any]) -> None:
            with app.app_context():
                consumer["handler"](envelope)

        threading.Thread(
            target=run_consumer,
            args=(url, exchange, consumer["queue"], consumer["routing_keys"], _wrapped),
            daemon=True,
        ).start()

    if outbox_model is None:
        while True:
            time.sleep(3600)

    publisher = RabbitPublisher(url, exchange)
    db = app.extensions["sqlalchemy"]
    while True:
        try:
            with app.app_context():
                sent = relay_pending(db.session, outbox_model, publisher)
            if sent:
                log.info("relayed events", extra={"count": sent})
        except Exception:
            log.exception("relay iteration failed")
            publisher.close()
            publisher = RabbitPublisher(url, exchange)
            time.sleep(5)
        time.sleep(poll_seconds)
