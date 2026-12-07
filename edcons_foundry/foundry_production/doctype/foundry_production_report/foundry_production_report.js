// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.ui.form.on("Foundry Production Report", {
	setup(frm) {
		frm.set_query("heat", "lines", (doc, cdt, cdn) => ({
			filters: { docstatus: 1, stage: ["not in", ["Dispatched"]] },
		}));
		frm.set_query("item_code", "lines", () => ({ filters: { is_casting: 1, disabled: 0 } }));
		frm.set_query("moulder", "lines", () => ({ filters: { enabled: 1 } }));
		frm.set_query("sales_order", "lines", (doc, cdt, cdn) => {
			const row = locals[cdt][cdn];
			const f = { docstatus: 1, status: ["not in", ["Closed", "Completed"]] };
			if (row.customer) f.customer = row.customer;
			return { filters: f };
		});
	},
	refresh(frm) {
		if (frm.doc.docstatus === 1 && frm.doc.stock_entry) {
			frm.add_custom_button(__("Stock Entry"), () => frappe.set_route("Form", "Stock Entry", frm.doc.stock_entry), __("View"));
			frm.add_custom_button(__("Rejections"), () => frappe.set_route("List", "Casting Rejection", { reference_name: frm.doc.name }), __("View"));
		}
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Add Today's Heats"), () => prd_add_heats(frm));
		}
	},
});

frappe.ui.form.on("Foundry Production Line", {
	item_code(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.item_code) return;
		frappe.db.get_value("Item", row.item_code, ["book_weight", "foundry_pattern"]).then((r) => {
			frappe.model.set_value(cdt, cdn, "book_weight", r.message.book_weight || 0);
			if (r.message.foundry_pattern) frappe.model.set_value(cdt, cdn, "pattern", r.message.foundry_pattern);
			prd_recalc(frm, cdt, cdn);
		});
	},
	sales_order(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.sales_order && !row.customer) {
			frappe.db.get_value("Sales Order", row.sales_order, "customer").then((r) => frappe.model.set_value(cdt, cdn, "customer", r.message.customer));
		}
	},
	nos: prd_recalc,
	book_weight: prd_recalc,
	rejected_nos: prd_recalc,
	uncast_nos: prd_recalc,
	weight: prd_totals,
	lines_remove: prd_totals,
});

function prd_recalc(frm, cdt, cdn) {
	const r = locals[cdt][cdn];
	const bw = flt(r.book_weight);
	frappe.model.set_value(cdt, cdn, "weight", cint(r.nos) * bw);
	frappe.model.set_value(cdt, cdn, "rejected_weight", cint(r.rejected_nos) * bw);
	frappe.model.set_value(cdt, cdn, "uncast_weight", cint(r.uncast_nos) * bw);
	prd_totals(frm);
}

function prd_totals(frm) {
	const L = frm.doc.lines || [];
	frm.set_value({
		total_pcs: L.reduce((a, r) => a + cint(r.nos), 0),
		total_weight: L.reduce((a, r) => a + flt(r.weight), 0),
		total_rejected_pcs: L.reduce((a, r) => a + cint(r.rejected_nos), 0),
		total_rejected_weight: L.reduce((a, r) => a + flt(r.rejected_weight), 0),
		uncast_pcs: L.reduce((a, r) => a + cint(r.uncast_nos), 0),
	});
}

function prd_add_heats(frm) {
	frappe.db
		.get_list("Foundry Heat", {
			filters: { docstatus: 1, posting_date: frm.doc.posting_date, stage: "Tapped" },
			fields: ["name"],
			order_by: "creation asc",
		})
		.then((rows) => {
			const have = new Set((frm.doc.lines || []).map((r) => r.heat));
			let n = 0;
			rows.filter((h) => !have.has(h.name)).forEach((h) => {
				frm.add_child("lines", { heat_type: "Foundry Heat", heat: h.name });
				n++;
			});
			frm.refresh_field("lines");
			frappe.show_alert({ message: n ? __("{0} tapped heat(s) added. Fill item, moulder and nos.", [n]) : __("No new tapped heats on this date."), indicator: n ? "green" : "orange" });
		});
}
