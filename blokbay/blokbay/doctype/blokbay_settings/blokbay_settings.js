// Copyright (c) 2026, Blokbay
// License: MIT. See license.txt
// "Connect with Blokbay" and "start with just a wallet": every action is a POST made by frappe.call, which sends the CSRF token of the
// Desk; the whitelisted methods (blokbay.api.connect_*) are for System Manager only. The Blokbay address comes back from the server.
frappe.ui.form.on("Blokbay Settings", {
	setup(frm) {
		frm.set_query("payment_account", () => ({ filters: { account_type: ["in", ["Bank", "Cash"]], is_group: 0 } }));
	},
	refresh(frm) {
		frm.add_custom_button(__("Copy Webhook URL"), () => frappe.utils.copy_to_clipboard(frm.doc.webhook_url));
		if (!frm.is_dirty()) {
			frm.add_custom_button(__("Test Connection"), () =>
				frappe.call({ method: "blokbay.api.test_connection", freeze: true }).then((r) => r.message && frappe.show_alert({ message: r.message, indicator: "green" }))
			);
		}
		blokbay_connect_panel(frm);
	},
});

function blokbay_connect_panel(frm) {
	const field = frm.fields_dict.connect_html;
	if (!field || !frappe.user.has_role("System Manager")) return;
	const result = new URLSearchParams(window.location.search).get("blokbay_connect") || "";
	frappe.call({ method: "blokbay.api.connect_panel", args: { result } }).then((r) => {
		if (!r.message) return;
		field.$wrapper.html(r.message.html);
		field.$wrapper.find("[data-blokbay-start]").on("click", (event) => {
			event.preventDefault();
			frappe.call({ method: "blokbay.api.connect_start", freeze: true }).then((s) => {
				if (s.message && s.message.url) window.location.href = s.message.url;
			});
		});
		field.$wrapper.find("#blokbay-express-button").on("click", (event) => {
			event.preventDefault();
			frappe
				.call({
					method: "blokbay.api.connect_express",
					args: { wallet: field.$wrapper.find("#blokbay-express-wallet").val(), email: field.$wrapper.find("#blokbay-express-email").val() },
					freeze: true,
				})
				.then((x) => {
					window.location.href = "/app/blokbay-settings?blokbay_connect=" + encodeURIComponent((x.message && x.message.result) || "failed");
				});
		});
	});
}
