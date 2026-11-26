# Copyright (c) 2026, Blokbay
# License: MIT. See license.txt
"""Stablecoin invoices: "Pay with Blokbay" on a submitted Sales Invoice.

The button creates a Blokbay invoice (POST /api/v1/invoices) with the customer, lines and taxes of the Sales Invoice, keeps the
payment link on the Sales Invoice (form, print format / PDF and email) and records a Payment Entry when the signed webhook
invoice.paid arrives (the invoice is read again from the API first, see blokbay.api.webhook).
"""

import hashlib
import re

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate, strip_html
from markupsafe import Markup, escape

from blokbay import client

STATUS_OPEN, STATUS_PAID, STATUS_VOID = "Open", "Paid", "Void"

# Web addresses and domain names are refused by the API in texts (error "links"): they are removed.
_URL_RE = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
_DOMAIN_RE = re.compile(r"(?i)\b[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*\.[a-z]{2,24}\b(?:/\S*)?")
_EMAIL_RE = re.compile(r"(?i)\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")


def clean_text(value, limit):
	text = strip_html(str(value or ""))
	text = _EMAIL_RE.sub(" ", text)
	text = _URL_RE.sub(" ", text)
	text = _DOMAIN_RE.sub(" ", text)
	return re.sub(r"\s+", " ", text).strip()[:limit]


def _fmt(value, decimals):
	return f"{flt(value, decimals):.{decimals}f}"


def _qty(value):
	return f"{flt(value, 3):.3f}".rstrip("0").rstrip(".")


def amount_due(si):
	"""What the customer still owes: the rounded total (or grand total) or, after a partial payment, the outstanding amount."""
	total = flt(si.grand_total if cint(si.disable_rounded_total) or not flt(si.rounded_total) else si.rounded_total)
	return total, min(flt(si.outstanding_amount), total)


def can_pay(si):
	return (
		si.docstatus == 1
		and not cint(si.is_return)
		and flt(si.outstanding_amount) > 0
		and si.get("blokbay_status") != STATUS_OPEN
	)


def _customer_email(si):
	email = (si.get("contact_email") or "").strip()
	if not email and si.customer:
		email = (frappe.db.get_value("Customer", si.customer, "email_id") or "").strip()
	if not email and si.get("contact_person"):
		email = (frappe.db.get_value("Contact", si.contact_person, "email_id") or "").strip()
	return email


def _lines(si, decimals, total, due):
	"""Each item with its net amount (discounts included) and one line with the taxes, so the Blokbay total is exactly the
	amount of the Sales Invoice. Falls back to one line with the whole amount when that is not possible."""
	one_line = [{"description": clean_text(_("Invoice {0}").format(si.name), 300), "quantity": 1, "unit_price": _fmt(due, decimals), "tax_rate": 0}]
	if flt(due, decimals) != flt(total, decimals):
		# Partly paid: only the balance.
		return [{"description": clean_text(_("Balance due for invoice {0}").format(si.name), 300), "quantity": 1, "unit_price": _fmt(due, decimals), "tax_rate": 0}]
	lines, summed = [], 0.0
	for item in si.get("items") or []:
		net = flt(item.net_amount, decimals)
		if not net:
			continue
		if net < 0:
			return one_line
		name = clean_text(item.item_name or item.description or item.item_code or _("Item"), 250) or _("Item")
		qty, rate = flt(item.qty, 3), flt(item.net_rate, decimals)
		if qty > 0 and flt(qty * rate, decimals) == net and flt(item.net_rate) == rate and flt(item.qty) == qty:
			lines.append({"description": name, "quantity": _qty(qty), "unit_price": _fmt(rate, decimals), "tax_rate": 0})
		else:
			lines.append({"description": f"{name} ({_qty(item.qty)})"[:300], "quantity": 1, "unit_price": _fmt(net, decimals), "tax_rate": 0})
		summed += net
	rest = flt(total - summed, decimals)
	if rest < 0 or not lines:
		return one_line
	if rest > 0:
		label = _("Taxes") if flt(si.total_taxes_and_charges) else _("Rounding adjustment")
		lines.append({"description": label, "quantity": 1, "unit_price": _fmt(rest, decimals), "tax_rate": 0})
	if len(lines) > 50:
		return one_line
	return lines


def invoice_payload(si):
	currency = (si.currency or "").upper()
	if currency not in client.CURRENCY_DECIMALS:
		frappe.throw(_("Blokbay invoices accept {0}, not {1}.").format(", ".join(client.CURRENCY_DECIMALS), currency))
	decimals = client.CURRENCY_DECIMALS[currency]
	email = _customer_email(si)
	if not email:
		frappe.throw(_("Add an email address to the customer or to the invoice contact: Blokbay needs it for the payment link."))
	total, due = amount_due(si)
	if flt(due, decimals) <= 0:
		frappe.throw(_("The invoice has no amount to pay."))
	company = frappe.get_cached_doc("Company", si.company)
	payload = {
		"customer": {
			"name": clean_text(si.customer_name or si.customer, 200),
			"email": email[:200],
			"address": clean_text(si.get("address_display"), 500),
			"tax_id": clean_text(si.get("tax_id"), 60),
		},
		"issuer": {
			"name": clean_text(company.company_name, 200),
			"email": (company.get("email") or "")[:200],
			"address": clean_text(si.get("company_address_display"), 500),
			"tax_id": clean_text(company.get("tax_id"), 60),
		},
		"currency": currency,
		"lines": _lines(si, decimals, total, due),
		"number": re.sub(r"[^A-Za-z0-9/._-]", "", si.name or "")[:40],
		"external_ref": f"erpnext:{si.name}"[:100],
		"send": False,
	}
	if not payload["issuer"]["email"] or "@" not in payload["issuer"]["email"]:
		payload["issuer"].pop("email")
	if si.posting_date:
		payload["issue_date"] = str(getdate(si.posting_date))
	if si.get("due_date") and (not si.posting_date or getdate(si.due_date) >= getdate(si.posting_date)):
		payload["due_date"] = str(getdate(si.due_date))
	lang = (si.get("language") or frappe.db.get_value("Customer", si.customer, "language") or "").split("-")[0].lower()
	if lang in client.LANGS:
		payload["lang"] = lang
	if si.get("remarks") and si.remarks != "No Remarks":
		notes = clean_text(si.remarks, 1000)
		if notes:
			payload["notes"] = notes
	return payload


def create_blokbay_invoice(si):
	"""Creates the Blokbay invoice of a submitted Sales Invoice (no email from Blokbay: ERPNext sends its own, with the link)."""
	if not can_pay(si):
		frappe.throw(_("Only submitted Sales Invoices that are not paid yet can be paid with Blokbay."))
	settings = client.get_settings()
	payload = invoice_payload(si)
	attempt = cint(si.get("blokbay_attempt")) + 1
	site = hashlib.sha256((frappe.local.site or "").encode()).hexdigest()[:10]
	key = f"erpnext:{site}:{si.name}:{attempt}"
	try:
		try:
			data = client.request("POST", "/api/v1/invoices", payload=payload, idempotency_key=key, settings=settings)
		except client.BlokbayError as e:
			if e.code != "number":
				raise
			# The number is already used by another Blokbay invoice (e.g. a voided one): Blokbay numbers this one.
			payload.pop("number", None)
			data = client.request("POST", "/api/v1/invoices", payload=payload, idempotency_key=key + ":auto", settings=settings)
	except client.BlokbayError as e:
		if e.code == "no_wallet":
			frappe.throw(_("Add your wallet in the Blokbay panel first, then try again."))
		frappe.throw(str(e))
	if not client.INVOICE_ID_RE.match(data.get("id") or "") or not client.valid_pay_url(data.get("url"), settings):
		frappe.throw(_("Unexpected answer from the Blokbay API."))
	frappe.db.set_value(
		"Sales Invoice",
		si.name,
		{"blokbay_invoice_id": data["id"], "blokbay_payment_url": data["url"], "blokbay_status": STATUS_OPEN, "blokbay_attempt": attempt},
		update_modified=False,
	)
	si.add_comment("Info", _("Blokbay payment link created: {0} (USDC or USDT).").format(data["url"]))
	return data


def apply_invoice(si_name, data):
	"""Invoice read again from the API after a signed webhook: paid records the payment once, void removes the link."""
	row = frappe.db.sql(
		"select name, blokbay_status, blokbay_invoice_id from `tabSales Invoice` where name=%s for update", si_name, as_dict=True
	)
	if not row or row[0].blokbay_invoice_id != data.get("id"):
		return "unknown invoice"
	status = row[0].blokbay_status
	si = frappe.get_doc("Sales Invoice", si_name)
	if data.get("status") == "paid" and status != STATUS_PAID:
		frappe.db.set_value("Sales Invoice", si_name, "blokbay_status", STATUS_PAID, update_modified=False)
		pay = data.get("payment") or {}
		si.add_comment(
			"Info",
			_("Paid with Blokbay: {0} {1} in {2} on {3}, transaction {4}.").format(
				data.get("total") or "", data.get("currency") or "", pay.get("coin") or "", pay.get("network") or "", pay.get("tx") or ""
			),
		)
		_register_payment(si, data)
		return "paid"
	if data.get("status") == "void" and status == STATUS_OPEN:
		frappe.db.set_value("Sales Invoice", si_name, {"blokbay_status": STATUS_VOID, "blokbay_payment_url": None}, update_modified=False)
		si.add_comment("Info", _("The Blokbay payment link was cancelled."))
		return "void"
	return "duplicate"


def _payment_account(settings, company):
	account = settings.get("payment_account")
	if account and frappe.db.get_value("Account", account, "company") == company:
		return account
	if settings.get("mode_of_payment"):
		from erpnext.accounts.doctype.sales_invoice.sales_invoice import get_bank_cash_account

		try:
			return (get_bank_cash_account(settings.mode_of_payment, company) or {}).get("account")
		except Exception:
			return None
	return None


def _register_payment(si, data):
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

	def note(msg):
		si.add_comment("Info", msg)

	if si.docstatus != 1:
		note(_("Paid with Blokbay, but the Sales Invoice is not submitted: record the payment by hand."))
		return
	if (data.get("currency") or "").upper() != (si.currency or "").upper():
		note(_("Paid with Blokbay in another currency: record the payment by hand."))
		return
	outstanding = flt(si.outstanding_amount, si.precision("outstanding_amount"))
	amount = min(outstanding, flt(data.get("total")))
	if amount <= 0:
		return
	pay = data.get("payment") or {}
	tx = (pay.get("tx") or data.get("id") or "")[:140]
	if frappe.db.exists("Payment Entry", {"reference_no": tx, "docstatus": 1, "party": si.customer}):
		return
	settings = client.get_settings()
	paid_at = (pay.get("paid_at") or data.get("paid_at") or "")[:10]
	frappe.db.savepoint("blokbay_payment")
	try:
		pe = get_payment_entry("Sales Invoice", si.name, party_amount=amount, bank_account=_payment_account(settings, si.company))
		if settings.get("mode_of_payment"):
			pe.mode_of_payment = settings.mode_of_payment
		pe.reference_no = tx
		pe.reference_date = getdate(paid_at) if paid_at else nowdate()
		pe.posting_date = nowdate()
		pe.remarks = _("Blokbay invoice {0}, {1} on {2}, transaction {3}").format(
			data.get("number") or data.get("id"), pay.get("coin") or "", pay.get("network") or "", tx
		)
		pe.flags.ignore_permissions = True
		pe.insert()
		pe.submit()
	except Exception:
		frappe.log_error(title="Blokbay: Payment Entry not created", message=frappe.get_traceback())
		frappe.db.rollback(save_point="blokbay_payment")
		note(_("Paid with Blokbay, but the Payment Entry could not be created (see the Error Log): record it by hand."))
		return
	note(_("Payment Entry {0} created by Blokbay.").format(pe.name))


def on_sales_invoice_cancel(doc, method=None):
	"""A cancelled Sales Invoice voids its open Blokbay invoice, so the customer can no longer pay it. The link goes away at once;
	the API call runs after the commit, so a webhook sent by Blokbay meanwhile never waits for this transaction."""
	if not doc.get("blokbay_invoice_id") or doc.get("blokbay_status") != STATUS_OPEN:
		return
	inv_id = doc.blokbay_invoice_id
	frappe.db.set_value("Sales Invoice", doc.name, {"blokbay_status": STATUS_VOID, "blokbay_payment_url": None}, update_modified=False)
	# The cancel flow keeps using this document object (and caches it): keep it in step with the database.
	doc.blokbay_status, doc.blokbay_payment_url = STATUS_VOID, None
	doc.add_comment("Info", _("The Blokbay payment link was cancelled."))
	settings = client.get_settings()

	def void_at_blokbay():
		try:
			client.request("POST", f"/api/v1/invoices/{inv_id}/void", settings=settings)
		except client.BlokbayError as e:
			if e.status not in (404, 409):
				frappe.logger("blokbay").error(f"Blokbay invoice {inv_id} not voided: {e}. Void it in the Blokbay panel.")

	frappe.db.after_commit.add(void_at_blokbay)


def pay_link_html(url):
	label = escape(_("Pay in USDC/USDT"))
	link = escape(url)
	return Markup(
		'<p style="margin:16px 0"><a href="{0}" style="display:inline-block;padding:10px 18px;background:#111;color:#fff;'
		'border-radius:6px;text-decoration:none;font-weight:600">{1}</a></p>'
		'<p style="font-size:12px;color:#555">{2} <a href="{0}">{0}</a></p>'
	).format(link, label, escape(_("Payment link:")))


def blokbay_pay_button(doc, status=None):
	"""Jinja helper for print formats, notifications and email templates.

	Print formats and notifications: {{ blokbay_pay_button(doc) }}
	Email templates (the fields are the context): {{ blokbay_pay_button(blokbay_payment_url, blokbay_status) }}
	Empty unless the Blokbay invoice is open.
	"""
	if isinstance(doc, str):
		url = doc
	elif doc:
		url, status = doc.get("blokbay_payment_url"), doc.get("blokbay_status")
	else:
		url = None
	if url and status == STATUS_OPEN:
		return pay_link_html(url)
	return ""


def add_link_to_email(doc, method=None):
	"""Emails sent from a Sales Invoice (Email dialog, also with an Email Template) carry the payment link."""
	if doc.reference_doctype != "Sales Invoice" or not doc.reference_name:
		return
	if doc.communication_medium != "Email" or doc.sent_or_received != "Sent":
		return
	values = frappe.db.get_value("Sales Invoice", doc.reference_name, ["blokbay_payment_url", "blokbay_status"], as_dict=True)
	if not values or not values.blokbay_payment_url or values.blokbay_status != STATUS_OPEN:
		return
	if values.blokbay_payment_url in (doc.content or ""):
		return
	doc.content = (doc.content or "") + str(pay_link_html(values.blokbay_payment_url))
