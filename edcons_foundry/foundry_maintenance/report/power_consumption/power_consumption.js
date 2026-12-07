// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.query_reports["Power Consumption"] = {
	filters: [
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -29), reqd: 1 },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "meter", label: __("Meter"), fieldtype: "Select", options: "\nMain VCB Incoming\nFurnace VCB" },
		{ fieldname: "furnace", label: __("Furnace"), fieldtype: "Link", options: "Foundry Furnace" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "vs_target" && data.vs_target > 0) return `<span class="foundry-bad">+${value}</span>`;
		return value;
	},
};
