// EDCONS Foundry: the foundry check (pattern, metal, furnace capacity) is shown on the plan; submitting
// the plan makes and submits the Work Orders.
frappe.ui.form.on("Production Plan", {
	refresh(frm) {
		if (frm.doc.docstatus === 0 && (frm.doc.po_items || []).length) {
			frm.set_intro(__("Check the Foundry Check below, then Submit: the Work Orders are made for you."), "blue");
		}
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("Work Orders"), () => frappe.set_route("List", "Work Order", { production_plan: frm.doc.name }), __("Foundry"));
			frm.add_custom_button(__("Moulding Entry"), () => frappe.new_doc("Moulding Entry"), __("Foundry"));
		}
	},
});
