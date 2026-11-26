// Copyright (c) 2026, Blokbay
// License: MIT. See license.txt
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
	},
});
