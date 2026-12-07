// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.ui.form.on("Finishing Inspection", {
	refresh(frm) {
		if (frm.doc.docstatus === 1 && frm.doc.stock_entry) {
			frm.add_custom_button(__("Stock Entry"), () => frappe.set_route("Form", "Stock Entry", frm.doc.stock_entry), __("View"));
		}
	},
	get_stock(frm) {
		if (!frm.doc.posting_date) return;
		frappe
			.call({
				method: "edcons_foundry.foundry_quality.doctype.finishing_inspection.finishing_inspection.get_stock",
				args: { posting_date: frm.doc.posting_date },
				freeze: true,
			})
			.then((r) => {
				const rows = r.message || [];
				if (!rows.length) return frappe.msgprint(__("No unfinished castings in stock."));
				frm.clear_table("items");
				rows.forEach((row) => frm.add_child("items", row));
				(frm.doc.items || []).forEach((row) => fin_calc(frm, row.doctype, row.name));
				frm.refresh_field("items");
				frappe.show_alert({ message: __("{0} item(s) loaded. Enter finish done and rejections.", [rows.length]), indicator: "green" });
			});
	},
});

frappe.ui.form.on("Finishing Inspection Item", {
	casting_recd_uf: fin_calc,
	rejection: fin_calc,
	finish_done: fin_calc,
	items_remove: fin_totals,
});

function fin_calc(frm, cdt, cdn) {
	const r = locals[cdt][cdn];
	r.total_uf = cint(r.old_uf_stock) + cint(r.casting_recd_uf); // C = A+B
	r.net_good = r.total_uf - cint(r.rejection); // E = C-D
	r.unfinished_stock = r.net_good - cint(r.finish_done); // G = E-F
	r.finish_stock_in_hand = cint(r.old_finish_stock) + cint(r.finish_done) - cint(r.despatch); // I = Z+F-H
	r.total_stock = r.unfinished_stock + r.finish_stock_in_hand; // J = G+I
	if (r.unfinished_stock < 0) {
		frappe.show_alert({ message: __("Row {0}: finish done is more than the good castings available", [r.idx]), indicator: "red" });
	}
	frm.refresh_field("items");
	fin_totals(frm);
}

function fin_totals(frm) {
	const L = frm.doc.items || [];
	frm.set_value({
		total_finished: L.reduce((a, r) => a + cint(r.finish_done), 0),
		total_rejected: L.reduce((a, r) => a + cint(r.rejection), 0),
		total_despatch: L.reduce((a, r) => a + cint(r.despatch), 0),
		total_fg_stock: L.reduce((a, r) => a + cint(r.finish_stock_in_hand), 0),
	});
}
