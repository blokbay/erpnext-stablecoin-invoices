app_name = "blokbay"
app_title = "Blokbay"
app_publisher = "Blokbay"
app_description = "Stablecoin invoices and a crypto payment gateway for ERPNext: USDC/USDT payment links on Sales Invoices and Payment Requests, payments recorded automatically"
app_email = "mail@blokbay.com"
app_license = "mit"
app_home = "/app/blokbay-settings"

required_apps = ["frappe/erpnext"]

# Sales Invoice form: "Pay with Blokbay", "Pay in USDC/USDT" and the payment link.
doctype_js = {"Sales Invoice": "public/js/sales_invoice.js"}

# Custom fields on Sales Invoice (created here and checked again on every migrate).
after_install = "blokbay.install.after_install"
after_migrate = "blokbay.install.after_install"
before_uninstall = "blokbay.install.before_uninstall"

doc_events = {
	"Sales Invoice": {
		# A cancelled Sales Invoice voids its Blokbay invoice, so the link stops working.
		"on_cancel": "blokbay.invoice.on_sales_invoice_cancel",
	},
	"Communication": {
		# Emails of a Sales Invoice (the Email dialog of the form) carry the payment link.
		"before_insert": "blokbay.invoice.add_link_to_email",
	},
}

# Jinja helper for print formats and email templates: {{ blokbay_pay_button(doc) }}
jinja = {"methods": ["blokbay.invoice.blokbay_pay_button"]}

# The "Blokbay Sales Invoice" print format is a standard print format of the Blokbay module.
