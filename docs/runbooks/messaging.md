# Runbook: messaging (RabbitMQ, events, dead letters)

**Alerts:**
- `RabbitMQDown`: the broker has not answered for 2 minutes.
- `EventBacklog`: a `<service>.events` queue has more than 100 ready messages for 10 minutes.
- `DeadLetteredEvents`: a `<service>.events.dlq` queue holds at least one message.

How events flow (ADR-08): a service writes the event to its **outbox table** in the same transaction as the change; its worker relays outbox rows to the topic exchange; consumers in other workers handle them idempotently (deduplicated on `event_id`). A consumer retries a failing message 5 times with backoff, then rejects it to the dead-letter queue.

Workers: `policy-worker`, `claims-worker`, `billing-worker`, and `ai-agent-worker` (AI claim review: it only schedules advisory reviews, so a backlog delays the AI recommendation, never a claim). Commands run in `/opt/insureflow`.

## RabbitMQDown

```bash
docker compose ps rabbitmq
docker compose logs --tail 200 rabbitmq
```

Usual causes are a full disk (RabbitMQ blocks publishers below its disk limit) or memory alarm. Free space, then `docker compose up -d rabbitmq`. **Nothing is lost while it is down:** services keep writing events to their outbox tables, and the workers reconnect every 5 s and relay the backlog when it is back.

## EventBacklog

A consumer is stuck or slow.

```bash
docker compose ps policy-worker claims-worker billing-worker
docker compose logs --tail 200 <worker>
```

- Worker not running or restarting: read the log, fix the cause (often the database, see [database.md](database.md)), `docker compose up -d <worker>`.
- Worker running but each message fails and is retried: you will see `event handling failed` with `attempt` 1–4. Those messages will reach the DLQ; see below.
- Worker healthy and simply behind (after an outage): watch the queue drain on the Grafana *Event queues* panel. No action.

## DeadLetteredEvents

A message failed 5 times. The business effect it carries (for example a policy activation after `payment.succeeded`) **has not happened yet**, so treat it as a customer-visible issue.

1. **Read the message.** In production the RabbitMQ UI has no host port, so use `rabbitmqadmin` inside the container (`RABBITMQ_USER` and `RABBITMQ_PASSWORD` are in `.env`; `export $(grep -E '^RABBITMQ_(USER|PASSWORD)=' .env | xargs)` loads just those two into your shell). This shows up to 5 messages and puts them back:
   ```bash
   docker compose exec rabbitmq rabbitmqadmin -u "$RABBITMQ_USER" -p "$RABBITMQ_PASSWORD" \
     get queue=<service>.events.dlq count=5 ackmode=reject_requeue_true
   ```
   Note `event_type`, `event_id` and the `x-first-death-queue` header, which names the queue it failed in (always the queue this DLQ belongs to).
2. **Find why it failed:** `docker compose logs <worker> | grep <event_id>` (the traceback is logged with each attempt).
3. **Fix the cause** (a bug fix release, a missing record, a dependency outage that has ended).
4. **Replay it** to the original queue, through the default exchange with the queue name as routing key. Consumers are idempotent, so a replay of an event that did partly succeed is safe:
   ```bash
   docker compose exec rabbitmq rabbitmqadmin -u "$RABBITMQ_USER" -p "$RABBITMQ_PASSWORD" \
     publish exchange=amq.default routing_key=<original queue> properties='{"content_type":"application/json","delivery_mode":2}' \
     payload='<the message body, unchanged>'
   ```
5. **Remove it from the DLQ** once the replay succeeded: `rabbitmqadmin … get queue=<service>.events.dlq count=1 ackmode=ack_requeue_false` (or `purge queue name=<service>.events.dlq` if every message in it was replayed).
6. Confirm the business effect through the API or the admin UI (for example the policy is now `ACTIVE`).

Never edit the payload to make it pass: if the event itself is wrong, fix the producer and correct the data through the owning service.
