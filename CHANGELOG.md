# Changelog

## 1.1.0 (2026-12-01)

- Payment gateway: Payment Gateway "Blokbay" for Payment Requests (Sales Invoice, Sales Order), the webshop checkout and the "Pay" button of the customer portal (needs the Frappe payments app). The payment link opens the Blokbay payment page (USDT, USDC, ETH, BTC, SOL); the Payment Request is paid once, with its Payment Entry, when the customer comes back or when the signed webhook `payment.paid` arrives. Expired payments are replaced when the link is opened again.
- New field `blokbay_payment_id` on Payment Request; "Payment Gateway" section in Blokbay Settings.
- The webhook also handles `payment.paid` and `payment.expired`.
- Translations for the new texts in 15 languages.

## 1.0.0 (2026-11-26)

- Stablecoin invoices: "Pay with Blokbay" on submitted Sales Invoices, payment link on the form, print format and email, Payment Entry from the signed webhook `invoice.paid`, void on cancel.
