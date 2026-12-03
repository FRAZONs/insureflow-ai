"""Dead-letter routing declared by insureflow_common.events (ADR-08, skill.md §13)."""

from __future__ import annotations

from insureflow_common.events import declare_consumer_topology


class RecordingChannel:
    def __init__(self):
        self.calls: list[tuple] = []

    def __getattr__(self, name):
        def record(*args, **kwargs):
            self.calls.append((name, args, kwargs))

        return record

    def named(self, name):
        return [(a, k) for n, a, k in self.calls if n == name]


def declare(queue="policy-service.events"):
    ch = RecordingChannel()
    declare_consumer_topology(ch, "insureflow.events", queue, ["payment.succeeded", "payment.refunded"])
    return ch


def test_each_dlq_is_bound_only_to_dead_letters_from_its_own_queue():
    """NFR: a poison message lands in its own queue's DLQ only, not in every service's DLQ."""
    ch = declare()
    dlq_bindings = [(a, k) for a, k in ch.named("queue_bind") if a[0] == "policy-service.events.dlq"]
    assert dlq_bindings == [
        (
            ("policy-service.events.dlq", "insureflow.events.dlx.by-queue"),
            {"arguments": {"x-match": "all-with-x", "x-first-death-queue": "policy-service.events"}},
        )
    ]
    exchanges = {a[0]: k["exchange_type"] for a, k in ch.named("exchange_declare")}
    assert exchanges["insureflow.events.dlx.by-queue"] == "headers"
    assert ch.named("exchange_bind") == [
        ((), {"destination": "insureflow.events.dlx.by-queue", "source": "insureflow.events.dlx"})
    ]


def test_existing_brokers_migrate_without_changing_queue_arguments():
    """Queue arguments are immutable in RabbitMQ: they stay as before; the old fanout binding is removed."""
    ch = declare()
    main = [(a, k) for a, k in ch.named("queue_declare") if a[0] == "policy-service.events"]
    assert main == [
        (
            ("policy-service.events",),
            {"durable": True, "arguments": {"x-dead-letter-exchange": "insureflow.events.dlx"}},
        )
    ]
    assert "fanout" == {a[0]: k["exchange_type"] for a, k in ch.named("exchange_declare")}["insureflow.events.dlx"]
    assert ch.named("queue_unbind") == [
        (("policy-service.events.dlq", "insureflow.events.dlx"), {"routing_key": "policy-service.events.dlq"})
    ]


def test_routing_keys_still_bind_the_main_queue():
    ch = declare()
    keys = [k["routing_key"] for a, k in ch.named("queue_bind") if a == ("policy-service.events", "insureflow.events")]
    assert keys == ["payment.succeeded", "payment.refunded"]
