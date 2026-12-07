// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.query_reports["PM Plan vs Performed"] = {
	filters: [
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.year_start(), reqd: 1 },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "machine", label: __("Machine"), fieldtype: "Link", options: "Asset" },
		{ fieldname: "status", label: __("Status"), fieldtype: "Select", options: ["", __("Overdue"), __("Due soon"), __("OK")].join("\n") },
	],
	tree: true,
	name_field: "label",
	parent_field: "parent_label",
	initial_depth: 0,
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		if (column.fieldname === "status") {
			const bad = data.status && data.status !== __("OK");
			return `<span class="indicator-pill ${bad ? (data.status === __("Due soon") ? "orange" : "red") : "green"}">${frappe.utils.escape_html(data.status || "")}</span>`;
		}
		if (column.fieldname === "compliance" && data.compliance < 90) return `<span class="foundry-bad">${value}</span>`;
		if (data.indent === 0) return `<b>${value}</b>`;
		return value;
	},
};
