// Copyright (c) 2026, EDCONS (MKS) Castings and contributors

frappe.query_reports["Rejection Analysis"] = {
	filters: [
		{ fieldname: "group_by", label: __("Group by"), fieldtype: "Select", options: "Defect\nStage\nWorker\nCasting\nHeat", default: "Defect", reqd: 1 },
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -1) },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today() },
		{ fieldname: "stage", label: __("Stage"), fieldtype: "Select", options: "\nMoulding\nShakeout\nShot Blasting\nGrinding\nWelding\nHeat Treatment\nPainting\nFinal QC" },
		{ fieldname: "show_zero", label: __("Show rows with no rejection"), fieldtype: "Check" },
	],
};
