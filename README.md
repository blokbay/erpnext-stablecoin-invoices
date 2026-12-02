# Blokbay Crypto Invoices – Decentralized USDT & USDC Payments for ERPNext

> **Decentralized crypto payment gateway** by [Blokbay](https://blokbay.com/crypto-payment-gateway): non-custodial, each payment is settled on the blockchain and goes straight to your own wallet, never to a Blokbay wallet. The 1% fee is withheld in the same transaction.

Stablecoin invoices and crypto payments for ERPNext 15: put a "Pay in USDC/USDT" payment link on your Sales Invoices, add Blokbay as a **Payment Gateway** for Payment Requests, sales orders and the webshop, accept crypto payments from B2B and international customers straight to your own wallet (non-custodial), and let ERPNext record the payment by itself. Your customer pays from a wallet or an exchange on Ethereum, Solana, Base, Polygon, Arbitrum or BNB Chain. Blokbay keeps 1% of each payment; there is no monthly fee.

**Stablecoin invoices** (Sales Invoice):

- **Pay with Blokbay** on a submitted, unpaid Sales Invoice creates a Blokbay invoice with the same customer, lines, taxes and total.
- The payment link is shown on the form (with a **Pay in USDC/USDT** button), printed in the print format / PDF and added to the email of the invoice.
- When the customer pays, Blokbay calls a signed webhook. The app checks the signature, reads the invoice again from the Blokbay API and creates and submits a **Payment Entry** against the Sales Invoice, once (repeated events change nothing).
- Cancelling the Sales Invoice voids the Blokbay invoice; a voided Blokbay invoice removes the link.

**Payment gateway** (Payment Request, Sales Order, webshop, portal "Pay" button), new in 1.1.0:

- Payment Gateway **Blokbay**, created by the app, for Payment Gateway Accounts. Payment Requests made with it (from a Sales Invoice, a Sales Order, the webshop checkout or the "Pay" button of the customer portal) carry a payment link to your own site.
- The customer opens the link: the app creates the Blokbay payment from your server at that moment (USDT, USDC, ETH, BTC or SOL) and sends the customer to the Blokbay payment page. A payment that expired without payment is replaced by a new one when the link is opened again.
- When the customer comes back, and when the signed webhook `payment.paid` arrives, the app reads the payment again from the Blokbay API and pays the Payment Request once: ERPNext creates and submits the Payment Entry (transaction hash as reference) and, for a webshop order, the Sales Invoice.

Currencies: USD, EUR, GBP, CHF, JPY, CAD, AUD, SGD, HKD, AED. Interface in 16 languages.

API documentation: https://blokbay.com/docs/api#invoices

## Requirements

- Frappe / ERPNext version 15
- For the payment gateway only: the Frappe **payments** app (ERPNext 15 keeps every payment gateway there: `bench get-app payments --branch version-15` and `bench --site your-site install-app payments`). The invoices work without it.
- A Blokbay account with a wallet, a secret key (`sk_live_...`) and a webhook signing secret (`whsec_...`) from the Blokbay panel (Payments on your site)

## Installation

From the git repository of the app:

```bash
cd frappe-bench
bench get-app <git URL of the app>
bench --site your-site install-app blokbay
```

From the zip: `bench get-app` reads git repositories, so turn the unzipped folder into one first.

```bash
unzip blokbay-erpnext.zip -d ~/blokbay-src
cd ~/blokbay-src/blokbay && git init -q && git add -A && git commit -qm "Blokbay"
cd ~/frappe-bench && bench get-app ~/blokbay-src/blokbay
bench --site your-site install-app blokbay
```

The install adds the fields `blokbay_invoice_id`, `blokbay_payment_url` and `blokbay_status` to Sales Invoice (Custom Fields, section "Blokbay"), the field `blokbay_payment_id` to Payment Request, the **Blokbay Settings** page, the **Blokbay Sales Invoice** print format and, with the payments app, the Payment Gateway **Blokbay** (also created later, at the next `bench migrate`, if you install the payments app after this app).

Update from 1.0.0: `bench update --apps blokbay` (or `git pull` in `apps/blokbay`), then `bench --site your-site migrate`.

## Setup

1. Open **Blokbay Settings** (search bar, or `/app/blokbay-settings`).
2. Click **Connect with Blokbay** (sign in to Blokbay or create your account, confirm the wallet, come back): the secret key and the webhook are set up for you. Or enter a wallet address and your email under **Or start with just a wallet**: Blokbay creates your account (never touching an existing one). A **Status** panel shows the keys, the wallet, the payment notifications and the last payment. Only a System Manager can start or complete the connection (CSRF token of Frappe, one-time random state, PKCE).
   If you prefer to do it by hand, open **Advanced settings: API keys (for developers)**, paste the secret key and the webhook signing secret and leave the API URL at `https://blokbay.com`.
3. Choose the **Mode of Payment** and, if you want, the **Payment Account** (bank or cash) used for the Payment Entries.
4. Only for manual keys: copy the **Webhook URL** shown on the page (`https://<your-site>/api/method/blokbay.api.webhook`) into the Blokbay panel (Payments on your site > Webhook). Your site must be reachable over https.
5. Click **Test Connection**.

The update to 1.2.0 adds three hidden fields to Blokbay Settings (`bench --site your-site migrate`).

## Use

1. Submit a Sales Invoice for a customer with an email address.
2. Click **Pay with Blokbay**. The link appears at the top of the form and in the Blokbay section.
3. Send the invoice from the form (Email). The payment link and a button are added at the end of the email. Print or download the PDF with the **Blokbay Sales Invoice** print format (the link is also printed by the Standard print format, field "Pay in USDC/USDT").
4. When the customer pays, the Payment Entry appears on the invoice and the status becomes Paid.

### Email templates and custom print formats

The link is added to every email sent from a Sales Invoice through the Email dialog (also when an Email Template is used). In your own print formats, notifications and Email Templates you can place it yourself:

```jinja
{# Print formats and Notifications (Setup > Notification), where the invoice is "doc" #}
{{ blokbay_pay_button(doc) }}
{{ doc.blokbay_payment_url }}

{# Email Templates, where the fields of the invoice are the variables #}
{{ blokbay_pay_button(blokbay_payment_url, blokbay_status) }}
{{ blokbay_payment_url }}
```

`blokbay_pay_button` prints a "Pay in USDC/USDT" button and the link, and nothing once the invoice is paid or voided. Notifications do not go through the Email dialog: add the helper to their message.

### Payment gateway

1. Install the Frappe payments app (see Requirements). **Blokbay Settings** shows "Ready" under Payment Gateway.
2. Create a **Payment Gateway Account**: Payment Gateway `Blokbay`, your company, the Bank or Cash account that receives the payments (for example a "Stablecoins" account in the currency of your invoices), Payment Channel `Email`. Tick **Is Default** if Blokbay is your only gateway.
3. On a submitted Sales Invoice or Sales Order, use **Create > Payment Request** with this Payment Gateway Account. The Payment Request email contains the payment link (`/api/method/blokbay.payments.checkout?...` on your site).
4. Webshop and portal: choose the same Payment Gateway Account in the settings of the webshop (Webshop Settings, Payment Gateway Account). Customers who check out, or press "Pay" on an order or invoice in the portal, go to the Blokbay payment page.
5. When the customer pays, the Payment Request becomes Paid with its Payment Entry (mode of payment of the Payment Request, or the one in Blokbay Settings). The webhook URL is the same as for the invoices.

The amount is the amount of the Payment Request, in its currency; the payment is checked against it (amount, currency, reference) before anything is recorded. A payment that does not match leaves a comment on the Payment Request instead.

## How the totals match

Each item is sent with its net amount (discounts included) and the taxes as one line, so the Blokbay total is exactly the ERPNext total (rounded total when rounding is on). A partly paid invoice is sent as one line with the balance. Texts are cleaned of web addresses, which the API refuses.

## Test mode

In the Blokbay dashboard ([Payments on your site](https://blokbay.com/dashboard/gateway)) turn on Test mode. It is off by default and turns off on its own after 24 hours. While it is on, the payments your site creates are test payments: the payment page says TEST, shows no address or QR code and has a "Simulate payment" button, which sends your site the usual payment.paid webhook with "test": true. No money moves and no fee is charged.

Warning: while test mode is on, real orders on your site can also be marked as paid without any payment. Turn it off before you go back to real sales.

Test mode covers the payments created with your API keys and payment links; Split payments and invoices stay real payments.

A real payment of 1 USD with USDC on Polygon or Base also stays available, for a few cents of network fee.

## Security

- The secret key and webhook secret are stored as Password fields and used only on the server.
- The webhook checks `Blokbay-Signature` (HMAC-SHA256 of `<t>.<raw body>`, 5 minutes of tolerance, constant time comparison) and never trusts the body: the invoice or the payment is read again from the API before anything changes. Wrong signatures get 401.
- The payment links of Payment Requests carry a key (HMAC with the encryption key of the site), so they cannot be guessed from the name of the Payment Request. The browser never sends an amount or a status that the app uses.

## Tests

```bash
bench --site your-site set-config allow_tests true
bench --site your-site run-tests --app blokbay
```

## License

MIT. See `license.txt`.

Blokbay, https://blokbay.com, mail@blokbay.com

Changes: see `CHANGELOG.md`.

Keywords: ERPNext crypto payments, ERPNext payment gateway, ERPNext crypto payment gateway, ERPNext USDC, crypto invoice, stablecoin invoice, USDC invoice, USDT invoice, invoice payment link, accept crypto, B2B crypto payments, non-custodial, Web3 invoicing, blockchain invoice, accounts receivable, international payments.
