# Approved knowledge documents

This folder holds the **approved** insurance reference documents that the assistant may quote through the
`search_knowledge_base` tool: product brochures, policy wordings, FAQs and underwriting guides.

It is intentionally empty. The repository ships no insurance content: put only documents that your
compliance or product owner has approved here (or in any other folder you pass to the ingest command).
This README is skipped by ingestion.

## Rules

- Only `PUBLIC` (all roles) and `STAFF` (AGENT, ADMIN) documents may be indexed. Private, restricted or
  customer-specific material must never be added: ingestion rejects any other `access_scope`.
- Never put customer data here. The knowledge base is general reference material, not a record of any
  customer's policy, claim or payment.
- Versions are immutable. To change a document, give it a new `version` (and usually a new `effective_from`).
  The newer version replaces the older one automatically from its `effective_from` date.

## File format

UTF-8 `.md` or `.txt`, at most 2 MB, starting with a front-matter block. Every key below except
`product_code` and `effective_to` is required; unknown keys are rejected.

```text
---
doc_key: health-silver-wording        # lowercase id shared by all versions of one document
title: Health Silver policy wording
doc_type: POLICY_WORDING              # BROCHURE | POLICY_WORDING | FAQ | UNDERWRITING_GUIDE
category: HEALTH                      # LIFE | HEALTH | MOTOR | TRAVEL | GENERAL
product_code: HEALTH_SILVER           # optional, UPPER_SNAKE_CASE
version: 2026.1
effective_from: 2026-04-01
effective_to: 2027-03-31              # optional
access_scope: PUBLIC                  # PUBLIC | STAFF
approved_by: product-compliance       # who approved it for the assistant
---
# Section heading

Body text in Markdown. Headings become the "section" shown in citations.
```

## Ingest

```bash
# local (from ai-agent/, with DATABASE_URL set)
flask --app wsgi knowledge ingest knowledge/ --dry-run   # validate only
flask --app wsgi knowledge ingest knowledge/
flask --app wsgi knowledge list
flask --app wsgi knowledge withdraw health-silver-wording [--version 2026.1]

# compose (this folder is mounted read-only at /knowledge)
docker compose exec ai-agent flask knowledge ingest /knowledge
```

See `ai-agent/README.md` ("Knowledge retrieval") for how retrieval works.
