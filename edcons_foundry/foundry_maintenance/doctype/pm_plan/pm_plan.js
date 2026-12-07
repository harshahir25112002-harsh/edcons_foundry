// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.ui.form.on("PM Plan", {
	setup(frm) {
		frm.set_query("template", () => ({ filters: { checklist_type: "Preventive Maintenance" } }));
	},
	template(frm) {
		if (!frm.doc.template) return;
		const load = () => frm.call("load_template").then(() => frm.refresh_field("tasks"));
		if ((frm.doc.tasks || []).length) {
			frappe.confirm(__("Replace the current tasks with the template's tasks?"), load);
		} else {
			load();
		}
	},
	refresh(frm) {
		if (!frm.is_new()) {
			frm.add_custom_button(__("PM Jobs"), () => frappe.set_route("List", "PM Job", { pm_plan: frm.doc.name }));
		}
	},
});
