// Copyright (c) 2026, EDCONS (MKS) Castings and contributors

frappe.query_reports["Labour Register"] = {
	filters: [
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -6), reqd: 1 },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "status", label: __("Show"), fieldtype: "Select", options: "\nUnpaid\nPaid\nNot Verified" },
		{ fieldname: "worker_type", label: __("Worker Type"), fieldtype: "Select", options: "\nContractor\nEmployee" },
		{ fieldname: "contractor", label: __("Contractor"), fieldtype: "Link", options: "Supplier" },
		{ fieldname: "employee", label: __("Employee"), fieldtype: "Link", options: "Employee" },
	],
	onload(report) {
		report.page.add_inner_button(__("Create Payments"), () => {
			const f = report.get_values();
			frappe.confirm(
				__("Make payment drafts for all verified, unpaid labour from {0} to {1}? Contractors get a Purchase Invoice, employees an Additional Salary.", [
					frappe.datetime.str_to_user(f.from_date), frappe.datetime.str_to_user(f.to_date),
				]),
				() =>
					frappe.call({
						method: "edcons_foundry.events.labour.create_labour_payments",
						args: { from_date: f.from_date, to_date: f.to_date },
						freeze: true,
						callback(r) {
							const made = (r.message && r.message.created) || [];
							if (made.length) {
								frappe.msgprint(
									made.map((c) => `${c.worker}: <a href="/app/${frappe.router.slug(c.doctype)}/${c.name}">${c.doctype} ${c.name}</a> – ${format_currency(c.amount)}`).join("<br>"),
									__("Payment drafts created")
								);
							}
							report.refresh();
						},
					})
			);
		}).addClass("btn-primary");
	},
};
