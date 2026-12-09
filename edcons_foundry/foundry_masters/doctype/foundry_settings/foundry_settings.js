// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.ui.form.on("Foundry Settings", {
	refresh(frm) {
		frm.add_custom_button(__("Create Missing Masters"), () => {
			frappe.call({ method: "edcons_foundry.install.run_setup", freeze: true, freeze_message: __("Creating stores, items and masters...") }).then((r) => {
				frappe.show_alert({ message: r.message, indicator: "green" });
				frm.reload_doc();
			});
		});
		frm.add_custom_button(__("Command Centre"), () => frappe.set_route("foundry-command-centre"));
		if (frappe.user.has_role("System Manager")) {
			frm.add_custom_button(
				__("Load Demo Data"),
				() =>
					frappe.confirm(
						__("Create sample orders, heats, lots, dispatches and invoices that follow the whole flow? Use this on a test site only."),
						() => frappe.call("edcons_foundry.demo.enqueue_demo").then((r) => frappe.msgprint(r.message))
					),
				__("Setup")
			);
		}
		frm.set_intro(__("Stores, liquid metal and return metal items, grades and defects are created for you. Change anything here; setup never overwrites your values."));
	},
});
