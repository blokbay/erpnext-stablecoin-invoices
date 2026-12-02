# Copyright (c) 2026, Blokbay
# License: MIT. See license.txt
"""One-click connection to Blokbay ("Connect with Blokbay" and "start with just a wallet") and the status panel.

Python version of plugins/php-shared/BlokbayConnect.php.tpl (same flow, same texts: the translations are the ones of
plugins/wordpress-shared/connect-i18n.json, added to translations/<lang>.csv by tools/add-connect-translations.py).

Flow A: connect_url() -> https://blokbay.com/connect (sign in, confirm the wallet) -> return URL of this site with code and state ->
check_return() and token() (PKCE: the verifier stays on this server, only its SHA-256 goes to Blokbay).
Flow B: express() creates a new Blokbay account for the email and the wallet (never an existing account).

Nothing here touches the database: the whitelisted methods of blokbay.api keep the state (cache of the site, one key per user) and save
the keys in Blokbay Settings.
"""

import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import datetime, timezone
from html import escape
from urllib.parse import urlencode, urlparse

import requests

DEFAULT_BASE = "https://blokbay.com"
WALLET_GUIDE = "https://blokbay.com/guides/which-wallet-receive-crypto-payments-seller"
COINS = ("USDT", "USDC", "ETH", "BTC", "SOL")
STATE_TTL = 1800


def _tr(text):
	"""Translated text (Frappe csv of the language of the user); the English text outside of Frappe."""
	try:
		import frappe

		return frappe._(text)
	except Exception:
		return text


def fmt(text, *args):
	"""Fills %s and %1$s in a (translated) text; the translations of the other Blokbay plugins use the same placeholders."""
	for i, value in enumerate(args, 1):
		text = text.replace(f"%{i}$s", str(value))
	for value in args:
		if "%s" in text:
			text = text.replace("%s", str(value), 1)
	return text


def e(value):
	return escape(str(value), quote=True)


def clean_base(base):
	"""API address: https only (http for localhost), default https://blokbay.com."""
	base = (base or "").strip().rstrip("/")
	parts = urlparse(base) if base else None
	if not parts or not parts.hostname or not parts.scheme:
		return DEFAULT_BASE
	local = parts.hostname in ("localhost", "127.0.0.1")
	if parts.scheme != "https" and not (parts.scheme == "http" and local):
		return DEFAULT_BASE
	return base


def new_state():
	"""New state and PKCE verifier, to keep server side until the administrator comes back."""
	return {"state": secrets.token_hex(20), "verifier": secrets.token_hex(32), "time": int(time.time())}


def check_return(saved, state, code, error=""):
	"""Result of the return from Blokbay: 'ok', 'state' (expired, another browser, replay), 'cancelled' or 'failed'.
	`saved` is the state kept by the site, already deleted from the store before this call (one use only)."""
	state = str(state or "")
	if (
		not isinstance(saved, dict)
		or not saved.get("state")
		or not saved.get("verifier")
		or not state
		or not hmac.compare_digest(str(saved["state"]), state)
		or int(saved.get("time") or 0) < time.time() - STATE_TTL
	):
		return "state"
	if error:
		return "cancelled"
	if not re.fullmatch(r"[0-9a-f]{64}", str(code or "")):
		return "failed"
	return "ok"


def valid_wallet(wallet):
	return bool(re.fullmatch(r"0x[0-9a-fA-F]{40}", str(wallet or "")))


def valid_email(email):
	email = str(email or "")
	return len(email) <= 254 and bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email))


def keys(res):
	"""Keys of an answer of /connect/token or /connect/express, checked one by one (None when something is wrong)."""
	sk, pk, wh = res.get("secret_key"), res.get("public_key"), res.get("webhook_secret")
	if not (
		isinstance(sk, str)
		and re.fullmatch(r"sk_live_[0-9a-f]{48}", sk)
		and isinstance(pk, str)
		and re.fullmatch(r"pk_live_[0-9a-f]{8,64}", pk)
		and isinstance(wh, str)
		and re.fullmatch(r"whsec_[0-9a-f]{16,128}", wh)
	):
		return None
	account = res.get("account") if isinstance(res.get("account"), dict) else {}
	email = account.get("email") if isinstance(account.get("email"), str) and valid_email(account.get("email")) else ""
	return {"secret_key": sk, "public_key": pk, "webhook_secret": wh, "email": email}


def coins(acc):
	"""Coins the account can receive, from an answer of account()."""
	out = []
	for coin in acc.get("coins") or []:
		if isinstance(coin, str) and coin in COINS and coin not in out:
			out.append(coin)
	return out


class BlokbayConnect:
	def __init__(self, base="", lang="en", transport=None):
		self.base = clean_base(base)
		self.lang = (re.sub(r"[^A-Za-z]", "", str(lang or ""))[:2] or "en").lower()
		self.transport = transport

	# ------------------------------------------------------------------ Blokbay

	def lang2(self):
		return self.lang

	def connect_url(self, site, return_url, webhook, platform, state, verifier):
		query = {
			"site": site.rstrip("/"),
			"return": return_url,
			"webhook": webhook,
			"platform": platform,
			"state": state,
			"code_challenge": hashlib.sha256(verifier.encode()).hexdigest(),
			"lang": self.lang2(),
		}
		return self.base + "/connect?" + urlencode(query)

	def status(self):
		"""Server switch: {'connect': bool, 'express': bool}; both False when Blokbay cannot be reached."""
		res = self._send("GET", "/api/v1/connect/status")
		return {"connect": bool(res.get("connect")), "express": bool(res.get("express"))}

	def token(self, code, verifier):
		return self._keys_or_error(self._send("POST", "/api/v1/connect/token", {"code": str(code), "code_verifier": str(verifier)}))

	def express(self, site, email, wallet, platform, webhook):
		wallet, email = str(wallet or "").strip(), str(email or "").strip()
		if not valid_wallet(wallet):
			return {"error": "wallet"}
		if not valid_email(email):
			return {"error": "email"}
		res = self._keys_or_error(
			self._send(
				"POST",
				"/api/v1/connect/express",
				{"site": site.rstrip("/"), "email": email, "wallet": wallet, "platform": platform, "webhook": webhook, "lang": self.lang2()},
			)
		)
		if "error" in res and res["error"] not in ("account_exists", "rate_limited", "wallet", "email", "site"):
			res["error"] = "failed"
		return res

	def account(self, secret_key):
		"""Status of the account (GET /api/v1/account): yes/no flags, coins and dates only. '_code' is the HTTP status."""
		return self._send("GET", "/api/v1/account", None, secret_key)

	def _keys_or_error(self, res):
		found = keys(res)
		if found:
			return found
		error = re.sub(r"[^a-z_]", "", str(res.get("error") or "").lower()) if isinstance(res.get("error"), str) else ""
		return {"error": error or "failed"}

	def _send(self, method, path, data=None, secret_key=""):
		"""JSON request to Blokbay; '_code' is the HTTP status (0 when Blokbay cannot be reached)."""
		headers = {"Accept": "application/json", "User-Agent": "Blokbay-ERPNext/1.2"}
		if secret_key:
			headers["Authorization"] = "Bearer " + secret_key
		body = None
		if data is not None:
			headers["Content-Type"] = "application/json"
			body = json.dumps(data)
		try:
			if self.transport:
				res = self.transport(method, self.base + path, headers, body)
			else:
				response = requests.request(method, self.base + path, data=body, headers=headers, timeout=20, allow_redirects=False)
				res = {"code": response.status_code, "body": response.text}
		except requests.exceptions.RequestException:
			return {"error": "unreachable", "_code": 0}
		try:
			parsed = json.loads(res.get("body") or "")
		except ValueError:
			parsed = None
		if not isinstance(parsed, dict):
			parsed = {"error": "bad_response" if int(res.get("code") or 0) > 0 else "unreachable"}
		parsed["_code"] = int(res.get("code") or 0)
		return parsed

	# ------------------------------------------------------------------ texts

	def t(self, text):
		return _tr(text)

	def message(self, result):
		"""Notice for a result code: (type, text) with type success, warning or danger; None for an unknown code."""
		m = {
			"connected": ("success", "Your site is connected to Blokbay: the keys and the payment notifications are set up."),
			"activated": ("success", "Crypto payments are active and go straight to your wallet. We created your Blokbay account: check your inbox to open your dashboard."),
			"cancelled": ("warning", "The connection was cancelled. Nothing was changed."),
			"state": ("danger", "The connection could not be verified (it expired or was started in another browser). Click the button again."),
			"failed": ("danger", "Blokbay could not complete the connection. Try again in a minute, or paste your API keys in the advanced settings."),
			"account_exists": ("warning", 'This email already has a Blokbay account. Use "Connect with Blokbay" to connect this site to it.'),
			"rate_limited": ("warning", 'Too many activations from here right now. Use "Connect with Blokbay" instead, or try again later.'),
			"wallet": ("danger", "The wallet address is not valid: paste an EVM address (0x followed by 40 characters)."),
			"email": ("danger", "Enter a valid email address."),
			"site": ("danger", "One-click activation needs a public https address for this site. Paste your API keys in the advanced settings instead."),
		}
		return (m[result][0], self.t(m[result][1])) if result in m else None

	def advanced(self):
		"""Title and note of the manual keys section."""
		return (
			self.t("Advanced settings: API keys (for developers)"),
			self.t("These fields are filled in automatically when you connect. Paste keys by hand only if you manage them yourself."),
		)

	def _row(self, key, ok, text, label="", url=""):
		html = (
			f'<li id="blokbay-status-{e(key)}" data-ok="{1 if ok else 0}" style="display:flex;gap:10px;align-items:flex-start;margin:0;'
			f'padding:8px 0;border-top:1px solid #f0f0f1;list-style:none"><span aria-hidden="true" style="flex:none;width:12px;height:12px;'
			f'border-radius:50%;margin-top:4px;background:{"#00a32a" if ok else "#d63638"}"></span><span>{e(text)}'
		)
		if label and url:
			external = url.startswith(self.base)
			html += f' <a href="{e(url)}"' + (' target="_blank" rel="noopener noreferrer"' if external else "") + f">{e(label)}</a>"
		return html + "</span></li>"

	def _panel(self, rows, button):
		html = (
			'<div id="blokbay-status" style="border:1px solid #d1d8dd;border-radius:6px;padding:14px 20px;max-width:760px;margin:0 0 14px">'
			f'<h3 style="margin:0 0 8px">{e(self.t("Status"))}</h3><ul style="margin:0;padding:0">{rows}</ul>'
		)
		if button:
			html += (
				f'<p style="margin:12px 0 0"><a class="btn btn-default btn-sm" id="blokbay-test-payment" href="{e(self.base + "/dashboard/gateway#first-pay")}"'
				f' target="_blank" rel="noopener noreferrer">{e(self.t("Make a 1 USD test payment"))}</a></p>'
			)
		return html + "</div>"

	def status_panel(self, acc, webhook_seen, site_host, again_url):
		"""Status panel (shown when keys are saved). `webhook_seen`: unix time of the last signed event received (0 if none)."""
		code = int(acc.get("_code") or 0)
		if code != 200 or not acc.get("public_key"):
			if code == 401:
				rows = self._row("keys", False, self.t("Blokbay does not accept the saved secret key (it was replaced or mistyped): payments cannot be created."), self.t("Connect again"), again_url)
			else:
				rows = self._row("keys", False, self.t("Blokbay could not be reached right now, so the status cannot be shown. Reload this page in a minute."))
			return self._panel(rows, False)
		rows = self._row("keys", True, self.t("Connected: the API keys are valid."))
		have = coins(acc)
		if acc.get("can_receive") and have:
			rows += self._row("wallet", True, fmt(self.t("Wallet set: your customers can pay with %s."), ", ".join(have)))
		else:
			rows += self._row("wallet", False, self.t("No wallet address yet: customers cannot pay until you add the address where you want to be paid."), self.t("Add your wallet"), self.base + "/dashboard/settings")
		webhook = acc.get("webhook") if isinstance(acc.get("webhook"), dict) else {}
		wh_host = webhook.get("host") if isinstance(webhook.get("host"), str) else ""
		if not webhook.get("set"):
			rows += self._row("webhook", False, self.t("Payment notifications are not set up: Blokbay does not know the address of this site, so payments are confirmed only when the customer comes back."), self.t("Connect again"), again_url)
		elif wh_host and wh_host.lower() != str(site_host).lower():
			rows += self._row("webhook", False, fmt(self.t("Payment notifications go to another site (%s), not to this site."), wh_host), self.t("Connect again"), again_url)
		elif int(webhook_seen or 0) > 0:
			when = datetime.fromtimestamp(int(webhook_seen), timezone.utc).strftime("%Y-%m-%d %H:%M") + " UTC"
			rows += self._row("webhook", True, fmt(self.t("Payment notifications work: last event received on %s."), when))
		else:
			rows += self._row("webhook", False, self.t("No payment notification has reached this site yet. Send a test event from your Blokbay dashboard and reload this page."), self.t("Send a test event"), self.base + "/dashboard/gateway#webhook")
		last = acc.get("last_paid_payment") if isinstance(acc.get("last_paid_payment"), dict) else {}
		amount, currency, paid_at = str(last.get("amount") or ""), str(last.get("currency") or ""), last.get("paid_at")
		when = None
		if isinstance(paid_at, str):
			try:
				when = datetime.fromisoformat(paid_at.replace("Z", "+00:00")).astimezone(timezone.utc)
			except ValueError:
				when = None
		if re.fullmatch(r"\d{1,12}(\.\d{1,8})?", amount) and re.fullmatch(r"[A-Z]{3,5}", currency) and when:
			rows += self._row("payment", True, fmt(self.t("Last payment received: %1$s %2$s on %3$s."), amount, currency, when.strftime("%Y-%m-%d %H:%M") + " UTC"))
		else:
			rows += self._row("payment", False, self.t("No payment received yet. Make a real test payment of 1 USD and watch it arrive in your wallet."))
		return self._panel(rows, True)

	def box(self, connected, email, status, result="", as_form=True):
		"""'Connect with Blokbay' box: button, wallet-only form, help for who has no wallet; or the connected account.
		The buttons and the form are driven by the JavaScript of the settings page (they call the whitelisted methods with the CSRF token of
		Frappe). `as_form` False: a div instead of a form (the Desk drops the form tags of an HTML field)."""
		if not status.get("connect"):
			return ""
		html = '<div id="blokbay-connect-box" style="border:1px solid #d1d8dd;border-left:4px solid #b8935a;border-radius:6px;padding:16px 20px;max-width:760px;margin:0 0 16px">'
		notice = self.message(result) if result else None
		if notice:
			color = {"success": "#00a32a", "warning": "#dba617"}.get(notice[0], "#d63638")
			html += f'<div id="blokbay-connect-result" data-result="{e(result)}" role="status" style="border-left:4px solid {color};padding:8px 12px;margin:0 0 14px"><p style="margin:0">{e(notice[1])}</p></div>'
		if connected:
			html += f'<h3 style="margin:0 0 6px">{e(self.t("Connected to Blokbay"))}</h3>'
			if email:
				html += f'<p id="blokbay-connect-account">{e(fmt(self.t("Blokbay account: %s"), email))}</p>'
			html += f'<p><a class="btn btn-default" href="{e(self.base + "/dashboard/gateway")}" target="_blank" rel="noopener noreferrer">{e(self.t("Open the Blokbay dashboard"))}</a> '
			html += f'<a class="btn btn-default" id="blokbay-reconnect-button" data-blokbay-start="1" href="#">{e(self.t("Connect again"))}</a></p>'
			return html + "</div>"
		html += f'<h3 style="margin:0 0 6px">{e(self.t("Connect with Blokbay in one click"))}</h3>'
		html += f'<p>{e(self.t("Sign in to Blokbay (or create your account), confirm the wallet where you want to be paid and come back here: the keys and the payment notifications are set up for you. Nothing to copy."))}</p>'
		html += f'<p><a class="btn btn-primary" id="blokbay-connect-button" data-blokbay-start="1" href="#">{e(self.t("Connect with Blokbay"))}</a></p>'
		if status.get("express"):
			html += f'<hr style="margin:18px 0"><h3 style="margin:0 0 6px">{e(self.t("Or start with just a wallet"))}</h3>'
			html += f'<p>{e(self.t("Enter the wallet address where you want to be paid and your email. Payments work right away and go straight to that wallet; we create your Blokbay account and email you the link to your dashboard."))}</p>'
			html += '<form id="blokbay-express-form" onsubmit="return false">' if as_form else '<div id="blokbay-express-form">'
			html += f'<p><label for="blokbay-express-wallet"><strong>{e(self.t("Wallet address (EVM: Ethereum, Polygon, BNB Chain, Base, Arbitrum)"))}</strong></label><br>'
			html += '<input type="text" class="form-control" id="blokbay-express-wallet" name="blokbay_wallet" placeholder="0x..." maxlength="42" pattern="0x[0-9a-fA-F]{40}" autocomplete="off" spellcheck="false" style="width:100%;max-width:420px"></p>'
			html += f'<p><label for="blokbay-express-email"><strong>{e(self.t("Email"))}</strong></label><br>'
			html += f'<input type="email" class="form-control" id="blokbay-express-email" name="blokbay_email" value="" autocomplete="email" style="width:100%;max-width:420px"></p>'
			html += f'<p><button type="{"submit" if as_form else "button"}" class="btn btn-default" id="blokbay-express-button">{e(self.t("Activate"))}</button></p>' + ("</form>" if as_form else "</div>")
			html += f'<p class="text-muted">{e(self.t("Only the public address: Blokbay never asks for private keys or recovery phrases. Already have a Blokbay account? Use \"Connect with Blokbay\"."))}</p>'
		html += (
			f'<p class="text-muted" id="blokbay-no-wallet"><strong>{e(self.t("No wallet yet? Create one in 2 minutes."))}</strong> '
			f'{e(self.t("Do not use the deposit address of an exchange: use a wallet whose keys you hold."))} '
			f'<a href="{e(WALLET_GUIDE)}" target="_blank" rel="noopener noreferrer">{e(self.t("Which wallet to choose"))}</a></p>'
		)
		return html + "</div>"
