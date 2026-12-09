// EDCONS Foundry: castings are picked from QC-approved lots (this order's first, oldest first) when the
// Delivery Note is saved. The lot shows on each line.
frappe.ui.form.on("Delivery Note", {
	refresh(frm) {
		if (frm.doc.docstatus === 0 && !frm.doc.is_return) {
			frm.set_intro(__("Save: castings are taken from QC-approved Casting Lots for you (the lot shows on each line)."), "blue");
			frm.add_custom_button(__("Lots Ready to Dispatch"), () => show_ready_lots(frm), __("Foundry"));
		}
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(
				__("Casting Lots"),
				() => frappe.set_route("List", "Casting Lot", { name: ["in", [...new Set((frm.doc.items || []).map((d) => d.casting_lot).filter(Boolean))]] }),
				__("Foundry")
			);
		}
	},
});

function show_ready_lots(frm) {
	frappe.call({
		method: "edcons_foundry.foundry_production.doctype.casting_lot.casting_lot.lots_for_dispatch",
		args: { customer: frm.doc.customer },
		callback(r) {
			const rows = r.message || [];
			if (!rows.length) {
				frappe.msgprint(__("No approved lots are waiting for dispatch for this customer."));
				return;
			}
			const html = rows
				.map(
					(l) =>
						`<tr><td><a href="/app/casting-lot/${l.name}">${l.name}</a></td><td>${l.item_code}</td><td>${l.marking || ""}</td><td>${l.sales_order || ""}</td><td class="text-right">${l.balance_qty}</td></tr>`
				)
				.join("");
			frappe.msgprint({
				title: __("Lots Ready to Dispatch"),
				message: `<table class="table table-bordered table-sm"><tr><th>${__("Lot")}</th><th>${__("Casting")}</th><th>${__("Marking")}</th><th>${__("Sales Order")}</th><th class="text-right">${__("Ready")}</th></tr>${html}</table>`,
				wide: true,
			});
		},
	});
}
