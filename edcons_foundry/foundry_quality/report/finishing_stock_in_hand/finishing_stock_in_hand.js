// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.query_reports["Finishing Stock in Hand"] = {
	filters: [
		{ fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer" },
		{ fieldname: "item_code", label: __("Item"), fieldtype: "Link", options: "Item" },
		{ fieldname: "item_group", label: __("Item Group"), fieldtype: "Link", options: "Item Group" },
	],
	tree: true,
	name_field: "label",
	parent_field: "parent_label",
	initial_depth: 1,
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && data.indent === 0) return `<b>${value}</b>`;
		if (data && column.fieldname === "label" && data.item_code) {
			return `<a href="/app/item/${encodeURIComponent(data.item_code)}">${frappe.utils.escape_html(data.item_code)}</a>`;
		}
		return value;
	},
};
