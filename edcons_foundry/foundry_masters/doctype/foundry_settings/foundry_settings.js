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
		frm.set_intro(
			__("Warehouses, return-metal items, grades, sand specs, defects and PM templates are created automatically. Change anything here; setup never overwrites your values.")
		);
	},
});
