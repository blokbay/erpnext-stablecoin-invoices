# Copyright (c) 2026, Blokbay
# License: MIT. See license.txt
import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_url

from blokbay import client, payments

WEBHOOK_PATH = "/api/method/blokbay.api.webhook"
LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]")


class BlokbaySettings(Document):
	@property
	def webhook_url(self):
		return get_url(WEBHOOK_PATH)

	@property
	def gateway_status(self):
		if payments.gateway_available():
			return _("Ready: choose the gateway Blokbay in a Payment Gateway Account.")
		return _("Install the Frappe payments app to use Blokbay in Payment Requests and the webshop.")

	def validate(self):
		url = (self.api_url or "").strip().rstrip("/") or "https://blokbay.com"
		match = re.fullmatch(r"(https?)://([^/\s:]+|\[::1\])(:\d+)?", url)
		if not match or (match.group(1) == "http" and match.group(2) not in LOCAL_HOSTS):
			frappe.throw(_("The API URL must start with https:// (http:// only for a local test server)."))
		self.api_url = url
		key = self.get_password("secret_key", raise_exception=False) if self.secret_key and set(self.secret_key) != {"*"} else None
		if key and not key.strip().startswith("sk_live_"):
			frappe.throw(_("The secret key starts with sk_live_."))
		secret = self.get_password("webhook_secret", raise_exception=False) if self.webhook_secret and set(self.webhook_secret) != {"*"} else None
		if secret and not secret.strip().startswith("whsec_"):
			frappe.throw(_("The webhook signing secret starts with whsec_."))
		if self.payment_account:
			account_type = frappe.db.get_value("Account", self.payment_account, "account_type")
			if account_type not in ("Bank", "Cash"):
				frappe.throw(_("The payment account must be a Bank or Cash account."))

	def on_update(self):
		frappe.clear_document_cache(self.doctype, self.name)

	# Controller of the Payment Gateway "Blokbay" (Frappe payments app: a gateway without controller uses "<gateway> Settings").
	supported_currencies = list(client.CURRENCY_DECIMALS)

	def validate_transaction_currency(self, currency):
		payments.validate_currency(currency)

	def validate_minimum_transaction_amount(self, currency, amount):
		payments.validate_minimum(currency, amount)

	def get_payment_url(self, **kwargs):
		"""Payment link of a Payment Request: a link to this site that starts the Blokbay payment when the customer opens it."""
		if kwargs.get("reference_doctype") != "Payment Request" or not kwargs.get("reference_docname"):
			frappe.throw(_("Blokbay payments start from a Payment Request."))
		return payments.checkout_url(kwargs["reference_docname"])
