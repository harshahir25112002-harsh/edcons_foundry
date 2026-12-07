// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.ui.form.on("Foundry Settings", {
	refresh(frm) {
		frm.add_custom_button(__("Create Missing Masters"), () => {
			frappe.call({ method: "edcons_foundry.install.run_setup", freeze: true, freeze_message: __("Creating warehouses, items and masters...") }).then((r) => {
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
						__("Create about 9 days of sample heats, production, inspections, dispatches and maintenance? Use this on a test site only."),
						() => frappe.call("edcons_foundry.demo.enqueue_demo").then((r) => frappe.msgprint(r.message))
					),
				__("Setup")
			);
		}
		frm.set_intro(
			__("Warehouses, return-metal items, grades, sand specs, defects and PM templates are created automatically. Change anything here; setup never overwrites your values.")
		);
	},
});
