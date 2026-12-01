---
name: insureflow
description: InsureFlow AI project conventions. Load before creating or modifying any service, endpoint, model, migration, schema, test, frontend page, agent tool, Dockerfile or manifest in this repository. It points to the binding reference (skill.md) and gives the per-task checklists.
---

# InsureFlow AI: working skill

The binding reference is **`skill.md` at the repo root**. Read the sections listed for your task before editing. This file only adds task checklists. It never overrides skill.md.

## Checklist: new or changed endpoint
1. Read skill.md §5 (contracts), §10 (auth) and §13 (errors), and the service's README.
2. Check that REQUIREMENTS.md has an FR for the endpoint. If it doesn't, stop and propose one.
3. Write the marshmallow schema (`unknown = RAISE`, with limits) → service function (ownership and rules) → thin blueprint with an explicit access decorator.
4. Add a migration if the model changed.
5. Tests: happy path, 400, 401, 403/404 (ownership), and 409/422/503 where they apply. Each docstring names the FR ID.
6. Update the `openapi.json` snapshot, the README endpoint table and the CHANGELOG `[Unreleased]` entry.
7. Run `python scripts/validate.py --service <svc>` and report the real output.

## Checklist: new service (use `/new-service`)
Use the folder template in skill.md §7.1 exactly. Add its DB and role in `database/init/`, its own `DATABASE_URL` in compose, and a gateway route.

## Checklist: event producer/consumer
skill.md §13 and ARCHITECTURE.md §4.2. Write the outbox row in the same transaction as the state change. The consumer dedupes on `event_id` through `processed_events`. Add a duplicate-delivery test.

## Checklist: agent tool
ARCHITECTURE.md §8. Define a schema, a role allow-list and a tier (READ/CONFIRM), and a fixed `(method, path)` that calls through the gateway with the user's token. Write an audit entry. Tests cover invalid args, a disallowed role, and the confirmation required, expired, replayed and altered-args cases.

## Red lines
No cross-service DB access · no secrets in git · no unexplained architecture change · no "passed" without a real run.
