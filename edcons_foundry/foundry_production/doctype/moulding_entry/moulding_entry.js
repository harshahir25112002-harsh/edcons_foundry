// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.ui.form.on("Moulding Entry", {
	setup(frm) {
		frm.set_query("work_order", "lines", () => ({
			filters: { docstatus: 1, status: ["not in", ["Stopped", "Closed", "Completed", "Cancelled"]] },
		}));
	},
	onload(frm) {
		// opened from a Work Order or a Production Plan (button New Moulding Entry): its lines are ready
		const wos = frappe.flags.foundry_work_orders;
		if (!frm.is_new() || !wos || !wos.length) return;
		frappe.flags.foundry_work_orders = null;
		frm.doc.lines = (frm.doc.lines || []).filter((r) => r.work_order);
		const have = new Set(frm.doc.lines.map((r) => r.work_order));
		wos.filter((wo) => !have.has(wo)).forEach((wo) => frm.add_child("lines", { work_order: wo, method: "Machine" }));
		frm.refresh_field("lines");
	},
	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.set_intro(__("One line per Work Order: moulds made, moulds rejected at inspection (they are blocked) and who made them. Submit at the end of the shift."), "blue");
			frm.add_custom_button(__("Get Open Work Orders"), () => {
				frappe.db
					.get_list("Work Order", {
						filters: { docstatus: 1, status: ["in", ["Not Started", "In Process"]] },
						fields: ["name", "production_item"],
						limit: 50,
						order_by: "creation asc",
					})
					.then((rows) => {
						const have = new Set((frm.doc.lines || []).map((r) => r.work_order));
						rows.filter((r) => !have.has(r.name)).forEach((r) => frm.add_child("lines", { work_order: r.name, item_code: r.production_item, method: "Machine" }));
						frm.refresh_field("lines");
					});
			});
		}
		if (frm.doc.docstatus === 1 && !frm.doc.labour_verified) {
			frm.add_custom_button(__("Verify Labour"), () =>
				frappe.xcall("edcons_foundry.utils.foundry.verify_labour", { doctype: frm.doctype, name: frm.doc.name }).then(() => frm.reload_doc())
			);
		}
	},
});
