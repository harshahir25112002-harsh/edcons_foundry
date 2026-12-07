// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.ui.form.on("First Line Inspection", {
	setup(frm) {
		frm.set_query("heat", "items", () => ({ filters: { docstatus: 1 } }));
	},
	refresh(frm) {
		if (frm.doc.docstatus === 1 && frm.doc.stock_entry) {
			frm.add_custom_button(__("Stock Entry"), () => frappe.set_route("Form", "Stock Entry", frm.doc.stock_entry), __("View"));
			frm.add_custom_button(__("Rejections"), () => frappe.set_route("List", "Casting Rejection", { reference_name: frm.doc.name }), __("View"));
		}
	},
	get_pending(frm) {
		if (!frm.doc.posting_date) return;
		frappe
			.call({
				method: "edcons_foundry.foundry_quality.doctype.first_line_inspection.first_line_inspection.get_pending",
				args: { posting_date: frm.doc.posting_date },
				freeze: true,
			})
			.then((r) => {
				const rows = r.message || [];
				if (!rows.length) return frappe.msgprint(__("No castings are waiting in WIP-Cast for this date."));
				frm.clear_table("items");
				rows.forEach((row) => frm.add_child("items", row));
				(frm.doc.items || []).forEach((row) => fli_calc(frm, row.doctype, row.name));
				frm.refresh_field("items");
				frappe.show_alert({ message: __("{0} item(s) loaded. Enter rejections; good quantity works itself out.", [rows.length]), indicator: "green" });
			});
	},
});

frappe.ui.form.on("First Line Inspection Item", {
	pending_old: fli_calc,
	day_cast: fli_calc,
	night_cast: fli_calc,
	received_qty: fli_calc,
	rej_pouring: fli_calc,
	rej_shot_blast: fli_calc,
	items_remove: fli_totals,
});

function fli_calc(frm, cdt, cdn) {
	const r = locals[cdt][cdn];
	const D = cint(r.pending_old) + cint(r.day_cast) + cint(r.night_cast);
	const I = cint(r.rej_pouring) + cint(r.rej_shot_blast);
	r.total_cast = D;
	r.pending_cf = D - cint(r.received_qty);
	r.total_rejected = I;
	r.good_transferred = cint(r.received_qty) - I;
	frm.refresh_field("items");
	fli_totals(frm);
}

function fli_totals(frm) {
	const L = frm.doc.items || [];
	const recd = L.reduce((a, r) => a + cint(r.received_qty), 0);
	const rej = L.reduce((a, r) => a + cint(r.total_rejected), 0);
	frm.set_value({
		total_cast: L.reduce((a, r) => a + cint(r.total_cast), 0),
		total_received: recd,
		total_rejected: rej,
		total_good: L.reduce((a, r) => a + cint(r.good_transferred), 0),
		rejection_pct: recd ? (rej / recd) * 100 : 0,
	});
}
