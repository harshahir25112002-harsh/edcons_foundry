// EDCONS Foundry: the Sales Order is where an order starts. From here: plan production (Work Orders),
// receive the customer's own metal, and follow the castings (lots) and patterns of this order.
frappe.ui.form.on("Sales Order", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1) return;
		const grp = __("Foundry");
		if (!["Closed", "Completed"].includes(frm.doc.status)) {
			frm.add_custom_button(
				__("Plan Production"),
				() =>
					frappe.call({
						method: "edcons_foundry.events.sales_order.plan_production",
						args: { sales_order: frm.doc.name },
						freeze: true,
						freeze_message: __("Checking pattern, metal and furnace capacity..."),
						callback: (r) => r.message && frappe.set_route("Form", "Production Plan", r.message),
					}),
				grp
			);
			if (frm.doc.customer_supplies_metal) {
				frm.add_custom_button(
					__("Receive Customer Material"),
					() =>
						frappe.call({
							method: "edcons_foundry.events.sales_order.receive_customer_material",
							args: { sales_order: frm.doc.name },
							callback(r) {
								if (!r.message) return;
								const doc = frappe.model.sync(r.message)[0];
								frappe.set_route("Form", doc.doctype, doc.name);
							},
						}),
					grp
				);
			}
		}
		frm.add_custom_button(__("Casting Lots"), () => frappe.set_route("List", "Casting Lot", { sales_order: frm.doc.name }), grp);
		frm.add_custom_button(__("Patterns"), () => frappe.set_route("List", "Foundry Pattern", { reserved_for: frm.doc.name }), grp);
		frm.add_custom_button(__("Profit"), () => frappe.set_route("query-report", "Foundry Profitability", { group_by: "Sales Order" }), grp);

		const waiting = (frm.doc.items || []).filter((d) => d.pattern_status && !/^(Reserved|Shared)/.test(d.pattern_status));
		if (waiting.length) {
			frm.dashboard.add_comment(
				__("Pattern needed before moulding: {0}", [waiting.map((d) => `${d.item_code} (${d.pattern_status})`).join(", ")]),
				"orange",
				true
			);
		}
	},
});
