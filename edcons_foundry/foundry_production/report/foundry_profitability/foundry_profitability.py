# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt

GROUPS = {
	"Customer": ("l.customer", "Link", "Customer"),
	"Sales Order": ("l.sales_order", "Link", "Sales Order"),
	"Marking": ("l.marking", "Data", None),
	"Casting": ("l.item_code", "Link", "Item"),
	"Heat": ("l.heat", "Link", "Foundry Heat"),
	"Work Order": ("l.work_order", "Link", "Work Order"),
}


def execute(filters=None):
	"""Profit on what was dispatched: Delivery Note value minus the lot cost (metal + labour) of those
	castings, plus pattern charges recovered in Sales Invoices for the same customer / order."""
	f = frappe._dict(filters or {})
	group = f.get("group_by") or "Customer"
	expr, ftype, options = GROUPS[group]
	cond, values = ["d.docstatus = 1", "d.is_return = 0", "ifnull(i.casting_lot, '') != ''"], {}
	if f.get("from_date"):
		cond.append("d.posting_date >= %(from_date)s")
		values["from_date"] = f.from_date
	if f.get("to_date"):
		cond.append("d.posting_date <= %(to_date)s")
		values["to_date"] = f.to_date
	if f.get("customer"):
		cond.append("d.customer = %(customer)s")
		values["customer"] = f.customer
	rows = frappe.db.sql(
		f"""select {expr} grp, sum(i.qty) qty, sum(i.qty * l.book_weight) kg, sum(i.base_net_amount) revenue,
			sum(i.qty * l.cost_per_piece * (l.metal_cost / nullif(l.total_cost, 0))) metal_cost,
			sum(i.qty * l.cost_per_piece * (l.labour_cost / nullif(l.total_cost, 0))) labour_cost,
			sum(i.qty * l.cost_per_piece) total_cost
		from `tabDelivery Note Item` i
		join `tabDelivery Note` d on d.name = i.parent
		join `tabCasting Lot` l on l.name = i.casting_lot
		where {" and ".join(cond)}
		group by grp order by revenue desc""",
		values,
		as_dict=True,
	)
	pattern = {}
	if group in ("Customer", "Sales Order"):
		pcond = ["si.docstatus = 1", "ifnull(sii.foundry_pattern, '') != ''"]
		if f.get("from_date"):
			pcond.append("si.posting_date >= %(from_date)s")
		if f.get("to_date"):
			pcond.append("si.posting_date <= %(to_date)s")
		if f.get("customer"):
			pcond.append("si.customer = %(customer)s")
		key = "si.customer" if group == "Customer" else "sii.sales_order"
		for p in frappe.db.sql(
			f"""select {key} grp, sum(sii.base_net_amount) amt from `tabSales Invoice Item` sii
			join `tabSales Invoice` si on si.name = sii.parent where {" and ".join(pcond)} group by grp""",
			values,
			as_dict=True,
		):
			pattern[p.grp] = flt(p.amt)
	data = []
	for r in rows:
		r.pattern_income = pattern.get(r.grp, 0)
		r.profit = flt(r.revenue) + flt(r.pattern_income) - flt(r.total_cost)
		r.margin = flt(r.profit / (flt(r.revenue) + flt(r.pattern_income)) * 100, 1) if (flt(r.revenue) + flt(r.pattern_income)) else 0
		r.profit_per_kg = flt(r.profit / r.kg, 2) if flt(r.kg) else 0
		data.append(r)
	columns = [
		{"fieldname": "grp", "label": _(group), "fieldtype": ftype, "options": options, "width": 170},
		{"fieldname": "qty", "label": _("Castings Dispatched"), "fieldtype": "Float", "precision": 0, "width": 110},
		{"fieldname": "kg", "label": _("Weight kg"), "fieldtype": "Float", "precision": 0, "width": 100},
		{"fieldname": "revenue", "label": _("Sales Value"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "pattern_income", "label": _("Pattern Charges"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "metal_cost", "label": _("Metal Cost"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "labour_cost", "label": _("Labour Cost"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "total_cost", "label": _("Total Cost"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "profit", "label": _("Profit"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "margin", "label": _("Margin %"), "fieldtype": "Percent", "width": 85},
		{"fieldname": "profit_per_kg", "label": _("Profit / kg"), "fieldtype": "Currency", "width": 90},
	]
	chart = None
	if data:
		top = data[:12]
		chart = {
			"data": {
				"labels": [str(d.grp or "-") for d in top],
				"datasets": [
					{"name": _("Sales Value"), "values": [flt(d.revenue) + flt(d.pattern_income) for d in top]},
					{"name": _("Total Cost"), "values": [flt(d.total_cost) for d in top]},
				],
			},
			"type": "bar",
		}
	return columns, data, _("Cost = metal (liquid metal less return credit) + shop-floor labour of the lots dispatched."), chart
