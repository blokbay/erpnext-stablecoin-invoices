# Copyright (c) 2026, Blokbay
# License: MIT. See license.txt
"""Whitelisted methods: the "Pay with Blokbay" button, the connection test and the signed webhook."""

import hashlib
import json
import re
import time
from urllib.parse import urlparse

import frappe
from frappe import _
from werkzeug.wrappers import Response

from blokbay import client, connect, invoice, payments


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


# ---------------------------------------------------------------------------------------------------------------------
# One-click connection ("Connect with Blokbay" and "start with just a wallet"). System Manager only. The POST methods are protected by
# the CSRF token of Frappe (header X-Frappe-CSRF-Token of the Desk). The return from Blokbay is a GET without token: it is accepted only
# with the random one-time state kept in the cache of the site for this user (deleted before the check, 30 minutes) and the PKCE verifier
# never leaves this server.

PLATFORM = "erpnext"
RETURN_PATH = "/api/method/blokbay.api.connect_return"
SETTINGS_PATH = "/app/blokbay-settings"


def _cache():
	"""Redis cache of the site: a function in Frappe 15, an object in Frappe 16."""
	cache = frappe.cache
	return cache() if callable(cache) else cache


def _state_key():
	"""One key per browser session of the user: the state is not valid in another browser."""
	return "blokbay_connect:" + frappe.session.user + ":" + hashlib.sha256((frappe.session.sid or "").encode()).hexdigest()[:32]


def _helper(settings=None):
	settings = settings or client.get_settings()
	return connect.BlokbayConnect(client.api_base(settings), frappe.local.lang or "en")


def _site_url():
	"""Origin (scheme, host, port) of this site: the return and the webhook must be on this same host."""
	parts = urlparse(frappe.utils.get_url())
	return f"{parts.scheme}://{parts.netloc}"


def _server_status(helper):
	"""Server switch of the connection, kept 6 hours when on and 15 minutes when off or unreachable."""
	cached = _cache().get_value("blokbay_connect_status") or {}
	if cached.get("base") == helper.base and cached.get("t", 0) > time.time() - (21600 if cached.get("connect") else 900):
		return cached
	status = helper.status()
	status.update({"base": helper.base, "t": int(time.time())})
	_cache().set_value("blokbay_connect_status", status)
	return status


def _save_keys(found, via):
	settings = frappe.get_doc("Blokbay Settings")
	settings.secret_key = found["secret_key"]
	settings.webhook_secret = found["webhook_secret"]
	settings.connected_email = found["email"]
	settings.webhook_seen = ""
	settings.coins = ""
	settings.save(ignore_permissions=True)
	frappe.db.commit()  # the return from Blokbay is a GET request: Frappe does not commit those by itself
	_cache().delete_value("blokbay_connect_status")
	frappe.logger("blokbay").info("Blokbay connected (%s)", via)


def _back(result):
	frappe.local.response["type"] = "redirect"
	frappe.local.response["location"] = frappe.utils.get_url(SETTINGS_PATH + "?blokbay_connect=" + result)


@frappe.whitelist(methods=["POST"])
def connect_start():
	"""Button "Connect with Blokbay": returns the address of the Blokbay connect page (state and verifier stay on the server)."""
	frappe.only_for("System Manager")
	state = connect.new_state()
	_cache().set_value(_state_key(), state, expires_in_sec=connect.STATE_TTL)
	site = _site_url()
	url = _helper().connect_url(site, site + RETURN_PATH, site + "/api/method/blokbay.api.webhook", PLATFORM, state["state"], state["verifier"])
	return {"url": url}


@frappe.whitelist(methods=["GET"])
def connect_return():
	"""Return from Blokbay (GET with code and state): saves the keys and goes back to Blokbay Settings."""
	frappe.only_for("System Manager")
	saved = _cache().get_value(_state_key())
	_cache().delete_value(_state_key())  # one use only
	form = frappe.form_dict
	result = connect.check_return(saved, form.get("state"), form.get("code"), form.get("error") or "")
	if result != "ok":
		return _back(result)
	found = _helper().token(form.get("code"), saved["verifier"])
	if "secret_key" not in found:
		return _back("failed")
	_save_keys(found, "connect")
	return _back("connected")


@frappe.whitelist(methods=["POST"])
def connect_express(wallet=None, email=None):
	"""Start with just a wallet: a new Blokbay account for this email and wallet (never an existing one)."""
	frappe.only_for("System Manager")
	site = _site_url()
	found = _helper().express(site, email, wallet, PLATFORM, site + "/api/method/blokbay.api.webhook")
	if "secret_key" not in found:
		return {"result": found.get("error") or "failed"}
	_save_keys(found, "express")
	return {"result": "activated"}


@frappe.whitelist(methods=["POST"])
def connect_panel(result=""):
	"""HTML of the Status panel and of the "Connect with Blokbay" box shown on top of Blokbay Settings."""
	frappe.only_for("System Manager")
	settings = client.get_settings()
	helper = _helper(settings)
	status = _server_status(helper)
	secret = (settings.get_password("secret_key", raise_exception=False) or "").strip()
	html = ""
	if secret:
		acc = helper.account(secret)
		if acc.get("_code") == 200:
			found = json.dumps(connect.coins(acc))
			if found != (settings.coins or ""):
				frappe.db.set_single_value("Blokbay Settings", "coins", found)
		html += helper.status_panel(acc, int(settings.webhook_seen or 0), urlparse(_site_url()).netloc, "#" if status.get("connect") else helper.base + "/dashboard/gateway#keys")
	result = result if re.fullmatch(r"[a-z_]{1,20}", str(result or "")) else ""
	html += helper.box(bool(secret), settings.connected_email or "", status, result, as_form=False)
	title, note = helper.advanced()
	return {"html": html, "connect_on": bool(status.get("connect")), "advanced_title": title, "advanced_note": note}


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
	# A correctly signed event reached this site: the status panel of Blokbay Settings shows the date.
	frappe.db.set_single_value("Blokbay Settings", "webhook_seen", str(int(time.time())))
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
