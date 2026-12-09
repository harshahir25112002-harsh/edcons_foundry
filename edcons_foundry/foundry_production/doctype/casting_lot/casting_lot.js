// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

const LOT_METHOD = "edcons_foundry.foundry_production.doctype.casting_lot.casting_lot.";
const LOT_COLOURS = {
	Poured: "orange",
	"Shaken Out": "orange",
	"In Finishing": "blue",
	"Final QC": "purple",
	Approved: "green",
	Packed: "green",
	Dispatched: "gray",
	Blocked: "red",
};

frappe.ui.form.on("Casting Lot", {
	refresh(frm) {
		if (frm.is_new()) return;
		const d = frm.doc;
		frm.set_intro(
			`<b>${__("Next step")}:</b> ${frappe.utils.escape_html(d.next_step || "")}`,
			LOT_COLOURS[d.status] || "blue"
		);
		lock_approved_rows(frm);

		const pending = (d.operations || []).find((r) => r.status !== "Approved");
		if (pending && d.status !== "Blocked") {
			frm.add_custom_button(__("Approve Step: {0}", [__(pending.operation)]), () =>
				run(frm, "approve_step", __("Approve {0} of {1} castings ({2} rejected)?", [pending.operation, pending.qty_in, pending.rejected_qty || 0]))
			).addClass("btn-primary");
		}
		if (d.status === "Final QC") {
			frm.add_custom_button(__("Final Approve"), () =>
				run(frm, "final_approve", __("Approve {0} castings into the Finished Goods Store?", [d.approved_qty || d.final_qty]))
			).addClass("btn-primary");
		}
		if (d.status === "Blocked") {
			frm.add_custom_button(__("Re-test (after NCR is resolved)"), () => run(frm, "retest_load"));
			if (d.ncr) frm.add_custom_button(__("Open NCR"), () => frappe.set_route("Form", "Non Conformance", d.ncr));
		}
		// bin tag at shakeout, packing labels (one per package) after approval
		frm.add_custom_button(__("Bin Tag / QR Labels"), () => print_format(frm, "Casting Lot Label"), __("Print"));
		if (d.final_approved_on) {
			frm.add_custom_button(__("Test Certificate"), () => print_format(frm, "Casting Lot Certificate"), __("Print"));
		}
		frm.add_custom_button(__("Undo Last Step"), () => run(frm, "undo_last_step", __("Undo the last approved step and its stock entries?")), __("Actions"));
		frm.add_custom_button(
			__("Verify Labour"),
			() =>
				frappe
					.xcall("edcons_foundry.utils.foundry.verify_labour", { doctype: frm.doctype, name: frm.doc.name })
					.then((n) => {
						frappe.show_alert({ message: __("{0} labour lines verified", [n]), indicator: "green" });
						frm.reload_doc();
					}),
			__("Actions")
		);
		frm.add_custom_button(__("Stock Entries"), () =>
			frappe.set_route("List", "Stock Entry", { foundry_reference_doctype: "Casting Lot", foundry_reference_name: d.name }), __("Actions")
		);
		if (d.heat) frm.add_custom_button(__("Heat {0}", [d.heat]), () => frappe.set_route("Form", "Foundry Heat", d.heat), __("Open"));
		if (d.work_order) frm.add_custom_button(__("Work Order"), () => frappe.set_route("Form", "Work Order", d.work_order), __("Open"));
		if (d.sales_order) frm.add_custom_button(__("Sales Order"), () => frappe.set_route("Form", "Sales Order", d.sales_order), __("Open"));
	},
});

function run(frm, method, confirm_msg) {
	const go = () =>
		(frm.is_dirty() ? frm.save() : Promise.resolve()).then(() =>
			frappe.xcall(LOT_METHOD + method, { lot: frm.doc.name }).then(() => frm.reload_doc())
		);
	if (confirm_msg) frappe.confirm(confirm_msg, go);
	else go();
}

function lock_approved_rows(frm) {
	const locked = ["operation", "rejected_qty", "rework_qty", "defect", "disposition"];
	(frm.doc.operations || []).forEach((row) => {
		locked.forEach((f) => {
			try {
				frm.set_df_property("operations", "read_only", row.status === "Approved" ? 1 : 0, frm.doc.name, f, row.name);
			} catch (e) {
				// older versions: the server still refuses changes to approved steps
			}
		});
	});
	const final_locked = !!frm.doc.final_approved_on;
	["approved_qty", "final_defect", "final_disposition", "applied_load_kn", "visual_ok", "dimension_ok", "marking_ok"].forEach((f) =>
		frm.set_df_property(f, "read_only", final_locked ? 1 : 0)
	);
}

function print_format(frm, format) {
	const url = frappe.urllib.get_full_url(
		`/printview?doctype=${encodeURIComponent(frm.doctype)}&name=${encodeURIComponent(frm.doc.name)}&format=${encodeURIComponent(format)}&no_letterhead=${format === "Casting Lot Label" ? 1 : 0}&trigger_print=1`
	);
	window.open(url);
}
