// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.query_reports["Order Position"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company") },
		{ fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer" },
		{ fieldname: "item_code", label: __("Item"), fieldtype: "Link", options: "Item" },
		{ fieldname: "status", label: __("Status"), fieldtype: "Select", options: ["", __("Overdue"), __("At risk"), __("On track"), __("Ready")].join("\n") },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "status") {
			const c = { [__("Overdue")]: "red", [__("At risk")]: "orange", [__("Ready")]: "green" }[data.status] || "blue";
			return `<span class="indicator-pill ${c}">${frappe.utils.escape_html(data.status)}</span>`;
		}
		return value;
	},
};
