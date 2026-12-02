# InsureFlow AI: architecture presentation script

Spoken walkthrough of [system-architecture.svg](system-architecture.svg). It takes about 6–7 minutes at a calm pace (roughly 950 spoken words).
Lines in *[brackets]* are stage directions: what to point at on the slide. Everything else is meant to be read aloud.

---

## 1. Opening (30 s)

*[Show the whole diagram.]*

"This is the complete architecture of InsureFlow AI, an insurance platform where customers can get quotes, buy policies, pay, file claims, and talk to an AI assistant that can actually do those things for them.

It's a demonstration platform, so pricing and payments are simulated. But everything else is real: real services, real databases, real security, real tests. I'll go from the people who use it, through the runtime, into the AI, and finish with how we build and operate it."

## 2. Who uses it (40 s)

*[Point at USERS / ROLES, top left.]*

"There are four kinds of identity. A **client** is a customer. An **agent** is a human insurance agent, and they can only see the customers assigned to them. An **admin** reviews KYC, decides claims and manages the platform. And **service** is a machine identity: the services use it to talk to each other, and it only works on internal endpoints.

Those roles aren't just labels. Every single route in the system declares which roles may call it, and anything undeclared is denied."

## 3. The runtime (90 s)

*[Point at the green RUNTIME panel, left to right.]*

"Here's what actually runs. Today it's docker compose, thirteen containers on one machine. The target is Azure Kubernetes Service, which is the next milestone.

Users come in through the **React web app**, which includes the assistant chat. Answers stream in live, and actions show up as Confirm or Reject cards.

Everything goes through one door: the **Nginx API gateway**. It routes each request to the right service, applies rate limits and security headers, and blocks internal endpoints from the outside world.

Behind it are **six Flask microservices**: identity, customer, policy, quote, claims and billing. Each has its own image, its own database and its own deployment. They share one library for the security-critical code, so login checks and error handling are written once, not six times.

*[Point at the italic line under the services.]*

When services call each other, they use timeouts, retries and circuit breakers. And they **fail closed**: if we can't confirm KYC, or that a policy is active, or how much is owed, we refuse the request. We never guess."

## 4. Data and events (45 s)

*[Point at DATA LAYER, top right.]*

"Each service owns its data. There's one Postgres server with seven separate databases and seven separate logins. A service physically cannot read another service's tables.

So how do services stay in sync? Through **events on RabbitMQ**. When billing takes a payment, it publishes `payment.succeeded`, and policy activates the policy. We use a transactional outbox, so an event is never lost if a service crashes, and idempotent consumers, so a duplicate event never has a duplicate effect.

Uploaded documents go to file storage, a local volume or Azure Blob Storage, and audit tables are append-only: the database itself blocks edits."

## 5. The AI assistant (90 s)

*[Point at the purple AI ASSISTANT band.]*

"This is the heart of the design. The assistant is built as **model plus harness**. The model, whether that's GPT-5 nano running in Azure AI Foundry or our built-in demo router, only ever *proposes*. A deterministic harness decides what actually happens.

Walk across the seven steps. First, an **input guard**: you must be logged in, and there are rate and length limits. Then the **context**: system prompt, recent history, a token budget. Then the **model** proposes a tool call.

Step four is where safety starts. The harness **validates** the arguments against a schema and checks that your role is even allowed that tool. Step five: anything with consequences, like filing a claim or applying for a policy, needs **your click**. The model can't skip that, and the approval is single-use and expires in five minutes.

Step six, **execute**: the agent calls the same public APIs you'd use, through the gateway, with *your* login token, so it can never see or do more than you can. And finally the **output guard**: any rupee amount in the answer must match real data, or it's removed. Every tool call is audited."

## 6. Knowledge retrieval, RAG (60 s)

*[Point at the teal KNOWLEDGE RETRIEVAL band.]*

"The assistant can also answer general questions, like 'what's the waiting period for pre-existing conditions?', from **approved documents only**: brochures, policy wordings, FAQs and underwriting guides.

Documents are validated when they're loaded, and they must be public or staff-only. Anything restricted is rejected outright. They're split into sections, stored in the agent's own database, and searched with filters for your role, the effective dates and the current version.

Every answer carries citation markers, and the harness itself appends the list of sources. If the model invents a citation, it's stripped out. And one rule matters most: **documents never answer questions about your own policy or claim.** Those always go to the live, authorized services."

## 7. Security, end to end (40 s)

*[Point at SECURITY, bottom left.]*

"Security is layered so no single mistake is fatal. The edge has TLS, headers and rate limits. Every service verifies the login token itself, so it doesn't trust the gateway alone. Every route checks roles, and ownership is checked in the service, so another customer's data simply returns 'not found'. Data is separated per service, passwords are hashed with Argon2id, and logs have personal data removed. The AI adds its own layer on top: the user's token, filtered tools, confirmations, grounding and audit."

## 8. Build and operate (40 s)

*[Point at the bottom row, left then middle.]*

"Every push runs CI: a secret scan, linting, tests with at least 80 percent coverage, and our validation harness. Images are slim, run as non-root, and are tagged with the git commit, so rollback means redeploying the previous tag.

For operations, every log line is JSON with a request ID, so you can follow one request across all the services. Each service exposes health and metrics endpoints.

*[Point at the grey boxes.]*

Grey means planned: vulnerability scanning, Kubernetes deployment and Azure monitoring are the next milestones."

## 9. Close (30 s)

*[Point at KEY PROPERTIES, bottom right.]*

"So, to sum up. Six independent services, each owning its data. Zero trust, with every service checking every request. Events delivered at least once, but applied exactly once. An AI that proposes while the harness decides, so nothing consequential happens without your click. It runs fully in demo mode with no API keys, and its knowledge answers cite approved documents only.

Thank you. Happy to take questions."

---

## Likely questions (backup answers)

**"Why not let the AI call the APIs directly?"**
"Because a model can be wrong or be manipulated by text it reads. The harness makes the safety rules code, not hopes: schema checks, role filters, mandatory confirmation and the user's own token."

**"What stops a malicious document from instructing the AI?"**
"Document text is wrapped and labelled as untrusted data, and the prompt forbids following instructions in it. Even if the model were fooled, it still can't skip the permission gate or the confirmation click. We test exactly that scenario."

**"Why a database per service instead of one shared database?"**
"Ownership is enforced by credentials, not by convention. One service's bug or breach can't touch another's data, and each service can move to its own server later without code changes."

**"Why keyword search instead of vector search for RAG?"**
"Our Postgres image has no vector extension, and a chat model like GPT-5 nano can't produce embeddings. Postgres full-text search needs no new infrastructure and is deterministic. Semantic search switches on by adding an embedding deployment in the same Azure AI Foundry resource, and pgvector is the documented path for a large corpus."

**"Is this production-ready?"**
"The application layer is built and tested end to end. Kubernetes, the full CI/CD pipeline and production hardening are the remaining milestones. That's what the grey boxes show."
