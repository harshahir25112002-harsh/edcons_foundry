// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.query_reports["Daily Melt and Cost"] = {
	filters: [
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -29), reqd: 1 },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "furnace", label: __("Furnace"), fieldtype: "Link", options: "Foundry Furnace" },
		{ fieldname: "grade", label: __("Grade"), fieldtype: "Link", options: "Metal Grade" },
		{ fieldname: "shift", label: __("Shift"), fieldtype: "Select", options: "\nDay\nNight" },
	],
	tree: true,
	name_field: "label",
	parent_field: "parent_label",
	initial_depth: 0,
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		if (column.fieldname === "label" && data.heat) {
			return `<a href="/app/foundry-heat/${encodeURIComponent(data.heat)}">${frappe.utils.escape_html(data.heat)}</a>`;
		}
		if (column.fieldname === "yield_pct" && data.far && (data.yield_pct > 100 || data.yield_pct < 60)) {
			return `<span class="foundry-bad" title="${__("Check the weights: yield outside 60–100 %")}">${value}</span>`;
		}
		if (column.fieldname === "rejection_pct" && data.rejection_pct > 8) return `<span class="foundry-bad">${value}</span>`;
		if (column.fieldname === "chemistry" && data.chemistry && data.chemistry !== __("OK")) return `<span class="foundry-bad">${value}</span>`;
		if (data.bold) return `<b>${value}</b>`;
		return value;
	},
};
