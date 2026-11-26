# Copyright (c) 2026, Blokbay
# License: MIT. See license.txt
import hashlib
import hmac
import time

import frappe
from frappe.tests.utils import FrappeTestCase

from blokbay import client, invoice

SECRET = "whsec_" + "a" * 48


def sign(body, ts=None, secret=SECRET):
	ts = str(ts or int(time.time()))
	return f"t={ts},v1=" + hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()


def item(name, qty, net_rate, net_amount):
	return frappe._dict(item_name=name, qty=qty, net_rate=net_rate, net_amount=net_amount)


class TestBlokbay(FrappeTestCase):
	def test_signature(self):
		body = b'{"id":"evt_1","type":"invoice.paid"}'
		self.assertTrue(client.verify_signature(body, sign(body), SECRET))
		self.assertFalse(client.verify_signature(body + b" ", sign(body), SECRET))
		self.assertFalse(client.verify_signature(body, sign(body, secret=SECRET + "x"), SECRET))
		self.assertFalse(client.verify_signature(body, sign(body, ts=int(time.time()) - 301), SECRET))
		self.assertFalse(client.verify_signature(body, "", SECRET))
		self.assertFalse(client.verify_signature(body, sign(body), ""))

	def test_clean_text(self):
		self.assertEqual(invoice.clean_text("Yacht <b>Blue</b> see https://example.com or www.x.io", 100), "Yacht Blue see or")
		self.assertEqual(invoice.clean_text("Write to a@b.com, shop.example.org", 100), "Write to ,")
		self.assertEqual(invoice.clean_text("Model 3.5 L", 100), "Model 3.5 L")

	def test_pay_url(self):
		settings = frappe._dict(api_url="http://127.0.0.1:8945/")
		self.assertTrue(client.valid_pay_url("http://127.0.0.1:8945/i/" + "a" * 64, settings))
		self.assertFalse(client.valid_pay_url("https://blokbay.com/i/" + "a" * 64, settings))
		self.assertFalse(client.valid_pay_url("http://127.0.0.1:8945/i/" + "a" * 63, settings))

	def test_lines_match_total(self):
		si = frappe._dict(
			name="ACC-SINV-1",
			total_taxes_and_charges=22.0,
			items=[item("Watch", 2, 40.0, 80.0), item("Strap", 3, 6.667, 20.0)],
		)
		lines = invoice._lines(si, 2, 122.0, 122.0)
		self.assertEqual(lines[0], {"description": "Watch", "quantity": "2", "unit_price": "40.00", "tax_rate": 0})
		self.assertEqual(lines[1]["quantity"], 1)
		self.assertEqual(lines[1]["unit_price"], "20.00")
		self.assertEqual(lines[2]["unit_price"], "22.00")
		self.assertEqual(sum(float(l["unit_price"]) * float(l["quantity"]) for l in lines), 122.0)

	def test_lines_partial_and_negative(self):
		si = frappe._dict(name="ACC-SINV-2", total_taxes_and_charges=0, items=[item("Car", 1, 100.0, 100.0)])
		self.assertEqual(invoice._lines(si, 2, 100.0, 60.0)[0]["unit_price"], "60.00")
		si["items"].append(item("Credit", 1, -10.0, -10.0))
		lines = invoice._lines(si, 2, 90.0, 90.0)
		self.assertEqual(len(lines), 1)
		self.assertEqual(lines[0]["unit_price"], "90.00")

	def test_lines_jpy(self):
		si = frappe._dict(name="ACC-SINV-3", total_taxes_and_charges=1000, items=[item("Art", 1, 10000, 10000)])
		lines = invoice._lines(si, 0, 11000, 11000)
		self.assertEqual([l["unit_price"] for l in lines], ["10000", "1000"])
