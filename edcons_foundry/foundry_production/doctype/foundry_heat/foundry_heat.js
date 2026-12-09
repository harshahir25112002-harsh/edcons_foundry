// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

const HEAT_METHOD = "edcons_foundry.foundry_production.doctype.foundry_heat.foundry_heat.";

frappe.ui.form.on("Foundry Heat", {
	setup(frm) {
		frm.set_query("furnace", () => ({ filters: { is_furnace: 1 } }));
		frm.set_query("work_order", "pourings", () => ({
			filters: { docstatus: 1, status: ["not in", ["Stopped", "Closed", "Completed", "Cancelled"]] },
		}));
		frm.set_query("alloy_item", "tests", () => ({ filters: { is_stock_item: 1, disabled: 0 } }));
	},

	refresh(frm) {
		const d = frm.doc;
		const steps = {
			Charging: __("Add the charge, melt, then add a spectro test row"),
			"QC Pending": __("Quality: check the test and click Heat QC → Approve (or Reject)"),
			"QC Rejected": __("Add alloy on the failed test row, test again (new row), then approve"),
			"QC Approved": __("Pour: enter Molten Metal Tapped and one pouring row per Work Order, then Submit"),
			Poured: __("Lots were made for you. Enter the test bar (tensile) results below when ready."),
			Closed: __("Heat closed"),
		};
		if (steps[d.status]) frm.set_intro(`<b>${__("Next step")}:</b> ${steps[d.status]}`, d.status === "QC Rejected" ? "red" : "blue");
		frm.toggle_display(["pourings", "total_poured", "leftover_kg"], d.qc_status === "Approved" || d.docstatus === 1);
		frm.toggle_display("section_break_4", d.qc_status === "Approved" || d.docstatus === 1);
		frm.toggle_display(["section_break_5", "section_break_6"], d.docstatus === 1);

		if (d.docstatus === 0 && !frm.is_new()) {
			frm.add_custom_button(__("Approve"), () => qc(frm, "Approve"), __("Heat QC"));
			frm.add_custom_button(__("Reject"), () => qc(frm, "Reject"), __("Heat QC"));
			if (d.qc_status === "Approved") {
				frm.add_custom_button(__("Get Work Orders Waiting to Pour"), () => get_work_orders(frm));
			}
		}
		if (d.docstatus === 1) {
			frm.add_custom_button(__("Casting Lots"), () => frappe.set_route("List", "Casting Lot", { heat: d.name }));
			if (d.status !== "Closed") {
				frm.add_custom_button(__("Close Heat"), () =>
					frappe.xcall(HEAT_METHOD + "close_heat", { heat: d.name }).then(() => frm.reload_doc())
				);
			}
		}
	},
});

function qc(frm, decision) {
	const go = () =>
		(frm.is_dirty() ? frm.save() : Promise.resolve()).then(() =>
			frappe.xcall(HEAT_METHOD + "set_heat_qc", { heat: frm.doc.name, decision }).then(() => frm.reload_doc())
		);
	if (decision === "Reject") {
		frappe.prompt({ fieldname: "remarks", fieldtype: "Small Text", label: __("Reason") }, (v) =>
			(frm.is_dirty() ? frm.save() : Promise.resolve()).then(() =>
				frappe.xcall(HEAT_METHOD + "set_heat_qc", { heat: frm.doc.name, decision, remarks: v.remarks }).then(() => frm.reload_doc())
			)
		);
	} else go();
}

function get_work_orders(frm) {
	frappe.xcall(HEAT_METHOD + "open_work_orders", { material: frm.doc.material }).then((rows) => {
		if (!rows.length) {
			frappe.msgprint(__("No Work Order has approved moulds waiting. Make a Moulding Entry first."));
			return;
		}
		const have = new Set((frm.doc.pourings || []).map((r) => r.work_order));
		rows.filter((r) => !have.has(r.name)).forEach((r) => {
			frm.add_child("pourings", { work_order: r.name, item_code: r.production_item, customer: r.foundry_customer, moulds_available: r.waiting, moulds_poured: r.waiting, pour_ok: 1 });
		});
		frm.refresh_field("pourings");
		frappe.show_alert({ message: __("Check the moulds poured on each row, then save"), indicator: "blue" });
	});
}
