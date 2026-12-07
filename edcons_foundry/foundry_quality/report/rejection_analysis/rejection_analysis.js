// Copyright (c) 2026, EDCONS (MKS) Castings and contributors
// For license information, please see license.txt

frappe.query_reports["Rejection Analysis"] = {
	filters: [
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -29), reqd: 1 },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "group_by", label: __("Group By"), fieldtype: "Select", options: "Defect\nMoulder\nItem\nStage\nHeat", default: "Defect" },
		{ fieldname: "then_by", label: __("Then By"), fieldtype: "Select", options: "Moulder\nDefect\nItem\nStage\nHeat", default: "Moulder" },
		{ fieldname: "stage", label: __("Stage"), fieldtype: "Select", options: "\nKnockout\nShot Blast\nFirst Line Inspection\nFinishing\nCustomer Return\nOther" },
		{ fieldname: "defect", label: __("Defect"), fieldtype: "Link", options: "Casting Defect" },
		{ fieldname: "moulder", label: __("Moulder"), fieldtype: "Link", options: "Foundry Moulder" },
		{ fieldname: "item_code", label: __("Item"), fieldtype: "Link", options: "Item" },
		{ fieldname: "heat", label: __("Heat"), fieldtype: "Link", options: "Foundry Heat" },
	],
	tree: true,
	name_field: "label",
	parent_field: "parent_label",
	initial_depth: 0,
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		if (column.fieldname === "label" && data.indent === 0 && data.field) {
			// clicking a top-level group filters the report down to it
			const field = { defect: "defect", moulder: "moulder", item_code: "item_code", stage: "stage", heat: "heat" }[data.field];
			return `<a href="#" onclick="frappe.query_report.set_filter_value('${field}', ${frappe.utils.escape_html(JSON.stringify(data.key))}); return false;"><b>${value}</b></a>`;
		}
		if (data.bold || data.indent === 0) return `<b>${value}</b>`;
		return value;
	},
};
