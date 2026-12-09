// Copyright (c) 2026, EDCONS (MKS) Castings and contributors

frappe.query_reports["Foundry Profitability"] = {
	filters: [
		{ fieldname: "group_by", label: __("Profit by"), fieldtype: "Select", options: "Customer\nSales Order\nMarking\nCasting\nHeat\nWork Order", default: "Customer", reqd: 1 },
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.month_start() },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today() },
		{ fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "profit" && data && data.profit < 0) value = `<span style="color:var(--red-600)">${value}</span>`;
		return value;
	},
};
