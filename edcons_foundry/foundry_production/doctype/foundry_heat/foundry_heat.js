// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

const HEAT_STAGES = ["Charging", "Tapped", "Poured", "Shot Blasted", "Inspected", "In Finished Goods", "Dispatched"];

frappe.ui.form.on("Foundry Heat", {
	setup(frm) {
		frm.set_query("furnace", () => ({ filters: { enabled: 1, furnace_type: "Induction" } }));
		frm.set_query("item_code", "charges", () => ({ filters: { is_stock_item: 1, disabled: 0 } }));
		frm.set_query("melter", () => ({ filters: { status: "Active" } }));
	},

	refresh(frm) {
		heat_show_stage_track(frm);
		if (frm.doc.docstatus === 1) {
			heat_show_results(frm);
			frm.add_custom_button(__("Heat Journey"), () => heat_show_journey(frm.doc.name));
			frm.add_custom_button(__("Production Report"), () => heat_make_production_report(frm), __("Create"));
			frm.add_custom_button(__("Spectro Analysis"), () =>
				frappe.new_doc("Spectro Analysis", { heat_type: "Foundry Heat", heat: frm.doc.name, grade: frm.doc.grade })
			, __("Create"));
			frm.add_custom_button(__("Tensile Test"), () => frappe.new_doc("Tensile Test", { heat: frm.doc.name }), __("Create"));
			frm.add_custom_button(__("Microstructure Test"), () => frappe.new_doc("Microstructure Test", { heat: frm.doc.name }), __("Create"));
			if (frm.doc.stock_entry) {
				frm.add_custom_button(__("Charge Stock Entry"), () => frappe.set_route("Form", "Stock Entry", frm.doc.stock_entry), __("View"));
			}
		}
		if (frm.doc.docstatus === 0 && !(frm.doc.charges || []).length) {
			frm.add_custom_button(__("Copy Charge from Last Heat"), () => heat_copy_last_charge(frm));
		}
	},

	furnace(frm) {
		if (frm.doc.furnace && frm.is_new()) {
			frappe.db.get_value("Foundry Furnace", frm.doc.furnace, "last_lining_heat").then((r) => {
				frm.set_value("lining_heat_no", (r.message.last_lining_heat || 0) + 1);
			});
		}
	},

	grade(frm) {
		if (frm.doc.grade) {
			frappe.db.get_value("Metal Grade", frm.doc.grade, "material").then((r) => r.message.material && frm.set_value("material", r.message.material));
		}
	},

	c_pct: heat_calc_ce,
	si_pct: heat_calc_ce,
	p_pct: heat_calc_ce,
	start_time: heat_calc_melting_time,
	tapping_time: heat_calc_melting_time,
	units_consumed: heat_calc_totals,
});

frappe.ui.form.on("Foundry Heat Charge", {
	item_code(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.item_code) return;
		frappe.db.get_value("Item", row.item_code, ["item_group", "valuation_rate"]).then((r) => {
			const g = (r.message.item_group || "").toLowerCase();
			const addition = /ferro|alloy|inocul|carbur|secondary|chemical/.test(g);
			frappe.model.set_value(cdt, cdn, "category", addition ? "Addition" : "Metallic");
			if (!row.rate && r.message.valuation_rate) frappe.model.set_value(cdt, cdn, "rate", r.message.valuation_rate);
		});
	},
	qty_kg: heat_calc_row,
	rate: heat_calc_row,
	category: heat_calc_totals,
	charges_remove: heat_calc_totals,
});

function heat_calc_row(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	frappe.model.set_value(cdt, cdn, "amount", flt(row.qty_kg) * flt(row.rate));
	heat_calc_totals(frm);
}

function heat_calc_totals(frm) {
	let metallic = 0,
		additions = 0,
		cost = 0;
	(frm.doc.charges || []).forEach((r) => {
		cost += flt(r.qty_kg) * flt(r.rate);
		if (r.category === "Addition") additions += flt(r.qty_kg);
		else metallic += flt(r.qty_kg);
	});
	frm.set_value({
		total_metallic: metallic,
		total_additions: additions,
		total_charge_cost: cost,
		cost_per_kg: metallic ? cost / metallic : 0,
		kwh_per_mt: metallic && frm.doc.units_consumed ? flt(frm.doc.units_consumed) / (metallic / 1000) : 0,
	});
}

function heat_calc_ce(frm) {
	if (flt(frm.doc.c_pct) && flt(frm.doc.si_pct)) {
		frm.set_value("ce_pct", flt(frm.doc.c_pct) + (flt(frm.doc.si_pct) + flt(frm.doc.p_pct)) / 3);
	}
}

function heat_calc_melting_time(frm) {
	if (!frm.doc.start_time || !frm.doc.tapping_time) return;
	const a = moment(frm.doc.start_time, "HH:mm:ss"),
		b = moment(frm.doc.tapping_time, "HH:mm:ss");
	let m = b.diff(a, "minutes");
	if (m < 0) m += 24 * 60;
	frm.set_value("melting_minutes", m);
}

function heat_show_stage_track(frm) {
	if (frm.is_new()) return;
	const cur = HEAT_STAGES.indexOf(frm.doc.stage || "Charging");
	const html = `<div class="foundry-track">${HEAT_STAGES.map(
		(s, i) => `<span class="${i < cur ? "done" : i === cur ? "cur" : ""}">${frappe.utils.escape_html(__(s))}</span>`
	).join("")}</div>`;
	frm.dashboard.add_section(html, __("Where this heat is"));
}

function heat_show_results(frm) {
	const d = frm.doc;
	const cell = (label, value, cls = "") => `<div class="${cls}"><small>${label}</small><b>${value}</b></div>`;
	const html = `<div class="foundry-strip">
		${cell(__("Charge"), format_number(d.total_metallic, null, 0) + " kg")}
		${cell(__("FAR"), format_number(d.far_weight, null, 0) + " kg")}
		${cell(__("Yield"), format_number(d.yield_pct, null, 1) + " %", d.far_weight ? (d.yield_pct > 100 ? "bad" : "good") : "")}
		${cell(__("Rejection"), format_number(d.rejection_pct, null, 1) + " %", d.rejection_pct > 8 ? "bad" : "")}
		${cell(__("Return metal"), format_number(d.return_metal_kg, null, 0) + " kg")}
		${cell(__("Metal cost"), format_currency(d.cost_per_kg) + "/kg")}
		${cell(__("Power"), d.kwh_per_mt ? format_number(d.kwh_per_mt, null, 0) + " kWh/t" : "–")}
	</div>`;
	frm.dashboard.add_section(html, __("Results (update automatically)"));
	if (d.chemistry_status === "Out of Range") {
		frm.dashboard.set_headline_alert(
			`<span class="indicator red">${__("Off grade")}: ${frappe.utils.escape_html((d.chemistry_notes || "").replace(/\n/g, "; "))}</span>`
		);
	}
}

function heat_show_journey(heat) {
	frappe.call("edcons_foundry.foundry_production.doctype.foundry_heat.foundry_heat.get_heat_journey", { heat }).then((r) => {
		const ev = r.message.events;
		const e = frappe.utils.escape_html;
		const html = `<ul style="list-style:none;margin:0;padding:0 0 0 14px;border-left:2px solid var(--border-color)">
			${ev
				.map(
					(x) => `<li style="position:relative;padding:4px 0 12px 14px">
					<span style="position:absolute;left:-21px;top:9px;width:12px;height:12px;border-radius:50%;background:${x.title === __("Rejected") ? "var(--red-600, #dc2626)" : "var(--green-600, #059669)"}"></span>
					<b>${e(x.title)}</b> <span class="text-muted small">${e(frappe.datetime.str_to_user(x.time))}</span><br>
					<a href="/app/${frappe.router.slug(x.doctype)}/${encodeURIComponent(x.name)}">${e(x.doctype)} ${e(x.name)}</a>
					${x.detail ? `<div class="text-muted small">${e(x.detail)}</div>` : ""}</li>`
				)
				.join("")}</ul>`;
		const d = new frappe.ui.Dialog({ title: __("Journey of {0}", [heat]), size: "large", fields: [{ fieldtype: "HTML", options: html }] });
		d.show();
	});
}

function heat_make_production_report(frm) {
	frappe.new_doc("Foundry Production Report", {
		posting_date: frm.doc.posting_date,
		shift: frm.doc.shift,
		material: frm.doc.material,
	}).then(() => {
		const f = cur_frm;
		if (f && f.doctype === "Foundry Production Report" && !(f.doc.lines || []).length) {
			f.add_child("lines", { heat_type: "Foundry Heat", heat: frm.doc.name });
			f.refresh_field("lines");
		}
	});
}

function heat_copy_last_charge(frm) {
	frappe.db
		.get_list("Foundry Heat", {
			filters: { docstatus: 1, furnace: frm.doc.furnace || ["is", "set"] },
			fields: ["name"],
			order_by: "posting_date desc, creation desc",
			limit: 1,
		})
		.then((rows) => {
			if (!rows.length) return frappe.msgprint(__("No submitted heat found to copy from."));
			frappe.db.get_doc("Foundry Heat", rows[0].name).then((last) => {
				frm.clear_table("charges");
				last.charges.forEach((c) => frm.add_child("charges", { item_code: c.item_code, category: c.category, qty_kg: c.qty_kg, warehouse: c.warehouse }));
				frm.refresh_field("charges");
				heat_calc_totals(frm);
				frappe.show_alert({ message: __("Charge copied from {0}. Adjust the quantities if needed.", [last.name]), indicator: "green" });
			});
		});
}
