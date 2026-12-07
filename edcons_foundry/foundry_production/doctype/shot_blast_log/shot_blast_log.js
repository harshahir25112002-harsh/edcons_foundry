// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.ui.form.on("Shot Blast Log", {
	get_pending(frm) {
		frappe
			.call({ method: "edcons_foundry.foundry_production.doctype.shot_blast_log.shot_blast_log.get_pending", freeze: true })
			.then((r) => {
				const rows = r.message || [];
				if (!rows.length) return frappe.msgprint(__("Nothing is waiting for shot blasting."));
				frm.clear_table("lines");
				rows.forEach((row, i) => frm.add_child("lines", Object.assign({ cycle_no: i + 1, weight: flt(row.nos) * flt(row.std_weight) }, row)));
				frm.refresh_field("lines");
				sb_totals(frm);
			});
	},
	time_from: sb_hours,
	time_to: sb_hours,
});

frappe.ui.form.on("Shot Blast Line", {
	nos(frm, cdt, cdn) {
		const r = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "weight", cint(r.nos) * flt(r.std_weight));
		sb_totals(frm);
	},
	rejected: sb_totals,
	lines_remove: sb_totals,
});

function sb_totals(frm) {
	const L = frm.doc.lines || [];
	frm.set_value({
		total_cycles: new Set(L.map((r) => r.cycle_no).filter(Boolean)).size || L.length,
		total_pcs: L.reduce((a, r) => a + cint(r.nos), 0),
		total_kgs: L.reduce((a, r) => a + flt(r.weight), 0),
		total_rejected: L.reduce((a, r) => a + cint(r.rejected), 0),
	});
}

function sb_hours(frm) {
	if (!frm.doc.time_from || !frm.doc.time_to) return;
	let h = moment(frm.doc.time_to, "HH:mm:ss").diff(moment(frm.doc.time_from, "HH:mm:ss"), "minutes") / 60;
	if (h < 0) h += 24;
	frm.set_value("working_hours", Math.round(h * 100) / 100);
}
