# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import cint, flt


def execute(filters=None):
	f = frappe._dict(filters or {})
	cond, values = ["1=1"], {}
	for key, col in (("from_date", "l.posting_date >= %(from_date)s"), ("to_date", "l.posting_date <= %(to_date)s"),
			("customer", "l.customer = %(customer)s"), ("item_code", "l.item_code = %(item_code)s"),
			("heat", "l.heat = %(heat)s"), ("sales_order", "l.sales_order = %(sales_order)s"), ("status", "l.status = %(status)s")):
		if f.get(key):
			cond.append(col)
			values[key] = f.get(key)
	if f.get("open_only"):
		cond.append("l.status not in ('Dispatched')")
	lots = frappe.db.sql(
		f"""select l.name, l.status, l.next_step, l.posting_date, l.heat, l.work_order, l.sales_order, l.customer,
			l.item_code, l.marking, l.castings_expected, l.approved_qty, l.final_rejected, l.packed_qty,
			l.dispatched_qty, l.balance_qty, l.cost_per_piece, l.book_weight
		from `tabCasting Lot` l where {" and ".join(cond)} order by l.posting_date desc, l.name desc""",
		values,
		as_dict=True,
	)
	steps = {}
	if lots:
		for o in frappe.db.sql(
			"""select parent, operation, status, qty_out, rejected_qty from `tabLot Operation`
			where parenttype = 'Casting Lot' and parent in %(lots)s order by parent, idx""",
			{"lots": tuple(l.name for l in lots)},
			as_dict=True,
		):
			steps.setdefault(o.parent, []).append(o)
	data = []
	for l in lots:
		ops = steps.get(l.name, [])
		shake = next((o for o in ops if o.operation == "Shakeout" and o.status == "Approved"), None)
		done = [o for o in ops if o.status == "Approved"]
		l.good_shakeout = cint(shake.qty_out) if shake else None
		l.at_step = done[-1].operation if done else ""
		l.current_qty = cint(done[-1].qty_out) if done else cint(l.castings_expected)
		l.rejected = sum(cint(o.rejected_qty) for o in done) + cint(l.final_rejected)
		l.reject_pct = flt(l.rejected / l.castings_expected * 100, 1) if l.castings_expected else 0
		data.append(l)
	columns = [
		{"fieldname": "name", "label": _("Lot"), "fieldtype": "Link", "options": "Casting Lot", "width": 150},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 95},
		{"fieldname": "posting_date", "label": _("Poured"), "fieldtype": "Date", "width": 90},
		{"fieldname": "customer", "label": _("Customer"), "fieldtype": "Link", "options": "Customer", "width": 130},
		{"fieldname": "item_code", "label": _("Casting"), "fieldtype": "Link", "options": "Item", "width": 130},
		{"fieldname": "marking", "label": _("Marking"), "fieldtype": "Data", "width": 70},
		{"fieldname": "castings_expected", "label": _("Poured Pcs"), "fieldtype": "Int", "width": 80},
		{"fieldname": "good_shakeout", "label": _("Good at Shakeout"), "fieldtype": "Int", "width": 90},
		{"fieldname": "at_step", "label": _("Last Step Done"), "fieldtype": "Data", "width": 110},
		{"fieldname": "current_qty", "label": _("Qty Now"), "fieldtype": "Int", "width": 70},
		{"fieldname": "approved_qty", "label": _("Approved"), "fieldtype": "Int", "width": 75},
		{"fieldname": "rejected", "label": _("Rejected"), "fieldtype": "Int", "width": 75},
		{"fieldname": "reject_pct", "label": _("Reject %"), "fieldtype": "Percent", "width": 75},
		{"fieldname": "dispatched_qty", "label": _("Dispatched"), "fieldtype": "Int", "width": 80},
		{"fieldname": "balance_qty", "label": _("Ready to Dispatch"), "fieldtype": "Int", "width": 90},
		{"fieldname": "cost_per_piece", "label": _("Cost / Pc"), "fieldtype": "Currency", "width": 90},
		{"fieldname": "heat", "label": _("Heat"), "fieldtype": "Link", "options": "Foundry Heat", "width": 120},
		{"fieldname": "work_order", "label": _("Work Order"), "fieldtype": "Link", "options": "Work Order", "width": 130},
		{"fieldname": "sales_order", "label": _("Sales Order"), "fieldtype": "Link", "options": "Sales Order", "width": 130},
		{"fieldname": "next_step", "label": _("Next Step"), "fieldtype": "Data", "width": 300},
	]
	return columns, data
