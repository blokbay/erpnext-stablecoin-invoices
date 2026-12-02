# Copyright (c) 2026, Blokbay
# License: MIT. See license.txt
import hashlib
import json
import time
from urllib.parse import parse_qs, urlparse

from frappe.tests.utils import FrappeTestCase

from blokbay import connect

SK = "sk_live_" + "a1" * 24
PK = "pk_live_" + "b2" * 8
WH = "whsec_" + "c3" * 24
WALLET = "0x52908400098527886E0F7030069857D2E4169EE7"


def transport(answers, calls=None):
	"""Blokbay in memory: {(method, path): (status, dict)}"""

	def send(method, url, headers, body):
		path = urlparse(url).path
		if calls is not None:
			calls.append((method, path, headers, json.loads(body) if body else None))
		status, data = answers.get((method, path), (404, {"error": "not_found"}))
		return {"code": status, "body": json.dumps(data)}

	return send


class TestBlokbayConnect(FrappeTestCase):
	def test_base_is_https_or_localhost(self):
		self.assertEqual(connect.clean_base("http://evil.example"), connect.DEFAULT_BASE)
		self.assertEqual(connect.clean_base("ftp://x"), connect.DEFAULT_BASE)
		self.assertEqual(connect.clean_base(""), connect.DEFAULT_BASE)
		self.assertEqual(connect.clean_base("https://blokbay.com/"), "https://blokbay.com")
		self.assertEqual(connect.clean_base("http://localhost:9104"), "http://localhost:9104")

	def test_connect_url_has_only_the_challenge(self):
		state = connect.new_state()
		url = connect.BlokbayConnect("", "it").connect_url("https://shop.example", "https://shop.example/r", "https://shop.example/w", "erpnext", state["state"], state["verifier"])
		query = parse_qs(urlparse(url).query)
		self.assertEqual(query["code_challenge"][0], hashlib.sha256(state["verifier"].encode()).hexdigest())
		self.assertNotIn(state["verifier"], url)
		self.assertEqual((query["platform"][0], query["lang"][0], query["site"][0]), ("erpnext", "it", "https://shop.example"))

	def test_check_return(self):
		state = connect.new_state()
		code = "f" * 64
		self.assertEqual(connect.check_return(state, state["state"], code), "ok")
		self.assertEqual(connect.check_return(None, state["state"], code), "state")
		self.assertEqual(connect.check_return(state, "x" * 40, code), "state")
		self.assertEqual(connect.check_return(state, "", code), "state")
		self.assertEqual(connect.check_return(dict(state, time=int(time.time()) - 1801), state["state"], code), "state")
		self.assertEqual(connect.check_return(state, state["state"], code, "access_denied"), "cancelled")
		self.assertEqual(connect.check_return(state, state["state"], "zz"), "failed")

	def test_keys_are_checked_one_by_one(self):
		good = {"secret_key": SK, "public_key": PK, "webhook_secret": WH, "account": {"email": "a@b.co"}}
		self.assertEqual(connect.keys(good)["email"], "a@b.co")
		self.assertIsNone(connect.keys(dict(good, secret_key="sk_live_short")))
		self.assertIsNone(connect.keys(dict(good, webhook_secret="x")))
		self.assertIsNone(connect.keys({}))

	def test_token_and_express(self):
		calls = []
		answers = {
			("POST", "/api/v1/connect/token"): (200, {"secret_key": SK, "public_key": PK, "webhook_secret": WH}),
			("POST", "/api/v1/connect/express"): (409, {"error": "account_exists"}),
			("GET", "/api/v1/connect/status"): (200, {"connect": True, "express": False}),
		}
		helper = connect.BlokbayConnect("", "en", transport(answers, calls))
		self.assertEqual(helper.token("a" * 64, "v" * 64)["secret_key"], SK)
		self.assertEqual(calls[0][3], {"code": "a" * 64, "code_verifier": "v" * 64})
		self.assertEqual(helper.status(), {"connect": True, "express": False})
		self.assertEqual(helper.express("https://s.example", "a@b.co", "0x123", "erpnext", "https://s.example/w"), {"error": "wallet"})
		self.assertEqual(helper.express("https://s.example", "no", WALLET, "erpnext", "https://s.example/w"), {"error": "email"})
		self.assertEqual(helper.express("https://s.example", "a@b.co", WALLET, "erpnext", "https://s.example/w"), {"error": "account_exists"})
		self.assertEqual(len(calls), 3)  # the invalid wallet and email never reached Blokbay

	def test_unreachable(self):
		def broken(method, url, headers, body):
			return {"code": 0, "body": ""}

		helper = connect.BlokbayConnect("", "en", broken)
		self.assertEqual(helper.status(), {"connect": False, "express": False})
		self.assertEqual(helper.account(SK)["_code"], 0)

	def test_status_panel_and_box_escape_everything(self):
		helper = connect.BlokbayConnect("", "en")
		acc = {
			"_code": 200,
			"public_key": PK,
			"can_receive": True,
			"coins": ["USDT", "BTC", "<b>x</b>"],
			"webhook": {"set": True, "host": "shop.example"},
			"last_paid_payment": {"amount": "1.00", "currency": "USD", "paid_at": "2026-12-01T10:00:00Z"},
		}
		html = helper.status_panel(acc, 1790000000, "shop.example", "#")
		self.assertEqual(["1", "1", "1", "1"], [html.split(f'id="blokbay-status-{k}" data-ok="')[1][0] for k in ("keys", "wallet", "webhook", "payment")])
		self.assertNotIn("<b>x</b>", html)
		self.assertIn("USDT, BTC", html)
		other = helper.status_panel(acc, 0, "other.example", "#")
		self.assertIn('id="blokbay-status-webhook" data-ok="0"', other)
		off = helper.box(False, "", {"connect": False, "express": False}, "")
		self.assertEqual(off, "")
		box = helper.box(False, "<script>", {"connect": True, "express": True}, "wallet", as_form=False)
		self.assertIn('id="blokbay-express-form"', box)
		self.assertNotIn("<form", box)
		self.assertNotIn("<script>", box)
		self.assertIn('data-result="wallet"', box)
