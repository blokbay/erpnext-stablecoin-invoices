# Changelog

## 1.2.0 (2026-12-02)

- **Connect with Blokbay** in Blokbay Settings: one click (sign in to Blokbay, confirm the wallet, come back) sets the secret key and the webhook secret for the invoices and for the payment gateway (one connection). Also "start with just a wallet" (wallet address and email: a new Blokbay account, never an existing one), a Status panel (keys, wallet, payment notifications, last payment) and a box for who has no wallet yet. The keys by hand moved to the collapsible section "Advanced settings".
- System Manager only; CSRF token of Frappe on the POST methods (`blokbay.api.connect_start`, `connect_express`, `connect_panel`); the return from Blokbay (`connect_return`) needs the random one-time state kept in the cache of the site (30 minutes); PKCE verifier never leaves the server; return and webhook on the same host as the site.
- The signed webhook records the date of the last event (hidden field `webhook_seen`); new hidden fields `connected_email`, `webhook_seen`, `coins` (run `bench migrate`).
- Translations in 15 languages.

## 1.1.0 (2026-12-01)

- Payment gateway: Payment Gateway "Blokbay" for Payment Requests (Sales Invoice, Sales Order), the webshop checkout and the "Pay" button of the customer portal (needs the Frappe payments app). The payment link opens the Blokbay payment page (USDT, USDC, ETH, BTC, SOL); the Payment Request is paid once, with its Payment Entry, when the customer comes back or when the signed webhook `payment.paid` arrives. Expired payments are replaced when the link is opened again.
- New field `blokbay_payment_id` on Payment Request; "Payment Gateway" section in Blokbay Settings.
- The webhook also handles `payment.paid` and `payment.expired`.
- Translations for the new texts in 15 languages.

## 1.0.0 (2026-11-26)

- Stablecoin invoices: "Pay with Blokbay" on submitted Sales Invoices, payment link on the form, print format and email, Payment Entry from the signed webhook `invoice.paid`, void on cancel.
