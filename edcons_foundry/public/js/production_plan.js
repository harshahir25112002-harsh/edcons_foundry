// EDCONS Foundry: the plan made from a Sales Order (button Foundry → Plan Production). One line per
// order line (casting + marking) with the pattern to use. Change the Qty or the Pattern when the plan is
// different from the order, check the Foundry Check, then Submit: the Work Orders are made for you.
// No BOM to make or look at (the system keeps it in the background; it is hidden here).
frappe.ui.form.on("Production Plan", {
	setup(frm) {
		frm.set_query("foundry_pattern", "po_items", (doc, cdt, cdn) => ({
			filters: { item_code: locals[cdt][cdn].item_code, status: ["!=", "Scrapped"] },
		}));
	},
	refresh(frm) {
		const grp = __("Foundry");
		const so = ((frm.doc.sales_orders || [])[0] || {}).sales_order;
		if (frm.doc.docstatus === 0 && (frm.doc.po_items || []).length) {
			frm.set_intro(
				__("Change the Planned Qty or the Pattern of a line if the plan is different from the order, check the Foundry Check below, then Submit: the Work Orders are made for you."),
				"blue"
			);
		}
		if (frm.doc.docstatus === 1) {
			frm.set_intro(__("Work Orders are made. Next: Moulding Entry for the moulds, then a Foundry Heat to pour them."), "green");
			frm.add_custom_button(__("Work Orders"), () => frappe.set_route("List", "Work Order", { production_plan: frm.doc.name }), grp);
			frm.add_custom_button(
				__("New Moulding Entry"),
				() =>
					frappe.db
						.get_list("Work Order", { filters: { production_plan: frm.doc.name, docstatus: 1 }, fields: ["name"], order_by: "creation asc", limit: 100 })
						.then((rows) => {
							frappe.flags.foundry_work_orders = rows.map((r) => r.name);
							frappe.new_doc("Moulding Entry");
						}),
				grp
			);
		}
		if (so) {
			if (frm.doc.docstatus === 1) {
				frm.add_custom_button(__("Casting Lots"), () => frappe.set_route("List", "Casting Lot", { sales_order: so }), grp);
			}
			frm.add_custom_button(__("Sales Order {0}", [so]), () => frappe.set_route("Form", "Sales Order", so), grp);
		}
	},
});
