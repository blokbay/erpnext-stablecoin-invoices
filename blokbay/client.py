# Copyright (c) 2026, Blokbay
# License: MIT. See license.txt
"""Calls to the Blokbay API (server side only: the API refuses requests sent from a browser)."""

import hashlib
import hmac
import re
import time

import frappe
import requests
from frappe import _

DEFAULT_API_URL = "https://blokbay.com"
SIGNATURE_TOLERANCE = 300

# Currencies accepted by Blokbay invoices, with their decimals (JPY has none).
CURRENCY_DECIMALS = {"USD": 2, "EUR": 2, "GBP": 2, "CHF": 2, "JPY": 0, "CAD": 2, "AUD": 2, "SGD": 2, "HKD": 2, "AED": 2}
LANGS = {"en", "it", "fr", "de", "es", "pt", "ru", "zh", "ja", "hi", "ko", "tr", "id", "ar", "vi", "pl"}

INVOICE_ID_RE = re.compile(r"^inv_[a-z0-9]{6,40}$")
PAYMENT_ID_RE = re.compile(r"^gp_[a-z0-9]{6,40}$")


class BlokbayError(Exception):
	def __init__(self, message, code=None, status=None):
		super().__init__(message)
		self.code = code
		self.status = status


def get_settings():
	return frappe.get_cached_doc("Blokbay Settings")


def api_base(settings=None):
	settings = settings or get_settings()
	return (settings.api_url or DEFAULT_API_URL).strip().rstrip("/")


def valid_pay_url(url, settings=None):
	"""The payment link must be <configured API URL>/i/<64 hex>."""
	base = re.escape(api_base(settings))
	return bool(re.fullmatch(base + r"/i/[0-9a-f]{64}", url or ""))


def request(method, path, payload=None, idempotency_key=None, settings=None):
	settings = settings or get_settings()
	secret = (settings.get_password("secret_key", raise_exception=False) or "").strip()
	if not secret:
		raise BlokbayError(_("Add the Blokbay secret key in Blokbay Settings first."), code="no_key")
	headers = {
		"Authorization": f"Bearer {secret}",
		"Accept": "application/json",
		"User-Agent": "Blokbay-ERPNext/" + frappe.get_attr("blokbay.__version__"),
	}
	if idempotency_key:
		headers["Idempotency-Key"] = str(idempotency_key)[:100]
	url = api_base(settings) + path
	try:
		response = requests.request(method, url, json=payload, headers=headers, timeout=20, allow_redirects=False)
	except requests.exceptions.RequestException:
		frappe.log_error(title="Blokbay: API unreachable", message=frappe.get_traceback())
		raise BlokbayError(_("Could not reach the Blokbay API."), code="network")
	try:
		data = response.json()
	except ValueError:
		data = {}
	if not 200 <= response.status_code < 300:
		code = data.get("error") if isinstance(data, dict) else None
		message = (data.get("message") if isinstance(data, dict) else None) or code or str(response.status_code)
		raise BlokbayError(_("Blokbay answered: {0}").format(message), code=code, status=response.status_code)
	if not isinstance(data, dict):
		raise BlokbayError(_("Unexpected answer from the Blokbay API."), code="bad_answer")
	return data


def valid_payment_url(url, payment_id, settings=None):
	"""The payment page must be <configured API URL>/pay/<payment id>."""
	if not PAYMENT_ID_RE.match(payment_id or ""):
		return False
	return (url or "") == api_base(settings) + "/pay/" + payment_id


def get_payment(payment_id, settings=None):
	if not PAYMENT_ID_RE.match(payment_id or ""):
		raise BlokbayError(_("Invalid Blokbay payment id."), code="bad_id")
	return request("GET", f"/api/v1/payments/{payment_id}", settings=settings)


def get_invoice(inv_id, settings=None):
	if not INVOICE_ID_RE.match(inv_id or ""):
		raise BlokbayError(_("Invalid Blokbay invoice id."), code="bad_id")
	return request("GET", f"/api/v1/invoices/{inv_id}", settings=settings)


def verify_signature(raw_body, header, secret, now=None):
	"""Blokbay-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256 of "<t>.<raw body>"> (5 minutes of tolerance)."""
	secret = (secret or "").strip()
	if not secret or not header:
		return False
	parts = {}
	for item in str(header).split(","):
		key, sep, value = item.strip().partition("=")
		if sep:
			parts.setdefault(key, value)
	ts, sig = parts.get("t", ""), parts.get("v1", "")
	if not ts.isdigit() or not sig:
		return False
	if abs((now or time.time()) - int(ts)) > SIGNATURE_TOLERANCE:
		return False
	if isinstance(raw_body, str):
		raw_body = raw_body.encode()
	expected = hmac.new(secret.encode(), ts.encode() + b"." + raw_body, hashlib.sha256).hexdigest()
	return hmac.compare_digest(expected, sig)
