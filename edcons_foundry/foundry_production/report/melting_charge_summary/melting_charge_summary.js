// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.query_reports["Melting Charge Summary"] = {
	filters: [
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.month_start(), -11) },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today() },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "check" && data.check) return `<span class="foundry-bad">${value}</span>`;
		if (data && column.fieldname === "yield_pct" && data.yield_pct > 100) return `<span class="foundry-bad">${value}</span>`;
		if (data && data.bold) return `<b>${value}</b>`;
		return value;
	},
};
