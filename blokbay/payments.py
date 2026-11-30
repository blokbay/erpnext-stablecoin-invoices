# Copyright (c) 2026, Blokbay
# License: MIT. See license.txt
"""Blokbay payment gateway for ERPNext Payment Requests (Sales Invoice, Sales Order, webshop checkout, portal "Pay").

ERPNext 15 finds the controller of a Payment Gateway through the Frappe "payments" app: the gateway "Blokbay" has no controller, so
its controller is the single doctype "Blokbay Settings" (see blokbay_settings.py: validate_transaction_currency, get_payment_url).

The payment URL of a Payment Request is a link to this site (checkout below), never a Blokbay URL: a Blokbay payment expires after
24 hours, while a Payment Request email can be opened days later. The customer clicks, the payment is created at that moment
(POST /api/v1/payments from the server, idempotent) and the browser goes to the Blokbay payment page. When the customer comes back,
and when the signed webhook payment.paid arrives, the payment is read again from the API and the Payment Request is paid once:
ERPNext creates and submits the Payment Entry (and, for a webshop order, the Sales Invoice).
"""

import hashlib
import hmac
from urllib.parse import urlencode

import frappe
from frappe import _
from frappe.utils import cint, flt, get_url, getdate, nowdate
from frappe.utils.password import get_encryption_key

from blokbay import client

GATEWAY = "Blokbay"
STATUS_PAID, STATUS_PENDING, STATUS_EXPIRED = "paid", "pending", "expired"
CHECKOUT_PATH = "/api/method/blokbay.payments.checkout"
RETURN_PATH = "/api/method/blokbay.payments.payment_return"


def gateway_available():
	"""ERPNext 15 keeps the Payment Gateway doctype in the Frappe "payments" app."""
	return "payments" in frappe.get_installed_apps() and bool(frappe.db.exists("DocType", "Payment Gateway"))


def ensure_gateway():
	"""Payment Gateway "Blokbay" (created on install and on every migrate, as soon as the payments app is there)."""
	if not gateway_available() or frappe.db.exists("Payment Gateway", GATEWAY):
		return
	frappe.get_doc({"doctype": "Payment Gateway", "gateway": GATEWAY}).insert(ignore_permissions=True)


def link_token(pr_name):
	"""Token of the checkout and return links of a Payment Request (the names of Payment Requests are easy to guess)."""
	key = (get_encryption_key() or "").encode()
	return hmac.new(key, f"blokbay-payment-request:{pr_name}".encode(), hashlib.sha256).hexdigest()[:32]


def _check_token(pr_name, token):
	return bool(pr_name) and isinstance(token, str) and hmac.compare_digest(link_token(pr_name), token)


def checkout_url(pr_name):
	return get_url(CHECKOUT_PATH + "?" + urlencode({"pr": pr_name, "t": link_token(pr_name)}))


def amount_str(amount, currency):
	decimals = client.CURRENCY_DECIMALS[currency]
	return f"{flt(amount, decimals):.{decimals}f}"


def validate_currency(currency):
	if (currency or "").upper() not in client.CURRENCY_DECIMALS:
		frappe.throw(_("Blokbay accepts payments in {0}, not {1}.").format(", ".join(client.CURRENCY_DECIMALS), currency))


def validate_minimum(currency, amount):
	# The minimum is the equivalent of 1.00 USD: Blokbay checks it at the exchange rate, here only for USD.
	if (currency or "").upper() == "USD" and flt(amount, 2) < 1:
		frappe.throw(_("The minimum amount of a Blokbay payment is 1.00 USD."))


def _payable(pr):
	return (
		pr.docstatus == 1
		and pr.get("payment_request_type") == "Inward"
		and pr.get("payment_gateway") == GATEWAY
		and pr.status not in ("Paid", "Cancelled")
		and flt(pr.grand_total) > 0
	)


def _page(title, message, success=None, status=200, pr=None):
	"""Message page for the customer, with a link back to the order or invoice in the portal when there is one."""
	action, label = "/", _("Home")
	if pr and pr.reference_doctype in ("Sales Order", "Sales Invoice"):
		action = ("/orders/" if pr.reference_doctype == "Sales Order" else "/invoices/") + pr.reference_name
		label = _("View {0}").format(_(pr.reference_doctype))
	frappe.respond_as_web_page(title, frappe.utils.escape_html(message), success=success, http_status_code=status,
		primary_action=action, primary_label=label)


def _redirect(url):
	frappe.local.response["type"] = "redirect"
	frappe.local.response["location"] = url


def _customer_email(pr):
	email = (pr.get("email_to") or "").strip()
	return email if frappe.utils.validate_email_address(email) == email and email else ""


def create_payment(pr, settings=None):
	"""Creates the Blokbay payment of a Payment Request (a new one after an expired attempt) and returns it."""
	settings = settings or client.get_settings()
	currency = (pr.currency or "").upper()
	validate_currency(currency)
	validate_minimum(currency, pr.grand_total)
	attempt = cint(pr.get("blokbay_attempt")) + 1
	site = hashlib.sha256((frappe.local.site or "").encode()).hexdigest()[:10]
	back = {"pr": pr.name, "t": link_token(pr.name)}
	company = frappe.db.get_value(pr.reference_doctype, pr.reference_name, "company") if pr.reference_doctype else None
	description = _("Payment Request {0}").format(pr.name) + (f" - {pr.reference_name}" if pr.reference_name else "")
	if company:
		description += f" - {company}"
	payload = {
		"amount": amount_str(pr.grand_total, currency),
		"currency": currency,
		"reference": pr.name[:100],
		"description": clean_description(description),
		"url_success": get_url(RETURN_PATH + "?" + urlencode(back)),
		"url_cancel": get_url(RETURN_PATH + "?" + urlencode({**back, "cancel": 1})),
	}
	email = _customer_email(pr)
	if email:
		payload["customer_email"] = email
	try:
		data = client.request("POST", "/api/v1/payments", payload=payload, idempotency_key=f"erpnext-pr:{site}:{pr.name}:{attempt}", settings=settings)
	except client.BlokbayError as e:
		if e.code == "no_wallet":
			frappe.throw(_("The seller has not finished the setup of crypto payments yet."))
		raise
	if not client.PAYMENT_ID_RE.match(data.get("id") or "") or not client.valid_payment_url(data.get("url"), data.get("id"), settings):
		frappe.throw(_("Unexpected answer from the Blokbay API."))
	frappe.db.set_value("Payment Request", pr.name, {"blokbay_payment_id": data["id"], "blokbay_attempt": attempt}, update_modified=False)
	pr.blokbay_payment_id, pr.blokbay_attempt = data["id"], attempt
	return data


def clean_description(text):
	from blokbay.invoice import clean_text

	return clean_text(text, 200)


@frappe.whitelist(allow_guest=True, methods=["GET"])
def checkout(pr=None, t=None):
	"""Payment link of a Payment Request (email, portal, webshop): goes to the Blokbay payment page."""
	if not _check_token(pr, t) or not frappe.db.exists("Payment Request", pr):
		return _page(_("Payment link not valid"), _("This payment link is not valid."), success=False, status=404)
	doc = frappe.get_doc("Payment Request", pr)
	if doc.status == "Paid":
		return _page(_("Payment received"), _("This payment request is already paid. Thank you."), success=True, pr=doc)
	if not _payable(doc):
		return _page(_("Payment link not valid"), _("This payment request can no longer be paid."), success=False, status=410, pr=doc)
	settings = client.get_settings()
	try:
		if doc.get("blokbay_payment_id"):
			current = client.get_payment(doc.blokbay_payment_id, settings)
			if current.get("status") == STATUS_PAID:
				apply_payment(doc.name, current)
				frappe.db.commit()
				return _page(_("Payment received"), _("This payment request is already paid. Thank you."), success=True, pr=doc)
			if current.get("status") == STATUS_PENDING and client.valid_payment_url(current.get("url"), current.get("id"), settings):
				return _redirect(current["url"])
		data = create_payment(doc, settings)
		frappe.db.commit()
	except (client.BlokbayError, frappe.ValidationError) as e:
		frappe.db.rollback()
		frappe.log_error(title="Blokbay: payment not started", message=frappe.get_traceback())
		return _page(_("Payment not available"), _("The crypto payment could not be started: {0}").format(str(e)), success=False, status=503, pr=doc)
	return _redirect(data["url"])


@frappe.whitelist(allow_guest=True, methods=["GET"])
def payment_return(pr=None, t=None, cancel=None):
	"""The customer comes back from the Blokbay page: the payment is checked with the API at once, so the Payment Request is paid
	even if the webhook has not arrived yet. Nothing sent by the browser changes the Payment Request."""
	if not _check_token(pr, t) or not frappe.db.exists("Payment Request", pr):
		return _page(_("Payment link not valid"), _("This payment link is not valid."), success=False, status=404)
	doc = frappe.get_doc("Payment Request", pr)
	status = None
	if doc.get("blokbay_payment_id"):
		try:
			fresh = client.get_payment(doc.blokbay_payment_id)
			status = fresh.get("status")
			if status == STATUS_PAID:
				apply_payment(doc.name, fresh)
				frappe.db.commit()
		except client.BlokbayError:
			frappe.log_error(title="Blokbay: payment not checked on return", message=frappe.get_traceback())
	doc.reload()
	if doc.status == "Paid" or status == STATUS_PAID:
		return _page(_("Payment received"), _("Thank you: your crypto payment was received."), success=True, pr=doc)
	if cint(cancel) and status != STATUS_PAID:
		return _page(_("Payment not completed"), _("The crypto payment was not completed. You can use the payment link again."), success=False, pr=doc)
	return _page(_("Payment being confirmed"), _("Your payment is being confirmed on the blockchain. The confirmation arrives automatically: you can close this page."), pr=doc)


def handle_event(event_type, payment_id, settings=None):
	"""Signed webhook payment.paid / payment.expired: the payment is read again from the API before anything changes."""
	if not client.PAYMENT_ID_RE.match(payment_id or ""):
		return "unknown payment", 200
	if not frappe.db.has_column("Payment Request", "blokbay_payment_id"):
		return "unknown payment", 200
	pr_name = frappe.db.get_value("Payment Request", {"blokbay_payment_id": payment_id}, "name")
	if not pr_name:
		return "unknown payment", 200
	try:
		fresh = client.get_payment(payment_id, settings)
	except client.BlokbayError:
		frappe.log_error(title="Blokbay: payment not read again", message=frappe.get_traceback())
		return "retry", 503
	if fresh.get("id") != payment_id:
		return "unknown payment", 200
	if fresh.get("status") == STATUS_PAID:
		result = apply_payment(pr_name, fresh)
		frappe.db.commit()
		return result, 200
	if fresh.get("status") == STATUS_EXPIRED:
		# The Payment Request stays open: the same link creates a new payment when the customer clicks it again.
		frappe.get_doc("Payment Request", pr_name).add_comment("Info", _("Blokbay payment {0} expired without payment.").format(payment_id))
		frappe.db.commit()
		return "expired", 200
	return "pending", 200


def apply_payment(pr_name, payment):
	"""Payment read again from the API with status paid: pays the Payment Request once (Payment Entry submitted by ERPNext)."""
	row = frappe.db.sql(
		"select name, status, docstatus, blokbay_payment_id from `tabPayment Request` where name=%s for update", pr_name, as_dict=True
	)
	if not row or row[0].blokbay_payment_id != payment.get("id"):
		return "unknown payment"
	if row[0].status == "Paid":
		return "duplicate"
	pr = frappe.get_doc("Payment Request", pr_name)
	if payment.get("reference") != pr.name[:100]:
		pr.add_comment("Info", _("Blokbay payment {0} does not match this Payment Request: check it by hand.").format(payment.get("id")))
		return "mismatch"
	currency = (pr.currency or "").upper()
	decimals = client.CURRENCY_DECIMALS.get(currency, 2)
	if (payment.get("currency") or "").upper() != currency or flt(payment.get("amount"), decimals) != flt(pr.grand_total, decimals):
		pr.add_comment(
			"Info",
			_("Paid with Blokbay ({0} {1}), but the amount differs from the Payment Request: record the payment by hand.").format(
				payment.get("amount") or "", payment.get("currency") or ""
			),
		)
		return "mismatch"
	tx = (payment.get("tx") or payment.get("id") or "")[:140]
	note = _("Paid with Blokbay: {0} {1} in {2} on {3}, transaction {4}.").format(
		payment.get("amount") or "", currency, payment.get("coin") or "", payment.get("network") or "", tx
	)
	if pr.docstatus != 1 or pr.status == "Cancelled":
		pr.add_comment("Info", note + " " + _("The Payment Request is not open any more: record the payment by hand."))
		return "not open"
	previous_user = frappe.session.user
	frappe.set_user("Administrator")
	frappe.db.savepoint("blokbay_pr_payment")
	try:
		settings = client.get_settings()
		pe = pr.create_payment_entry(submit=False)
		if not pe.mode_of_payment and settings.get("mode_of_payment"):
			pe.mode_of_payment = settings.mode_of_payment
		paid_at = (payment.get("paid_at") or "")[:10]
		pe.reference_no = tx
		pe.reference_date = getdate(paid_at) if paid_at else nowdate()
		pe.custom_remarks = 1
		pe.remarks = (pe.remarks or "") + "\n" + note
		pe.flags.ignore_permissions = True
		pe.insert()
		pe.submit()
		pr.make_invoice()
	except Exception:
		frappe.db.rollback(save_point="blokbay_pr_payment")
		frappe.log_error(title="Blokbay: Payment Request not paid", message=frappe.get_traceback())
		pr.add_comment("Info", note + " " + _("The Payment Entry could not be created (see the Error Log): record it by hand."))
		return "error"
	finally:
		frappe.set_user(previous_user)
	pr.add_comment("Info", note + " " + _("Payment Entry {0} created by Blokbay.").format(pe.name))
	return "paid"
