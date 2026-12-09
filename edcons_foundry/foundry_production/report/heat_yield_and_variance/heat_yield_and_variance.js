// Copyright (c) 2026, EDCONS (MKS) Castings and contributors

frappe.query_reports["Heat Yield and Variance"] = {
	filters: [
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -1) },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today() },
		{ fieldname: "material", label: __("Material"), fieldtype: "Select", options: "\nDI\nCI" },
		{ fieldname: "furnace", label: __("Furnace"), fieldtype: "Link", options: "Workstation", get_query: () => ({ filters: { is_furnace: 1 } }) },
		{ fieldname: "grade", label: __("Grade"), fieldtype: "Link", options: "Metal Grade" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "variance_pct" && data && data.variance_pct) {
			value = `<span style="color:${data.variance_pct < 0 ? "var(--red-600)" : "var(--green-600)"}">${value}</span>`;
		}
		return value;
	},
};
