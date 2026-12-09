// Copyright (c) 2026, EDCONS (MKS) Castings and contributors

frappe.query_reports["Lot Tracker"] = {
	filters: [
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -1) },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today() },
		{ fieldname: "status", label: __("Status"), fieldtype: "Select", options: "\nPoured\nShaken Out\nIn Finishing\nFinal QC\nApproved\nBlocked\nPacked\nDispatched" },
		{ fieldname: "open_only", label: __("Not yet dispatched"), fieldtype: "Check", default: 1 },
		{ fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer" },
		{ fieldname: "item_code", label: __("Casting"), fieldtype: "Link", options: "Item" },
		{ fieldname: "sales_order", label: __("Sales Order"), fieldtype: "Link", options: "Sales Order" },
		{ fieldname: "heat", label: __("Heat"), fieldtype: "Link", options: "Foundry Heat" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "status" && data) {
			const c = { Blocked: "red", Approved: "green", Packed: "blue", Dispatched: "grey", "Final QC": "orange" }[data.status] || "blue";
			value = `<span class="indicator-pill ${c}">${value}</span>`;
		}
		return value;
	},
};
