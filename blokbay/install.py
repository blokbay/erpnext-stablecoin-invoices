# Copyright (c) 2026, Blokbay
# License: MIT. See license.txt
import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

FIELDS = {
	"Sales Invoice": ["blokbay_section", "blokbay_payment_url", "blokbay_status", "blokbay_column", "blokbay_invoice_id", "blokbay_attempt"],
	"Payment Request": ["blokbay_payment_id", "blokbay_attempt"],
}


def custom_fields():
	common = {"no_copy": 1, "allow_on_submit": 1, "read_only": 1, "translatable": 0}
	return {
		"Sales Invoice": [
			{
				"fieldname": "blokbay_section",
				"label": "Blokbay",
				"fieldtype": "Section Break",
				"insert_after": "terms",
				"collapsible": 1,
				"collapsible_depends_on": "blokbay_invoice_id",
				"depends_on": "eval:doc.docstatus>0",
			},
			{
				"fieldname": "blokbay_payment_url",
				"label": "Pay in USDC/USDT",
				"fieldtype": "Data",
				"options": "URL",
				"insert_after": "blokbay_section",
				"print_hide": 0,
				"depends_on": "eval:doc.blokbay_payment_url && doc.blokbay_status=='Open'",
				**common,
			},
			{
				"fieldname": "blokbay_status",
				"label": "Blokbay Status",
				"fieldtype": "Select",
				"options": "\nOpen\nPaid\nVoid",
				"insert_after": "blokbay_payment_url",
				"print_hide": 1,
				**common,
			},
			{"fieldname": "blokbay_column", "fieldtype": "Column Break", "insert_after": "blokbay_status"},
			{
				"fieldname": "blokbay_invoice_id",
				"label": "Blokbay Invoice",
				"fieldtype": "Data",
				"insert_after": "blokbay_column",
				"print_hide": 1,
				"search_index": 1,
				**common,
			},
			{
				"fieldname": "blokbay_attempt",
				"label": "Blokbay Attempts",
				"fieldtype": "Int",
				"insert_after": "blokbay_invoice_id",
				"hidden": 1,
				"print_hide": 1,
				**common,
			},
		],
		# Payment gateway: the Blokbay payment created when the customer opens the payment link of the Payment Request.
		"Payment Request": [
			{
				"fieldname": "blokbay_payment_id",
				"label": "Blokbay Payment",
				"fieldtype": "Data",
				"insert_after": "payment_url",
				"print_hide": 1,
				"search_index": 1,
				"depends_on": "eval:doc.blokbay_payment_id",
				**common,
			},
			{
				"fieldname": "blokbay_attempt",
				"label": "Blokbay Attempts",
				"fieldtype": "Int",
				"insert_after": "blokbay_payment_id",
				"hidden": 1,
				"print_hide": 1,
				**common,
			},
		],
	}


def after_install():
	create_custom_fields(custom_fields(), ignore_validate=True, update=True)
	# Payment Gateway "Blokbay" for Payment Requests and the webshop (only with the Frappe "payments" app, see blokbay.payments).
	from blokbay.payments import ensure_gateway

	ensure_gateway()


def before_uninstall():
	for doctype, fieldnames in FIELDS.items():
		for fieldname in fieldnames:
			name = frappe.db.get_value("Custom Field", {"dt": doctype, "fieldname": fieldname})
			if name:
				frappe.delete_doc("Custom Field", name, ignore_permissions=True, force=True)
