# Copyright (c) 2026, Blokbay
# License: MIT. See license.txt
"""Whitelisted methods: the "Pay with Blokbay" button, the connection test and the signed webhook."""

import json

import frappe
from frappe import _
from werkzeug.wrappers import Response

from blokbay import client, invoice, payments


@frappe.whitelist(methods=["POST"])
def create_invoice(sales_invoice):
	"""Button "Pay with Blokbay" of a submitted Sales Invoice."""
	si = frappe.get_doc("Sales Invoice", sales_invoice)
	si.check_permission("write")
	data = invoice.create_blokbay_invoice(si)
	return {"invoice_id": data["id"], "payment_url": data["url"], "number": data.get("number")}


@frappe.whitelist(methods=["POST"])
def test_connection():
	frappe.only_for("System Manager")
	try:
		client.request("GET", "/api/v1/invoices?external_ref=erpnext%3Aconnection-test")
	except client.BlokbayError as e:
		frappe.throw(str(e))
	return _("Connection to Blokbay works.")


def _text(message, status=200):
	return Response(message, status=status, mimetype="text/plain")


@frappe.whitelist(allow_guest=True, methods=["POST"])
def webhook():
	"""Signed webhook from Blokbay: the signature is checked on the raw body, then the invoice or the payment is read again from the
	API (the body is never trusted) and the Sales Invoice or the Payment Request changes once (the same event can arrive more than
	once). invoice.* events: "Pay with Blokbay" on a Sales Invoice; payment.* events: the Blokbay payment gateway (Payment Request)."""
	raw = frappe.request.get_data(cache=True) or b""
	header = frappe.request.headers.get("Blokbay-Signature", "")
	settings = client.get_settings()
	secret = settings.get_password("webhook_secret", raise_exception=False) or ""
	if not client.verify_signature(raw, header, secret):
		return _text("bad signature", 401)
	try:
		event = json.loads(raw)
	except ValueError:
		return _text("bad payload", 400)
	if not isinstance(event, dict) or not isinstance(event.get("type"), str):
		return _text("bad payload", 400)
	if event["type"] == "ping":
		return _text("pong")
	if event["type"] in ("payment.paid", "payment.expired"):
		data = event.get("data") if isinstance(event.get("data"), dict) else {}
		previous_user = frappe.session.user
		try:
			message, status = payments.handle_event(event["type"], data.get("id") or "", settings)
		finally:
			frappe.set_user(previous_user)
		return _text(message, status)
	if not event["type"].startswith("invoice."):
		return _text("ignored")
	data = event.get("data") if isinstance(event.get("data"), dict) else {}
	inv_id = data.get("id") or ""
	if not client.INVOICE_ID_RE.match(inv_id):
		return _text("unknown invoice")
	si_name = frappe.db.get_value("Sales Invoice", {"blokbay_invoice_id": inv_id}, "name")
	if not si_name:
		return _text("unknown invoice")
	try:
		fresh = client.get_invoice(inv_id, settings)
	except client.BlokbayError:
		frappe.log_error(title="Blokbay: invoice not read again", message=frappe.get_traceback())
		# API unreachable or refused: 503 so Blokbay delivers the event again later.
		return _text("retry", 503)
	if fresh.get("id") != inv_id:
		return _text("unknown invoice")
	previous_user = frappe.session.user
	frappe.set_user("Administrator")
	try:
		result = invoice.apply_invoice(si_name, fresh)
		frappe.db.commit()
	finally:
		frappe.set_user(previous_user)
	return _text(result)
