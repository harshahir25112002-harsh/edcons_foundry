// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.query_reports["Moulder Production"] = {
	filters: [
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.month_start(), reqd: 1 },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "moulder", label: __("Moulder"), fieldtype: "Link", options: "Foundry Moulder" },
	],
	tree: true,
	name_field: "label",
	parent_field: "parent_label",
	initial_depth: 0,
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "rej_pct" && data.rej_pct > 8) return `<span class="foundry-bad">${value}</span>`;
		if (data && data.indent === 0) return `<b>${value}</b>`;
		return value;
	},
};
