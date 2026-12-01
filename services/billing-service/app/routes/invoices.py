"""Invoice endpoint: JSON, or a printable HTML view with `Accept: text/html` (FR-BIL-06)."""

from __future__ import annotations

from flask import make_response, request
from flask_smorest import Blueprint
from markupsafe import escape

from insureflow_common.auth import current_principal, require_roles

from ..schemas import InvoiceSchema
from ..services import payments_service

blp = Blueprint("invoices", __name__, url_prefix="/api/invoices", description="Invoices")


def _rupees(money: dict) -> str:
    amount = money["amount"]
    return f"{money['currency']} {amount // 100:,}.{amount % 100:02d}"


def _html(invoice: dict) -> str:
    rows = "".join(
        f"<tr><td>{escape(line['description'])}</td><td class='r'>{escape(_rupees(line['amount']))}</td></tr>"
        for line in invoice["lines"]
    )
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>Invoice {escape(invoice['invoice_number'])}</title>"
        "<style>body{font-family:sans-serif;margin:2rem}table{border-collapse:collapse}"
        "td{padding:4px 16px;border-bottom:1px solid #ddd}.r{text-align:right}</style></head><body>"
        f"<h1>Invoice {escape(invoice['invoice_number'])}</h1>"
        f"<p>Issued: {escape(invoice['issued_at'].strftime('%Y-%m-%d'))}<br>"
        f"Policy: {escape(str(invoice['policy_id']))}<br>Payment: {escape(str(invoice['payment_id']))}</p>"
        f"<table>{rows}</table>"
        "<p><em>InsureFlow AI demo. Simulated payment; no real money was charged.</em></p>"
        "</body></html>"
    )


@blp.route("/<uuid:invoice_id>", methods=["GET"])
@require_roles("CLIENT", "ADMIN")
@blp.response(200, InvoiceSchema)
def get_invoice(invoice_id):
    invoice = payments_service.get_invoice(current_principal(), invoice_id)
    if request.accept_mimetypes.best_match(["application/json", "text/html"]) == "text/html":
        resp = make_response(_html(invoice))
        resp.headers["Content-Type"] = "text/html; charset=utf-8"
        return resp
    return invoice
