// Copyright (c) 2026, Blokbay
// License: MIT. See license.txt
// Sales Invoice: "Pay with Blokbay" creates the stablecoin payment link; "Pay in USDC/USDT" opens it.
frappe.ui.form.on("Sales Invoice", {
	refresh(frm) {
		const doc = frm.doc;
		if (doc.docstatus !== 1 || doc.is_return) return;
		const open = doc.blokbay_status === "Open" && doc.blokbay_payment_url;
		if (open) {
			frm.add_custom_button(__("Pay in USDC/USDT"), () => window.open(doc.blokbay_payment_url, "_blank", "noopener"), __("Blokbay"));
			frm.add_custom_button(__("Copy Payment Link"), () => frappe.utils.copy_to_clipboard(doc.blokbay_payment_url), __("Blokbay"));
			const link = $("<a target=\"_blank\" rel=\"noopener\"></a>").attr("href", doc.blokbay_payment_url).text(__("Pay in USDC/USDT"));
			frm.dashboard.set_headline_alert(
				$("<div></div>").append($("<span></span>").text(__("Blokbay payment link:") + " ")).append(link).html(),
				"blue"
			);
		} else if (flt(doc.outstanding_amount) > 0) {
			frm.add_custom_button(__("Pay with Blokbay"), () => {
				frappe
					.call({
						method: "blokbay.api.create_invoice",
						args: { sales_invoice: doc.name },
						freeze: true,
						freeze_message: __("Creating the Blokbay invoice..."),
					})
					.then((r) => {
						if (!r.message) return;
						frappe.show_alert({ message: __("Blokbay payment link created"), indicator: "green" });
						frm.reload_doc();
					});
			});
		}
		if (doc.blokbay_status === "Paid") {
			frm.dashboard.set_headline_alert(frappe.utils.escape_html(__("Paid with Blokbay (USDC/USDT).")), "green");
		}
	},
});
