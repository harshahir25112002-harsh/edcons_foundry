// EDCONS Foundry: a Work Order is one order line to make (casting + marking + pattern), made for you when
// the Production Plan is submitted. Moulds are entered in a Moulding Entry, poured in a Foundry Heat, and
// the castings come into stock at Shakeout on the Casting Lot (not with Start / Finish here).
// The BOM, operations and required items are hidden: nothing to enter there.
frappe.provide("edcons_foundry");

edcons_foundry.is_casting = function (item_code) {
	edcons_foundry._casting = edcons_foundry._casting || {};
	if (item_code in edcons_foundry._casting) return Promise.resolve(edcons_foundry._casting[item_code]);
	return frappe.db.get_value("Item", item_code, "is_casting").then((r) => {
		edcons_foundry._casting[item_code] = !!(r.message && r.message.is_casting);
		return edcons_foundry._casting[item_code];
	});
};

frappe.ui.form.on("Work Order", {
	setup(frm) {
		frm.set_query("foundry_pattern", () => ({ filters: { item_code: frm.doc.production_item, status: ["!=", "Scrapped"] } }));
	},
	refresh(frm) {
		if (frm.is_new() || !frm.doc.production_item) return;
		edcons_foundry.is_casting(frm.doc.production_item).then((casting) => {
			if (!casting) return;
			["Finish", "Start", "Create Pick List", "Material Consumption"].forEach((label) => frm.remove_custom_button(label));
			const d = frm.doc;
			if (d.docstatus !== 1) return;
			const waiting = Math.max((d.moulds_approved || 0) - (d.moulds_poured || 0), 0);
			frm.set_intro(
				__("Moulds approved {0}, poured {1}, waiting to pour {2}. Good castings {3}, approved by final QC {4} of {5}. Castings come into stock at Shakeout on the Casting Lot.", [
					d.moulds_approved || 0,
					d.moulds_poured || 0,
					waiting,
					d.castings_good || 0,
					d.castings_approved || 0,
					d.qty,
				]),
				"blue"
			);
			const grp = __("Foundry");
			if (!["Stopped", "Closed", "Completed"].includes(d.status)) {
				frm.add_custom_button(
					__("New Moulding Entry"),
					() => {
						frappe.flags.foundry_work_orders = [d.name];
						frappe.new_doc("Moulding Entry");
					},
					grp
				);
			}
			frm.add_custom_button(__("Casting Lots"), () => frappe.set_route("List", "Casting Lot", { work_order: d.name }), grp);
			if (d.foundry_pattern) {
				frm.add_custom_button(__("Pattern {0}", [d.foundry_pattern]), () => frappe.set_route("Form", "Foundry Pattern", d.foundry_pattern), grp);
			}
			if (d.production_plan) {
				frm.add_custom_button(__("Production Plan"), () => frappe.set_route("Form", "Production Plan", d.production_plan), grp);
			}
			if (d.sales_order) {
				frm.add_custom_button(__("Sales Order {0}", [d.sales_order]), () => frappe.set_route("Form", "Sales Order", d.sales_order), grp);
			}
		});
	},
});
