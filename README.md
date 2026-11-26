# Blokbay for ERPNext: crypto invoices in USDC and USDT

Stablecoin invoices for ERPNext 15: put a "Pay in USDC/USDT" payment link on your Sales Invoices, accept crypto payments from B2B and international customers straight to your own wallet (non-custodial), and let ERPNext record the payment by itself. Your customer pays from a wallet or an exchange on Ethereum, Solana, Base, Polygon, Arbitrum or BNB Chain.

- **Pay with Blokbay** on a submitted, unpaid Sales Invoice creates a Blokbay invoice with the same customer, lines, taxes and total.
- The payment link is shown on the form (with a **Pay in USDC/USDT** button), printed in the print format / PDF and added to the email of the invoice.
- When the customer pays, Blokbay calls a signed webhook. The app checks the signature, reads the invoice again from the Blokbay API and creates and submits a **Payment Entry** against the Sales Invoice, once (repeated events change nothing).
- Cancelling the Sales Invoice voids the Blokbay invoice; a voided Blokbay invoice removes the link.
- Currencies: USD, EUR, GBP, CHF, JPY, CAD, AUD, SGD, HKD, AED. Interface in 16 languages.

API documentation: https://blokbay.com/docs/api#invoices

## Requirements

- Frappe / ERPNext version 15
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

The install adds the fields `blokbay_invoice_id`, `blokbay_payment_url` and `blokbay_status` to Sales Invoice (Custom Fields, section "Blokbay"), the **Blokbay Settings** page and the **Blokbay Sales Invoice** print format.

## Setup

1. Open **Blokbay Settings** (search bar, or `/app/blokbay-settings`).
2. Paste the secret key and the webhook signing secret. Leave the API URL at `https://blokbay.com`.
3. Choose the **Mode of Payment** and, if you want, the **Payment Account** (bank or cash) used for the Payment Entries.
4. Copy the **Webhook URL** shown on the page (`https://<your-site>/api/method/blokbay.api.webhook`) into the Blokbay panel (Payments on your site > Webhook). Your site must be reachable over https.
5. Click **Test Connection**.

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

## How the totals match

Each item is sent with its net amount (discounts included) and the taxes as one line, so the Blokbay total is exactly the ERPNext total (rounded total when rounding is on). A partly paid invoice is sent as one line with the balance. Texts are cleaned of web addresses, which the API refuses.

## Security

- The secret key and webhook secret are stored as Password fields and used only on the server.
- The webhook checks `Blokbay-Signature` (HMAC-SHA256 of `<t>.<raw body>`, 5 minutes of tolerance, constant time comparison) and never trusts the body: the invoice is read again from the API before anything changes. Wrong signatures get 401.

## Tests

```bash
bench --site your-site set-config allow_tests true
bench --site your-site run-tests --app blokbay
```

## License

MIT. See `license.txt`.

Blokbay, https://blokbay.com, mail@blokbay.com

Keywords: ERPNext crypto payments, ERPNext USDC, crypto invoice, stablecoin invoice, USDC invoice, USDT invoice, invoice payment link, accept crypto, B2B crypto payments, non-custodial, Web3 invoicing, blockchain invoice, accounts receivable, international payments.
