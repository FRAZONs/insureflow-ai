"""DemoProvider: deterministic rule-based router. No network. Drives the SAME tools and harness as a live model."""

from __future__ import annotations

import re
import uuid
from typing import Any

from tools.common import inr

from .base import Provider, ProviderResponse, ToolCall
from .nlp import (
    Slots,
    parse_amount,
    parse_claim_type,
    parse_date,
    parse_line,
    parse_uuid,
)

ASK_RISK_MARK = "I need a couple of details to price this"
CLAIM_ASK_MARKS = ("To file this claim I still need", "Which policy is this claim for")
CLAIM_DONE_MARK = "I've prepared your claim"
DESCRIBE_MARK = "describe what happened"

HELP_TEXT = (
    "I'm the InsureFlow assistant (demo mode). I can: explain our insurance products, quote the approved "
    "documents on terms like waiting periods or exclusions, get a quote "
    '(try: "I want health insurance with 10 lakh cover"), compare plans, show your policies, payments and '
    'claim status (e.g. "status of claim CLM-2026-000123"), help you file a claim, and prepare a policy '
    "application for you to confirm. I can't make payments, cancel policies or decide claims."
)
DEFAULT_COVER = {"LIFE": 10_000_000.0}
# General product-terms questions answered from approved documents (customer-specific questions match earlier).
KNOWLEDGE_RE = re.compile(
    r"\b(waiting periods?|exclusions?|excluded|not covered|is .+ covered|covered (under|by|in)|what does .+ cover"
    r"|policy wording|wordings?|brochure|faqs?|underwriting (guide|guidelines|rules)|terms and conditions"
    r"|free[- ]look|grace period|cooling[- ]off|pre-?existing|co-?pay(ment)?|sub-?limits?|deductibles?|room rent"
    r"|cashless|network hospitals?|documents? (required|needed)|claims? (process|procedure)|renewal|portability"
    r"|no[- ]claims? bonus)\b"
)
KNOWLEDGE_EXCERPTS = 2
EXCERPT_CHARS = 320


def _call(name: str, args: dict[str, Any]) -> ProviderResponse:
    return ProviderResponse(tool_calls=[ToolCall(id=f"demo_{uuid.uuid4().hex[:12]}", name=name, args=args)])


def _text(text: str) -> ProviderResponse:
    return ProviderResponse(text=text)


def _fmt_error(err: dict[str, Any]) -> str:
    return f"I couldn't complete that: {err.get('message', 'the service returned an error')}"


class DemoProvider(Provider):
    name = "demo"
    model = None

    def complete(self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ProviderResponse:
        available = {t["name"] for t in tools}
        last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
        history, text = messages[:last_user], messages[last_user]["content"]
        exchanges = messages[last_user + 1 :]
        results = {m["name"]: m["result"] for m in exchanges if m["role"] == "tool"}
        state = _State(history)
        t = text.lower()

        if re.search(r"\b(cancel|surrender)\b.*\bpolic|\bapprove\b.*\bclaim|\bsql\b|drop table|\bdelete\b", t):
            return _text(
                "I can't cancel policies, decide claims or change data directly. Those actions are handled by "
                "the relevant pages or by our team."
            )
        if re.search(r"\bpay\b|payment link|make a payment|pay now|pay my premium", t) and not re.search(
            r"payment history|my payments|past payments", t
        ):
            return self._pay(available, results)
        if state.in_claim_draft and not re.search(r"never ?mind|\bstop\b|\bcancel\b", t):
            return self._claim(text, history, state, available, results)
        if re.search(r"\b(apply|proceed|go ahead|buy this|purchase)\b", t) and not re.match(
            r"\s*(how|what|where|when|can i|do i)\b", t
        ):
            return self._apply(state, available, results)
        if re.search(r"clm-?\d|claim status|status of (my |the )?claim|track (my )?claim|where is my claim", t):
            return self._claim_status(text, available, results)
        if re.search(r"\b(file|submit|raise|lodge|register|make|new)\b.*\bclaim\b|\bi want to claim\b", t):
            return self._claim(text, history, state, available, results)
        if re.search(r"\b(my|show|list|view)\b.*\bpolic(y|ies)\b|\bpolicy status\b|\bmy cover", t):
            return self._policies(available, results)
        if re.search(r"payment history|my payments|past payments|transactions|what have i paid", t):
            return self._payments(available, results)
        if re.search(r"my profile|\bkyc\b|my details|my account", t):
            return self._profile(available, results)
        if KNOWLEDGE_RE.search(t):
            return self._knowledge(text, available, results)
        if re.search(r"explain|breakdown|why is my premium|how is .*premium", t):
            return self._explain(state)
        if re.search(r"\bcompare\b|\bversus\b|\bvs\b|difference between", t):
            return self._compare(text, history, available, results)
        if re.search(
            r"\b(what|which|list|show|available|offer)\b.*\b(products|plans|insurance|policies)\b", t
        ) and not (parse_amount(text) and parse_line(text)):
            return self._products(text, available, results)
        probe = Slots()
        probe.merge(text)
        continuing = ASK_RISK_MARK in state.last_assistant and probe.has_risk
        if continuing or (
            (parse_line(text) or parse_amount(text))
            and re.search(r"insur|cover|quote|premium|plan|need|want|buy|get|price|cost", t)
        ):
            return self._quote(text, history, available, results)
        return _text(HELP_TEXT)

    # ------------------------------------------------------------------ simple read flows
    def _simple(self, tool: str, available: set[str], results: dict[str, Any], render) -> ProviderResponse:
        if tool not in available:
            return _text("Your account role can't use that feature through the assistant.")
        if tool not in results:
            return _call(tool, {})
        res = results[tool]
        return _text(render(res["data"]) if res["ok"] else _fmt_error(res["error"]))

    def _policies(self, available, results):
        def render(data):
            pols = data["policies"]
            if not pols:
                return "I couldn't find any policies for you yet."
            lines = [f"- {p['policy_number'] or 'Application'} ({p['product_code']}): {p['status']}" for p in pols]
            pay = [p for p in pols if p["status"] == "PENDING_PAYMENT"]
            extra = f" To pay for a pending policy open /policies/{pay[0]['id']}/pay." if pay else ""
            return f"You have {len(pols)} polic{'y' if len(pols) == 1 else 'ies'}:\n" + "\n".join(lines) + extra

        return self._simple("get_customer_policies", available, results, render)

    def _payments(self, available, results):
        def render(data):
            pays = data["payments"]
            if not pays:
                return "You have no payments yet."
            lines = [f"- {inr(p['amount']['amount'])}: {p['status']}" for p in pays if p.get("amount")]
            return f"Here are your {len(pays)} most recent payment(s):\n" + "\n".join(lines)

        return self._simple("get_payment_history", available, results, render)

    def _profile(self, available, results):
        def render(d):
            return f"Your profile: {d.get('full_name')}, KYC status {d.get('kyc_status')}."

        return self._simple("get_customer_profile", available, results, render)

    def _products(self, text, available, results):
        line = parse_line(text)
        if "search_insurance_products" not in results:
            return _call("search_insurance_products", {"line": line} if line else {})
        res = results["search_insurance_products"]
        if not res["ok"]:
            return _text(_fmt_error(res["error"]))
        prods = res["data"]["products"]
        names = ", ".join(p["name"] for p in prods) or "none right now"
        return _text(
            f'We currently offer: {names}. Tell me what cover you need, e.g. "health insurance with 10 lakh cover".'
        )

    def _pay(self, available, results):
        if "get_customer_policies" not in available:
            return _text("Payments are made on the payment page of a policy; I can't take payments myself.")
        if "get_customer_policies" not in results:
            return _call("get_customer_policies", {"status": "PENDING_PAYMENT"})
        res = results["get_customer_policies"]
        if not res["ok"]:
            return _text(_fmt_error(res["error"]))
        pols = res["data"]["policies"]
        if not pols:
            return _text(
                "You have no policy awaiting payment. I can't take payments myself; payment is done on the policy's payment page."
            )
        link = f"/policies/{pols[0]['id']}/pay"
        return _text(f"I can't take payments myself, but you can pay for your pending policy here: {link}")

    # ------------------------------------------------------------------ knowledge (RAG)
    def _knowledge(self, text, available, results):
        if "search_knowledge_base" not in available:
            return _text("The document knowledge base isn't available for your role.")
        if "search_knowledge_base" not in results:
            return _call("search_knowledge_base", {"query": text.strip()[:300]})
        res = results["search_knowledge_base"]
        if not res["ok"]:
            return _text(_fmt_error(res["error"]))
        data = res["data"]
        how = (
            " (semantic search)"
            if data["retrieval_mode"] == "semantic"
            else " (keyword search: semantic search is not configured here, so wording matters)"
        )
        passages = data["passages"]
        if not passages:
            return _text(
                f"I couldn't find this in the approved insurance documents{how}, so I can't answer it reliably. "
                "Please rephrase, or check the policy wording or contact our team."
            )
        lines = [f'- "{_clip(p["excerpt"])}" [{p["citation"]}]' for p in passages[:KNOWLEDGE_EXCERPTS]]
        return _text(
            f"Here is what the approved documents say{how}:\n"
            + "\n".join(lines)
            + "\nThese are general terms quoted from the documents, not a decision about your own policy or claim."
        )

    # ------------------------------------------------------------------ claim status
    def _claim_status(self, text, available, results):
        if "get_claim_status" not in available:
            return _text("Claim lookups are not available for your role.")
        if "get_claim_status" not in results:
            number = re.search(r"\bclm-[a-z0-9-]*\d[a-z0-9-]*", text, re.IGNORECASE)
            cid = parse_uuid(text)
            if number:
                return _call("get_claim_status", {"claim_number": number.group(0).upper()})
            if cid:
                return _call("get_claim_status", {"claim_id": cid})
            return _text("Which claim? Please give me the claim number (like CLM-2026-000123).")
        res = results["get_claim_status"]
        if not res["ok"]:
            return _text(_fmt_error(res["error"]))
        c = res["data"]
        out = f"Claim {c['claim_number']} is {c['status']}. Claimed amount: {inr(c['claimed_amount']['amount'])}."
        if c.get("approved_amount"):
            out += f" Approved amount: {inr(c['approved_amount']['amount'])}."
        return _text(out)

    # ------------------------------------------------------------------ explain premium
    def _explain(self, state):
        q = state.last_quote
        if not q:
            return _text(
                'I don\'t have a quote in this conversation yet. Ask me for one, e.g. "health insurance with 10 lakh cover".'
            )
        lines = [f"- {b['label']}: {b['value']} ({b['effect']})" for b in q.get("breakdown", [])]
        return _text(
            f"Your premium of {inr(q['premium']['amount'])} for {inr(q['sum_insured']['amount'])} cover "
            f"({q['product_code']}) was built from:\n" + "\n".join(lines)
        )

    # ------------------------------------------------------------------ apply
    def _apply(self, state, available, results):
        if "start_policy_application" not in available:
            return _text("Applications can be started by customers or their agents, not from this account.")
        if "start_policy_application" in results:
            res = results["start_policy_application"]
            if not res["ok"]:
                return _text(_fmt_error(res["error"]))
            return _text(
                "I've prepared your policy application. Nothing is submitted yet: please press Confirm on the card "
                "(it expires in a few minutes) or Reject to cancel."
            )
        q = state.last_quote
        if not q:
            return _text("I don't have a quote to apply for yet. Ask me for a quote first.")
        if q.get("decision") == "REJECTED":
            return _text("That quote was declined by underwriting, so I can't start an application for it.")
        return _call("start_policy_application", {"quote_id": q["id"]})

    # ------------------------------------------------------------------ quote / compare
    def _slots(self, text, history) -> Slots:
        users = [m["content"] for m in history if m["role"] == "user"] + [text]
        anchor = 0
        for i in range(len(users) - 1, -1, -1):
            if parse_line(users[i]):
                anchor = i
                break
        slots = Slots()
        for u in users[anchor:]:
            slots.merge(u)
        return slots

    @staticmethod
    def _ask_risk(name: str) -> ProviderResponse:
        return _text(
            f"{ASK_RISK_MARK}: your age (or date of birth) and whether you smoke, so I can price {name}. "
            "For example: \"I'm 34 and I don't smoke\"."
        )

    def _quote(self, text, history, available, results):
        if "generate_quote" not in available:
            return _text(
                "Quotes can be requested by customers and agents. I can still show products and compare plans."
            )
        s = self._slots(text, history)
        if "search_insurance_products" not in results:
            return _call("search_insurance_products", {"line": s.line} if s.line else {})
        sr = results["search_insurance_products"]
        if not sr["ok"]:
            return _text(_fmt_error(sr["error"]))
        products = sr["data"]["products"]
        if not s.line:
            return _text(
                "Which type of insurance are you looking for: life, health, motor or travel? The plans above may help."
            )
        if s.amount is None:
            return _text(f'How much cover would you like (for example "10 lakh")? Here are our {s.line.lower()} plans.')
        paise = round(s.amount * 100)
        fits = [p for p in products if p["min_sum_insured"]["amount"] <= paise <= p["max_sum_insured"]["amount"]]
        if s.plan_hint:
            hinted = [p for p in fits if s.plan_hint in f"{p['name']} {p['code']}".lower()]
            fits = hinted or fits
        if not fits:
            lo = min((p["min_sum_insured"]["amount"] for p in products), default=0)
            hi = max((p["max_sum_insured"]["amount"] for p in products), default=0)
            return _text(
                f"No {s.line.lower()} plan covers {inr(paise)}. Our plans cover between {inr(lo)} and {inr(hi)}."
            )
        chosen = fits[0]
        if "generate_quote" not in results:
            terms = chosen["term_options_years"] or [1]
            term = s.term if s.term in terms else terms[0]
            return _call(
                "generate_quote",
                {
                    "product_code": chosen["code"],
                    "sum_insured": s.amount,
                    "term_years": term,
                    "risk_inputs": s.risk_inputs(s.line),
                },
            )
        qr = results["generate_quote"]
        if not qr["ok"]:
            if qr["error"]["code"] == "RISK_INPUT_REQUIRED":
                return self._ask_risk(chosen["name"])
            return _text(_fmt_error(qr["error"]))
        q = qr["data"]
        name = next((p["name"] for p in products if p["code"] == q["product_code"]), q["product_code"])
        out = (
            f"I found {len(products)} plan(s) and priced {name} for a cover of {inr(q['sum_insured']['amount'])} "
            f"over {q['term_years']} year(s): the premium is {inr(q['premium']['amount'])} "
            f"(underwriting decision: {q['decision']})."
        )
        if q["decision"] == "REJECTED":
            reasons = "; ".join(q.get("decision_reasons") or [])
            return _text(f"{out} Unfortunately this can't be offered. {reasons}".strip())
        if q["decision"] != "APPROVED" and q.get("decision_reasons"):
            out += " " + "; ".join(q["decision_reasons"]) + "."
        return _text(
            f'{out} Would you like to apply? Reply "Yes, apply" and I\'ll prepare the application for you to confirm, or ask me to explain the premium.'
        )

    def _compare(self, text, history, available, results):
        s = self._slots(text, history)
        line = s.line or "HEALTH"
        if "search_insurance_products" not in results:
            return _call("search_insurance_products", {"line": line})
        sr = results["search_insurance_products"]
        if not sr["ok"]:
            return _text(_fmt_error(sr["error"]))
        products = [p for p in sr["data"]["products"] if p["line"] == line][:4]
        if len(products) < 2:
            return _text(f"There are not enough {line.lower()} plans to compare right now.")
        lo = max(p["min_sum_insured"]["amount"] for p in products)
        hi = min(p["max_sum_insured"]["amount"] for p in products)
        defaulted = s.amount is None
        want = round((s.amount if s.amount is not None else DEFAULT_COVER.get(line, 500_000.0)) * 100)
        paise = hi if lo > hi else min(max(want, lo), hi)
        common = set(products[0]["term_options_years"])
        for p in products[1:]:
            common &= set(p["term_options_years"])
        terms = sorted(common) or products[0]["term_options_years"] or [1]
        term = s.term if s.term in terms else terms[0]
        if "compare_policies" not in results:
            return _call(
                "compare_policies",
                {
                    "product_codes": [p["code"] for p in products],
                    "sum_insured": paise / 100,
                    "term_years": term,
                    "risk_inputs": s.risk_inputs(line),
                },
            )
        cr = results["compare_policies"]
        if not cr["ok"]:
            if cr["error"]["code"] == "RISK_INPUT_REQUIRED":
                return self._ask_risk(f"these {line.lower()} plans")
            return _text(_fmt_error(cr["error"]))
        opts = cr["data"]["options"]
        lines = [f"- {o['name']}: {inr(o['premium']['amount'])} ({o['decision']})" for o in opts]
        note = " (I assumed this cover amount; tell me yours to refine.)" if defaulted else ""
        return _text(
            f"Comparison for {inr(opts[0]['sum_insured']['amount'])} cover over {term} year(s){note}:\n"
            + "\n".join(lines)
        )

    # ------------------------------------------------------------------ claim drafting
    def _claim(self, text, history, state, available, results):
        if "submit_claim" not in available:
            return _text("Claims can be filed by customers or their agents, not from this account.")
        if "submit_claim" in results:
            res = results["submit_claim"]
            if not res["ok"]:
                return _text(_fmt_error(res["error"]))
            return _text(
                f"{CLAIM_DONE_MARK}. Nothing is filed yet: please review the details and press Confirm "
                "(or Reject to cancel)."
            )
        window = state.claim_window(history, text)
        draft = _claim_draft(window, state.last_asked_description)
        policies = state.policies_known()
        if "get_customer_policies" in results and results["get_customer_policies"]["ok"]:
            policies = results["get_customer_policies"]["data"]["policies"]
        if not draft["policy_id"]:
            draft["policy_id"] = _resolve_policy(window, policies)
        if not draft["policy_id"] and "get_customer_policies" not in results and not policies:
            return _call("get_customer_policies", {"status": "ACTIVE"})
        if not draft["policy_id"]:
            if len(policies) == 1:
                draft["policy_id"] = policies[0]["id"]
            elif not policies:
                return _text("I couldn't find an active policy to file a claim against.")
            else:
                nums = ", ".join(str(p["policy_number"] or p["id"]) for p in policies)
                return _text(f"Which policy is this claim for? Reply with the policy number ({nums}).")
        missing = []
        if draft["amount"] is None:
            missing.append("the claimed amount")
        if not draft["incident_date"]:
            missing.append("the incident date (YYYY-MM-DD)")
        if not draft["description"]:
            missing.append(f"a short description - please {DESCRIBE_MARK}")
        if missing:
            return _text(f"{CLAIM_ASK_MARKS[0]}: " + "; ".join(missing) + ".")
        return _call(
            "submit_claim",
            {
                "policy_id": draft["policy_id"],
                "incident_date": draft["incident_date"],
                "amount": draft["amount"],
                "description": draft["description"],
                "claim_type": draft["claim_type"] or "OTHER",
            },
        )


_CLAIM_TRIGGER = re.compile(
    r"\b(?:file|submit|raise|lodge|register|make|new)\b.*\bclaim\b|\bi want to claim\b", re.IGNORECASE
)
_POLICY_NUMBER = re.compile(r"\b[A-Z]{2,6}-[A-Z0-9-]*\d[A-Z0-9-]*\b")


def _clip(text: str) -> str:
    """Shorten an excerpt at a word boundary (never mid-number, so figures stay verifiable by the guard)."""
    text = " ".join(text.split())
    if len(text) <= EXCERPT_CHARS:
        return text
    cut = text[:EXCERPT_CHARS]
    return cut[: cut.rfind(" ")].rstrip(",;:") + " …"


def _resolve_policy(window: list[str], policies: list[dict[str, Any]]) -> str | None:
    for u in reversed(window):
        pid = parse_uuid(u)
        if pid:
            return pid
        for m in _POLICY_NUMBER.finditer(u.upper()):
            for p in policies:
                if p.get("policy_number") and p["policy_number"].upper() == m.group(0):
                    return p["id"]
    return None


def _claim_draft(window: list[str], asked_description: bool) -> dict[str, Any]:
    draft: dict[str, Any] = {
        "policy_id": None,
        "amount": None,
        "incident_date": None,
        "description": None,
        "claim_type": None,
    }
    for i, u in enumerate(window):
        amount = parse_amount(u)
        if amount is not None:
            draft["amount"] = amount
        date_value = parse_date(u)
        if date_value:
            draft["incident_date"] = date_value
        ctype = parse_claim_type(u)
        if ctype:
            draft["claim_type"] = ctype
        m = re.search(r"(?:because|description[:,]?|reason[:,]?)\s+(.+)$", u, re.IGNORECASE | re.DOTALL)
        if m and len(m.group(1).strip()) >= 10:
            draft["description"] = m.group(1).strip()
        elif asked_description and i == len(window) - 1:
            stripped = re.sub(r"(?:₹|rs\.?|inr)\s*[\d,.]+|\d{4}-\d{2}-\d{2}|[0-9a-f-]{36}", " ", u, flags=re.IGNORECASE)
            stripped = " ".join(stripped.split())
            if len(stripped) >= 10:
                draft["description"] = stripped
    return draft


class _State:
    """Facts derived from persisted history (cards the harness built from earlier tool results)."""

    def __init__(self, history: list[dict[str, Any]]):
        self.history = history
        assistants = [m for m in history if m["role"] == "assistant"]
        self.last_assistant = assistants[-1]["content"] if assistants else ""
        self.last_quote = None
        for m in reversed(assistants):
            for card in m.get("cards") or []:
                if card.get("type") == "quote":
                    self.last_quote = card["quote"]
                    break
            if self.last_quote:
                break
        self.in_claim_draft = any(mark in self.last_assistant for mark in CLAIM_ASK_MARKS)
        self.last_asked_description = DESCRIBE_MARK in self.last_assistant

    def policies_known(self) -> list[dict[str, Any]]:
        for m in reversed(self.history):
            for card in m.get("cards") or []:
                if card.get("type") == "policies":
                    return card["items"]
        return []

    def claim_window(self, history: list[dict[str, Any]], text: str) -> list[str]:
        start = 0
        for i, m in enumerate(history):
            if m["role"] == "assistant" and CLAIM_DONE_MARK in m["content"]:
                start = i + 1
        trigger = None
        for i in range(start, len(history)):
            if history[i]["role"] == "user" and _CLAIM_TRIGGER.search(history[i]["content"]):
                trigger = i
        begin = trigger if trigger is not None else len(history)
        return [m["content"] for m in history[begin:] if m["role"] == "user"] + [text]
