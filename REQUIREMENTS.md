# InsureFlow AI: Requirements Specification

| Field | Value |
|---|---|
| Status | **Approved** 2026-12-01; amended since by ADR-19 to ADR-22 |
| Version | 1.0.0 (release v1.0.0) |
| Last updated | 2026-12-03 |
| Owners | Project owner (approver), architecture-agent (maintainer) |

Each requirement has a stable ID (for example `FR-CLM-03`). Tests, PRs and the CHANGELOG refer to these IDs, so a requirement can be traced from spec to code to test.

Priority uses MoSCoW: **M** = Must, **S** = Should, **C** = Could, **W** = Won't (this release).

---

## 1. Purpose and scope

InsureFlow AI is an insurance management platform for a fictional insurer. It covers the customer lifecycle (onboarding, KYC, quotation, purchase, payment, claims, renewal) and an AI assistant that works only through the platform's authorized APIs.

It is a **demonstration system**. It is production-oriented in engineering quality, but:

- Premiums come from **transparent, configurable demonstration rules**, not actuarial models.
- Payments go through a **simulated gateway**. No real money moves.
- KYC is **document upload plus manual admin verification**. There is no integration with real identity registries.

### 1.1 Out of scope for v1 (Won't)

| Item | Reason |
|---|---|
| Real payment gateway (Razorpay, Stripe, etc.) | Needs a merchant account and PCI scope. The gateway is behind an adapter interface so it can be swapped in later. |
| Real-time actuarial pricing / reinsurance | Outside the demonstration scope |
| Email/SMS notifications | No notification service among the six. Events are published so one can be added later (see A-11). |
| Multi-tenancy (multiple insurers) | Single insurer only |
| Mobile native apps | The web app is responsive instead |
| Antivirus scanning of uploads | Recorded as a production gap. Uploads are type- and size-restricted instead. |
| Multi-language UI | English only |

---

## 2. Actors and roles

| Role | Type | Description |
|---|---|---|
| `CLIENT` | Human | A policyholder or prospective customer. Can see and act on **only their own** data. |
| `AGENT` | Human | A **human insurance agent/broker** employed by the insurer. Acts on behalf of customers assigned to them. See assumption A-01. |
| `ADMIN` | Human | Insurer operations staff with full back-office access. |
| AI Assistant | Software | Conversational assistant. **It has no role of its own.** It acts with the delegated identity and permissions of the logged-in user (see FR-AI-02). |
| `SERVICE` | Software | Internal machine identity used for service-to-service calls. Never issued to humans. |

### 2.1 Permission matrix (summary)

| Capability | CLIENT | AGENT | ADMIN |
|---|---|---|---|
| View product catalogue | ✓ | ✓ | ✓ |
| Manage products | | | ✓ |
| Own profile / KYC upload | ✓ (self) | ✓ (assigned customers) | ✓ |
| Verify KYC | | | ✓ |
| Request quotes | ✓ (self) | ✓ (assigned customers) | ✓ |
| Submit application / purchase | ✓ (self) | ✓ (assigned, customer must pay) | |
| Approve/reject applications | | | ✓ |
| Submit claim | ✓ (self) | ✓ (assigned customers) | |
| Review/decide claim | | | ✓ |
| Pay premium | ✓ (self) | | |
| Refund payment | | | ✓ |
| View all customers / transactions | | assigned only | ✓ |
| Manage users and agents | | | ✓ |
| Audit logs / configuration | | | ✓ |
| Use AI assistant | ✓ | ✓ | ✓ (read-only tools) |

---

## 3. Functional requirements

### 3.1 Identity and access (Identity Service)

| ID | Requirement | Pri |
|---|---|---|
| FR-ID-01 | A visitor can self-register as `CLIENT` with email, password, full name and phone. Email must be unique (case-insensitive). | M |
| FR-ID-02 | Passwords need at least 10 characters, with at least one letter and one digit, and must not appear on a bundled common-password list. They are hashed with Argon2id. | M |
| FR-ID-03 | Login returns a short-lived **access token** (JWT, 15 min) and a **refresh token** (opaque, 7 days, rotated on every use). | M |
| FR-ID-04 | Refresh-token reuse detection: if a refresh token that was already rotated is presented again, the whole token family is revoked. | S |
| FR-ID-05 | Logout revokes the current refresh token family. | M |
| FR-ID-06 | `GET /api/auth/me` returns the current user's id, email, role and status. | M |
| FR-ID-07 | Only `ADMIN` can create `AGENT` and `ADMIN` accounts. Self-registration always produces `CLIENT`. | M |
| FR-ID-08 | An ADMIN can deactivate or reactivate a user. A deactivated user cannot log in or refresh. | M |
| FR-ID-09 | After 5 consecutive failed logins, the account is locked for 15 minutes. The response does not reveal whether the email exists. | S |
| FR-ID-10 | Identity publishes its public signing key at `/api/auth/.well-known/jwks.json` so other services can verify tokens locally. | M |
| FR-ID-11 | Machine-to-machine tokens (`SERVICE` role) are issued via client credentials to registered internal services only. | M |
| FR-ID-12 | Password change (authenticated) and an ADMIN-initiated password reset. A self-service "forgot password" flow needs email delivery (see Won't list), so it is excluded. | S |

### 3.2 Customer management (Customer Service)

| ID | Requirement | Pri |
|---|---|---|
| FR-CUS-01 | Each `CLIENT` user has exactly one customer profile, linked by `user_id`. The profile is created right after registration. | M |
| FR-CUS-02 | The profile holds name, date of birth, gender, phone, email (copied from identity), occupation, annual income band, and smoker status. These are needed for pricing. | M |
| FR-CUS-03 | A customer can have multiple addresses (types: `RESIDENTIAL`, `MAILING`), with exactly one primary. | M |
| FR-CUS-04 | KYC document upload. Types: `PAN`, `AADHAAR`, `PASSPORT`, `DRIVING_LICENSE`, `ADDRESS_PROOF`. Formats: PDF/JPEG/PNG, max 5 MB, checked by magic bytes, not only the extension. | M |
| FR-CUS-05 | Identity numbers are stored **masked** (for example Aadhaar `XXXX-XXXX-1234`). The full Aadhaar number is never stored. | M |
| FR-CUS-06 | KYC status lifecycle: `NOT_STARTED → PENDING → VERIFIED` or `REJECTED` (with reason). A rejected customer can re-upload, which moves the status back to `PENDING`. | M |
| FR-CUS-07 | Only ADMIN can verify or reject KYC. | M |
| FR-CUS-08 | ADMIN can list and search customers, with filters (`kyc_status`, `name`, `created_from/to`) and pagination. | M |
| FR-CUS-09 | ADMIN can assign a customer to an AGENT. An AGENT can list only their assigned customers. | S |
| FR-CUS-10 | Partial profile update via `PATCH`, and deleting a not-yet-verified document via `DELETE`. | M |

### 3.3 Products and policies (Policy Service)

| ID | Requirement | Pri |
|---|---|---|
| FR-POL-01 | Product catalogue with four lines: `LIFE`, `HEALTH`, `MOTOR` (vehicle), `TRAVEL`. Each product has a code, name, description, coverage min/max, term options, eligibility bounds (age), features, exclusions, and `is_active`. | M |
| FR-POL-02 | ADMIN can create, update and deactivate products. A deactivated product cannot be quoted or sold, but existing policies stay valid. Products are never hard-deleted. | M |
| FR-POL-03 | A policy is created from an **accepted, unexpired quote**. Coverage, premium and term are copied from the quote. They are not re-entered by the client. | M |
| FR-POL-04 | Policy lifecycle: `PENDING_REVIEW → PENDING_PAYMENT → ACTIVE → EXPIRED`, with side exits to `REJECTED` (from review) and `CANCELLED` (from pending payment or active). See the state machine in ARCHITECTURE.md §6. | M |
| FR-POL-05 | When the underwriting decision is `ELIGIBLE`, the policy skips review and goes straight to `PENDING_PAYMENT`. When it is `REFER`, the policy enters `PENDING_REVIEW` for an ADMIN decision. | M |
| FR-POL-06 | Creating a policy application needs **KYC VERIFIED** (checked synchronously with the Customer Service when the policy is created). Activation needs a **successful payment** event from Billing. Quotes do **not** need KYC. | M |
| FR-POL-07 | Renewal creates a new policy record linked to the previous one (`renewed_from_id`), priced from a fresh quote. Renewal is allowed from 30 days before expiry until 15 days after it (grace period). | M |
| FR-POL-08 | Cancellation needs a reason. Cancelling an `ACTIVE` policy within the 15-day free-look period triggers a full refund. After that, the refund is pro-rata, minus a configurable admin fee. | S |
| FR-POL-09 | A scheduled job marks policies past `end_date` as `EXPIRED`. The job is idempotent. | M |
| FR-POL-10 | Policy numbers are human-readable and unique: `IF-{LINE}-{YYYY}-{6 digits}`. | M |
| FR-POL-11 | A client sees only their own policies. Filters: `status`, `product_line`. | M |

### 3.4 Quotation and underwriting (Quote Service)

| ID | Requirement | Pri |
|---|---|---|
| FR-QUO-01 | A quote request contains product code, sum insured, term, and line-specific risk inputs (health: age, smoker, pre-existing conditions; motor: vehicle type, age, IDV; travel: destination region, trip days, age; life: age, smoker, income band). | M |
| FR-QUO-02 | The premium is computed from **versioned pricing rules** stored in the Quote Service DB: a base rate per line, plus multiplicative factors (age band, smoker, term, region, etc.). | M |
| FR-QUO-03 | Every quote stores a **premium breakdown** (each factor and its effect) and the rule version used, so the calculation can be explained and reproduced. | M |
| FR-QUO-04 | The underwriting decision is one of `ELIGIBLE`, `REFER` or `DECLINE`, with reason codes. Example: age outside the product's bounds gives `DECLINE`; sum insured above a threshold gives `REFER`. | M |
| FR-QUO-05 | Quotes are valid for 30 days (configurable), then become `EXPIRED`. They cannot be edited, only re-quoted. | M |
| FR-QUO-06 | Compare: given one set of risk inputs and 2–4 product codes, return side-by-side premiums, coverage and decisions. Compare does not persist quotes. | M |
| FR-QUO-07 | ADMIN can publish a new pricing rule version. Older versions stay for auditing, and existing quotes keep the version they were priced with. | S |
| FR-QUO-08 | Every quote response includes the disclaimer: *"Demonstration pricing. Not an actuarial quotation."* | M |

### 3.5 Claims (Claims Service)

| ID | Requirement | Pri |
|---|---|---|
| FR-CLM-01 | A claim can be submitted only against a policy that is `ACTIVE`, owned by the claimant, and where the incident date falls within the policy's coverage period. This is checked synchronously against the Policy Service. | M |
| FR-CLM-02 | The claimed amount must be > 0 and ≤ the remaining sum insured. | M |
| FR-CLM-03 | Status machine: `SUBMITTED → UNDER_REVIEW → APPROVED or REJECTED`, then `APPROVED → SETTLED`. No other transitions are allowed. Invalid transitions return `409 Conflict`. | M |
| FR-CLM-04 | Every status change records actor, timestamp, from/to status and comment in an append-only claim history. | M |
| FR-CLM-05 | `REJECTED` needs a reason. `APPROVED` needs an approved amount ≤ the claimed amount. | M |
| FR-CLM-06 | Supporting documents follow the same upload rules as FR-CUS-04. Up to 10 per claim. | M |
| FR-CLM-07 | `SETTLED` is reached when Billing confirms the simulated payout. Approval triggers the payout request through an event. | S |
| FR-CLM-08 | The client can list their claims and filter by status. ADMIN can list all claims with filters and pagination. | M |
| FR-CLM-09 | Claim numbers have the format `CLM-{YYYY}-{6 digits}`. | M |
| FR-CLM-10 | **Claim timeline and risk signals for the admin** (added 2026-12-03). For each claim ADMIN sees the policy period, the policy day of the incident, days from incident to report, claims and approved amount on the policy, and signals: early claim (first 30 days), late report (over 30 days), amount near the remaining limit (95%), 3+ claims in 90 days, the same amount claimed again within a year, the same document file on another claim, instruction-like text or personal data in the description. Signals are prompts to look closer, never a verdict, and are not sent to the AI review. | S |

### 3.6 Billing and payments (Billing Service)

| ID | Requirement | Pri |
|---|---|---|
| FR-BIL-01 | Creating a payment for a `PENDING_PAYMENT` policy uses the premium amount from the Policy Service. The client cannot set the amount. | M |
| FR-BIL-02 | **Simulated gateway.** The client sends a payment method *token* produced by the simulator UI. The outcome is decided by test tokens (`tok_success`, `tok_declined`, `tok_timeout`) so every path can be tested. | M |
| FR-BIL-03 | **Never store** PAN (card number) or CVV. Only the brand, last 4 digits and expiry month/year returned by the simulator are stored. | M |
| FR-BIL-04 | Payment status: `PENDING → SUCCEEDED` or `FAILED`. Then `SUCCEEDED → REFUNDED` or `PARTIALLY_REFUNDED`. | M |
| FR-BIL-05 | Payment creation is **idempotent** through an `Idempotency-Key` header. A retry with the same key returns the original result. | M |
| FR-BIL-06 | A successful payment generates an invoice with a unique number, line items and tax. GST at 18% is a configurable demo value. Invoices are downloadable as JSON, with a printable HTML view. | M |
| FR-BIL-07 | Only ADMIN can refund. The refund amount must be ≤ the refundable balance. | M |
| FR-BIL-08 | Billing publishes `payment.succeeded`, `payment.failed` and `payment.refunded` events. | M |
| FR-BIL-09 | Billing records claim payouts as outbound transactions (simulated). | S |
| FR-BIL-10 | ADMIN can view all transactions with filters (status, date range, type) and see revenue aggregates. | M |

### 3.7 Admin back office (cross-service)

| ID | Requirement | Pri |
|---|---|---|
| FR-ADM-01 | Dashboard KPIs: total customers, active policies, claims by status, pending approvals (KYC, applications, claims), revenue this month, and a 12-month revenue trend. Each service exposes an admin-only `/stats` endpoint, and the frontend composes them. | M |
| FR-ADM-02 | Each service keeps an append-only **audit log** of security-relevant and business-relevant actions (who, what, when, resource, outcome, request id). ADMIN can query it. | M |
| FR-ADM-03 | Configuration management. ADMIN can view and edit **business** configuration that the owning service stores: pricing rules (Quote), quote validity and referral thresholds (Quote), tax rate and admin fee (Billing), free-look days (Policy). Infrastructure configuration stays in environment variables and is not editable from the UI. | S |
| FR-ADM-04 | User management: list users, create agents and admins, deactivate users, reset passwords. | M |

### 3.8 AI insurance assistant (ai-agent component)

| ID | Requirement | Pri |
|---|---|---|
| FR-AI-01 | A conversational assistant that answers insurance questions, explains products, compares plans, generates quotes, retrieves the user's policies/claims/payments, helps file claims, explains premium breakdowns, and guides navigation. | M |
| FR-AI-02 | **Delegated authority.** The assistant calls backend APIs through the gateway with the **end user's own access token**. It can never see more than the user can. It has no database credentials. | M |
| FR-AI-03 | Tools: `search_insurance_products`, `generate_quote`, `compare_policies`, `get_customer_profile`, `get_customer_policies`, `submit_claim`, `get_claim_status`, `get_payment_history`, plus **`start_policy_application`** (proposed addition, see A-09). | M |
| FR-AI-04 | **Human-in-the-loop.** Write actions with business consequences (`submit_claim`, `start_policy_application`, and any future cancel or pay tool) need explicit user confirmation through a UI button, not free text. The executed arguments must exactly match the arguments the user confirmed. | M |
| FR-AI-05 | The assistant **cannot** make payments, approve claims, cancel policies, or run arbitrary SQL, HTTP or code. For payments it gives the user a deep link to the payment page. The claim review of FR-AI-13 only recommends; it cannot approve or reject. | M |
| FR-AI-06 | Grounding: policy, claim, payment and pricing facts in a reply must come from tool results in the current turn. The assistant must not invent coverage terms or claim decisions. If data is unavailable, it says so. The FR-AI-13 claim review is a labelled recommendation for ADMIN, never a decision. | M |
| FR-AI-07 | All tool arguments are validated against a schema before execution. Invalid arguments are sent back to the model as structured errors, with at most 2 repair attempts. | M |
| FR-AI-08 | Every tool call (user, tool, sanitized args, outcome, latency, confirmation id) is written to an agent audit trail. | M |
| FR-AI-09 | The LLM provider and model are set through environment variables. If no API key is configured, **demo mode** uses a deterministic rule-based intent router that drives the **same** tools and harness. | M |
| FR-AI-10 | The chat UI shows conversation history, suggested prompts, a typing indicator, live tool-execution status, confirmation cards, and structured results (tables/cards). | M |
| FR-AI-11 | ADMIN users get only read tools. The chat assistant is not a back-office automation tool in v1; the one back-office aid is the advisory claim review (FR-AI-13), which cannot change a claim. | S |
| FR-AI-12 | Rate limits: 20 messages/min and 200/day per user (configurable). There is also a per-conversation token budget. | S |
| FR-AI-13 | **Advisory AI claim review** (added 2026-12-03, ADR-22; illness waiting-period rule added the same day). When a claim is submitted, edited or gets a document, the AI reviews it automatically: the claim, its documents (PDF/PNG/JPEG), the policy's coverage, claims-service's eligibility result, a minimized claim history and the approved policy wording. It stores a recommendation, `ACCEPT`, `REJECT` or `INSUFFICIENT_EVIDENCE`, with findings for ADMIN. **The admin's decision (FR-CLM-03/04) is the only decision**; nothing in the review can change a claim. Controls: (1) no customer identity data (name, contact, KYC, demographics) is sent to the model, and the prompt forbids using personal traits or claim frequency alone (bias); (2) every finding must cite a document, the claim, the policy, a rule check or a policy wording passage, unsupported amounts are removed, and a recommendation without evidence becomes `INSUFFICIENT_EVIDENCE` (incorrect information, explainability); (3) deterministic rule failures (no policy, incident outside cover, amount above the remaining sum insured) force `REJECT`; (4) the output is PII-redacted, reviews are ADMIN-only, append-only and audited, documents are never copied into `agent_db` (exposure); (5) documents are treated as untrusted evidence, never instructions; (6) demo mode gives a labelled rule-only review. | S |
| FR-AI-14 | **Bias guard for AI reviews** (added 2026-12-03). Text in a claim review or KYC check that refers to a personal trait (gender, age, religion, caste, nationality, marital status, locality, a person's name; in the KYC check, every trait except the name, date of birth and address being compared) is removed and a guard note says so. In the claim review, a finding based only on the claim history cannot count against the claim, and `REJECT` needs a cited contradiction or concern. The claim description is redacted for personal data and flagged for instruction-like text before the model sees it. | S |
| FR-AI-15 | **Claim timing** (added 2026-12-03). When accident and illness claims can be made is computed from the `initial_waiting_days` of the product's approved wording in force at the policy start (never from retrieved text): `GET /api/agent/policy-terms`, the customer's policy page, the assistant's policy tool and the claim review's timeline check use it. | S |
| FR-AI-16 | **Advisory AI KYC check** (added 2026-12-03, ADR-23). After a KYC upload, the AI reads the identity documents with approved KYC guidelines and advises `VERIFY`, `REJECT` or `INSUFFICIENT_EVIDENCE` for ADMIN. **The admin's KYC decision (FR-CUS-07) is the only decision.** Controls: only name, date of birth, address and masked numbers are sent; `VERIFY` needs one identity document that fully matches, including the last 4 characters of the number entered (format-checked at upload; Aadhaar by its Verhoeff check digit); `REJECT` needs a cited contradiction; full numbers are never stored; results are append-only and audited; demo mode is rule-only. | S |

---

## 4. Non-functional requirements

| ID | Category | Requirement | How it is verified |
|---|---|---|---|
| NFR-01 | Architecture | Six independently deployable services. No service reads another service's database. | Architecture test: each service's DB credentials are scoped to its own DB. Code review. |
| NFR-02 | Performance | p95 latency < 300 ms for reads and < 800 ms for writes through the gateway at 50 rps (AI-agent responses excluded). | k6 smoke load test (milestone M10) |
| NFR-03 | Scalability | Services are stateless (state lives in Postgres or RabbitMQ). Each can scale horizontally behind an HPA. | K8s HPA manifest and load test |
| NFR-04 | Availability | Failure of a non-critical dependency degrades gracefully. Example: Quote Service down means the catalogue still renders and quoting returns 503 with a retry hint. | Fault-injection integration tests |
| NFR-05 | Resilience | Outbound calls have explicit timeouts (connect 2 s, read 5 s). GETs are retried (max 2, exponential backoff with jitter). Circuit breakers open after 5 consecutive failures for 30 s. | Unit tests on the HTTP client and integration tests |
| NFR-06 | Security | OWASP ASVS L1 baseline: JWT (RS256), RBAC on every endpoint, ownership checks, parameterized SQL only (SQLAlchemy), input validation, security headers, CORS allow-list, rate limiting. | security-agent review, Snyk, Trivy, tests |
| NFR-07 | Secrets | No secrets in git. Dev uses `.env` (git-ignored, with a `.env.example` template). Prod uses Azure Key Vault through the CSI driver. | gitleaks in CI |
| NFR-08 | Privacy | PII is masked in logs (email, phone, identity numbers). There is a data minimization policy (FR-CUS-05, FR-BIL-03). | Log-redaction unit tests |
| NFR-09 | Observability | Structured JSON logs with `request_id` propagated through `X-Request-ID`. `/health/live` and `/health/ready` on every service. Prometheus `/metrics`. | Health checks in compose/K8s, log tests |
| NFR-10 | Data integrity | Every schema change goes through an Alembic migration. Migrations are forward-only in prod and must pass an upgrade/downgrade test in CI. | Migration check in harness |
| NFR-11 | Consistency | Cross-service workflows are eventually consistent through events with a **transactional outbox** (no lost events) and **idempotent consumers** (no double processing). | Integration tests with duplicate-delivery injection |
| NFR-12 | Testability | ≥ 80% line coverage on service domain/business logic. Every endpoint has at least one happy-path test and one error-path test. | pytest-cov gate in CI |
| NFR-13 | Maintainability | Ruff lint and format pass with zero warnings. Type hints on public functions. Consistent layout across services (skill.md §7). | Harness `validate` |
| NFR-14 | Portability | Runs fully with `docker compose up` on a single machine. The same images deploy to Minikube and AKS. | CI build plus a Minikube smoke script |
| NFR-15 | Accessibility | The frontend meets WCAG 2.1 AA for color contrast, keyboard navigation and form labels. | axe checks in frontend tests |
| NFR-16 | Responsiveness | Usable from 360 px width to desktop. | Manual and Playwright viewport tests |
| NFR-17 | Auditability | Audit logs are append-only (no UPDATE/DELETE grants on audit tables for the app DB user). | Migration and grants test |
| NFR-18 | API standards | Consistent JSON error envelope, ISO-8601 UTC timestamps, money as integer minor units (paise) plus a currency code, cursor or offset pagination. OpenAPI 3 spec per service. | Contract tests (schemathesis) |

---

## 5. Identified gaps and assumptions

These gaps in the original brief were resolved by assumption. **Please confirm or correct them.** Items marked ⚠ change the design materially.

| ID | Gap in brief | Assumption / decision |
|---|---|---|
| A-01 ⚠ | The "Agent" role is ambiguous. It could mean the AI agent or a human insurance agent. Admin "manages insurance agents", which suggests humans. | `AGENT` = **human insurance agent** with access limited to assigned customers. The AI assistant has **no role**. It uses the logged-in user's delegated token. |
| A-02 | Market/currency not stated. The brief uses "lakhs". | India. Currency INR, stored as integer **paise**. Indian KYC document types. Timezone stored as UTC and displayed as IST. |
| A-03 | "Insurance applications" are not given their own service. | An application is a policy in state `PENDING_REVIEW` (Policy Service). No separate application entity. |
| A-04 | Products and policies share `/api/policies` in the brief. | Products get their own resource: `/api/products`. `/api/policies` is for policy instances. Both live in the Policy Service. |
| A-05 | PATCH/DELETE are required by Phase 8 but missing from the endpoint list. | Add `PATCH /api/customers/{id}`, `DELETE /api/customers/{id}/documents/{doc_id}`, `PATCH /api/products/{id}`, `PATCH /api/claims/{id}` (edit while `SUBMITTED`), `DELETE /api/quotes/{id}` (withdraw). |
| A-06 | How a quote becomes a policy is not defined. | Client accepts a quote, Policy is created (status from the underwriting decision), payment follows, then activation (event-driven). |
| A-07 | File storage location not stated. | A storage adapter: local Docker volume in dev, **Azure Blob Storage** in prod. Files are never stored in Postgres. |
| A-08 | Audit logs could be centralized or per service. | **Per-service** audit tables (keeps DB ownership strict). In prod, logs also ship to Azure Log Analytics for cross-service search. |
| A-09 ⚠ | The tool list has no purchase tool, but the workflow says "ask for confirmation before creating an application". | Add the `start_policy_application(quote_id)` tool, with confirmation required. Payment stays out of the agent: it returns a link to the payment page. |
| A-10 ⚠ | The AI agent needs persistence (conversations, audit, pending confirmations), but "exactly six services" was specified. | `ai-agent` is a **separate component, not one of the six domain microservices**. It owns a small `agent_db`. It holds no insurance data, only conversation, audit and pending-action records. |
| A-11 | Claim and payment notifications are mentioned implicitly. | Events are published to RabbitMQ. The UI shows status on refresh/poll. A notification consumer is future work. |
| A-12 | Who settles claims? | ADMIN approves. A `claim.approved` event triggers a simulated payout in Billing, and `payout.succeeded` moves the claim to `SETTLED`. |
| A-13 | Agent commissions are not mentioned. | Out of scope. |
| A-14 | Premium frequency is not mentioned. | **Annual single premium only** in v1. Monthly installments are a "Could". |
| A-15 | Async messaging is "can be introduced". | RabbitMQ is introduced at milestone M5, together with the outbox pattern. Before then, flows are synchronous with clearly marked seams. |
| A-16 | Analytics "realistic demonstration data". | A seed script creates demo data **through the public APIs** (not direct SQL), so the data respects every business rule. |

### 5.1 Open questions for the project owner

1. Do you confirm A-01 (human `AGENT` role), A-09 (extra `start_policy_application` tool) and A-10 (ai-agent as a 7th component with its own small DB)?
2. Default LLM provider: Anthropic Claude (recommended, since the project already uses Claude Code), Azure OpenAI (fits the Azure deployment story), or both behind the adapter?
3. Do you have, or plan to have, an Azure subscription and a Snyk account for M10? Without them, those CI steps are skipped with a clear notice and are not reported as passed.

---

## 6. Glossary

| Term | Meaning |
|---|---|
| Sum insured | Maximum amount the insurer pays over the policy term |
| Premium | Price the policyholder pays for coverage |
| Underwriting | Risk assessment that decides eligibility and terms |
| Free-look period | Window after purchase during which a policyholder can cancel for a full refund |
| IDV | Insured Declared Value (motor insurance) |
| KYC | Know Your Customer identity verification |
| Outbox | Pattern where events are written in the same DB transaction as the state change, then relayed to the broker |
