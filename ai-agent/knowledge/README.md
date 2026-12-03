# Approved knowledge documents

This folder holds the **approved** insurance reference documents that the assistant may quote through the
`search_knowledge_base` tool: product brochures, policy wordings, FAQs and underwriting guides.

`demo/` holds a **synthetic demo knowledge base** (11 documents, added 2026-12-03 at the user's request):
policy wordings for Health Silver (two versions, to show supersession), Health Gold and Car Comprehensive,
brochures for term life, two-wheeler and travel, a claims FAQ, a buying/paying/cancelling FAQ and a
STAFF-only underwriting guide. Every file says it is synthetic, has `approved_by: synthetic-demo-content`,
and matches the seeded product catalogue and the platform's real rules (free-look 15 days, ₹500 cancellation
fee, 30-day quote validity, REFER above ₹50 lakh or for smokers over 50, claim statuses). Other figures in
them (room-rent caps, deductibles, depreciation) are illustrative only.

**Never ingest `demo/` in production.** Put only documents that your compliance or product owner has
approved in a separate folder and ingest that folder; withdraw the demo documents with
`flask knowledge withdraw <doc_key>` if they were loaded. This README is skipped by ingestion.

## Rules

- Only `PUBLIC` (all roles) and `STAFF` (AGENT, ADMIN) documents may be indexed. Private, restricted or
  customer-specific material must never be added: ingestion rejects any other `access_scope`.
- Never put customer data here. The knowledge base is general reference material, not a record of any
  customer's policy, claim or payment.
- Versions are immutable. To change a document, give it a new `version` (and usually a new `effective_from`).
  The newer version replaces the older one automatically from its `effective_from` date.

## File format

`initial_waiting_days` is the illness waiting period of a product's policy wording. The claim review's
waiting-period rule (FR-AI-13) reads it from the wording in force on the policy start date, never from
retrieved text. Changing it needs a new version, like any other change.

UTF-8 `.md` or `.txt`, at most 2 MB, starting with a front-matter block. Every key below except
`product_code`, `effective_to` and `initial_waiting_days` is required; unknown keys are rejected.

```text
---
doc_key: health-silver-wording        # lowercase id shared by all versions of one document
title: Health Silver policy wording
doc_type: POLICY_WORDING              # BROCHURE | POLICY_WORDING | FAQ | UNDERWRITING_GUIDE
category: HEALTH                      # LIFE | HEALTH | MOTOR | TRAVEL | GENERAL
product_code: HEALTH_SILVER           # optional, UPPER_SNAKE_CASE
version: 2026.2
effective_from: 2026-04-01
effective_to: 2027-03-31              # optional
initial_waiting_days: 30              # optional; POLICY_WORDING with a product_code only, 0 to 3650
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
flask --app wsgi knowledge withdraw health-silver-wording [--version 2026.2]

# compose (this folder is mounted read-only at /knowledge)
docker compose exec ai-agent flask knowledge ingest /knowledge/demo    # the synthetic demo set
# Git Bash on Windows rewrites /knowledge into a Windows path: prefix the command with MSYS_NO_PATHCONV=1
```

See `ai-agent/README.md` ("Knowledge retrieval") for how retrieval works.
