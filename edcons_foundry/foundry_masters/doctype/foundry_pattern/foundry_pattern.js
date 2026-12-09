// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.ui.form.on("Foundry Pattern", {
	setup(frm) {
		frm.set_query("item_code", () => ({ filters: { is_casting: 1 } }));
	},
	refresh(frm) {
		if (["To Make", "To Buy"].includes(frm.doc.status)) {
			frm.set_intro(__("This pattern was requested by Sales Order {0}. When it is ready, set Status = Available: it is then reserved for that order and moulding can start.", [frm.doc.requested_by_order || ""]), "orange");
		}
	},
});
