# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt
"""PR 8: every open order line, with stock allocated to the earliest due orders first."""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from edcons_foundry.utils.foundry import get_settings


def execute(filters=None):
	f = frappe._dict(filters or {})
	s = get_settings()
	columns = [
		{"label": _("Customer"), "fieldname": "customer", "fieldtype": "Link", "options": "Customer", "width": 150},
		{"label": _("Sales Order"), "fieldname": "sales_order", "fieldtype": "Link", "options": "Sales Order", "width": 140},
		{"label": _("PO No."), "fieldname": "po_no", "fieldtype": "Data", "width": 110},
		{"label": _("Item"), "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 220},
		{"label": _("Ordered"), "fieldname": "ordered", "fieldtype": "Float", "precision": 0, "width": 80},
		{"label": _("Dispatched"), "fieldname": "delivered", "fieldtype": "Float", "precision": 0, "width": 90},
		{"label": _("Balance"), "fieldname": "balance", "fieldtype": "Float", "precision": 0, "width": 80},
		{"label": _("In FG Stock"), "fieldname": "fg", "fieldtype": "Float", "precision": 0, "width": 90},
		{"label": _("In Process"), "fieldname": "wip", "fieldtype": "Float", "precision": 0, "width": 90},
		{"label": _("To Cast"), "fieldname": "to_cast", "fieldtype": "Float", "precision": 0, "width": 80},
		{"label": _("Balance (MT)"), "fieldname": "balance_mt", "fieldtype": "Float", "precision": 2, "width": 95},
		{"label": _("Balance Value"), "fieldname": "balance_value", "fieldtype": "Currency", "width": 120},
		{"label": _("Due"), "fieldname": "delivery_date", "fieldtype": "Date", "width": 95},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 100},
	]
	cond = ["o.docstatus = 1", "o.status not in ('Closed', 'Completed', 'On Hold')", "i.qty > i.delivered_qty"]
	for k, col in (("customer", "o.customer"), ("item_code", "i.item_code"), ("company", "o.company")):
		if f.get(k):
			cond.append(f"{col} = %({k})s")
	lines = frappe.db.sql(
		f"""select o.customer, o.name sales_order, o.po_no, i.item_code, i.qty * i.conversion_factor ordered,
			i.delivered_qty * i.conversion_factor delivered, i.base_net_rate / ifnull(nullif(i.conversion_factor, 0), 1) rate,
			ifnull(i.delivery_date, o.delivery_date) delivery_date, ifnull(it.book_weight, 0) bw
		from `tabSales Order Item` i join `tabSales Order` o on o.name = i.parent join `tabItem` it on it.name = i.item_code
		where {' and '.join(cond)} order by delivery_date, o.name, i.idx""",
		f,
		as_dict=True,
	)
	items = {l.item_code for l in lines}
	stock = {}
	for it in items:
		stock[it] = {
			"fg": max(_bal(it, s.fg_warehouse), 0),
			"wip": max(_bal(it, s.wip_cast_warehouse), 0) + max(_bal(it, s.wip_uf_warehouse), 0),
		}
	today = getdate(nowdate())
	data = []
	for l in lines:
		bal = flt(l.ordered) - flt(l.delivered)
		st = stock[l.item_code]
		fg = min(bal, st["fg"])
		st["fg"] -= fg
		wip = min(bal - fg, st["wip"])
		st["wip"] -= wip
		to_cast = bal - fg - wip
		due = getdate(l.delivery_date) if l.delivery_date else None
		if due and due < today:
			status = _("Overdue")
		elif due and due <= add_days(today, 14) and to_cast > 0:
			status = _("At risk")
		elif to_cast <= 0 and fg >= bal:
			status = _("Ready")
		else:
			status = _("On track")
		if f.status and f.status != status:
			continue
		data.append(
			dict(
				l,
				balance=bal,
				fg=fg,
				wip=wip,
				to_cast=to_cast,
				balance_mt=bal * flt(l.bw) / 1000,
				balance_value=bal * flt(l.rate),
				status=status,
			)
		)
	by_c = {}
	for d in data:
		c = by_c.setdefault(d["customer"], [0, 0, 0, 0])
		c[0] += flt(d["delivered"])
		c[1] += d["fg"]
		c[2] += d["wip"]
		c[3] += d["to_cast"]
	top = sorted(by_c, key=lambda k: -(by_c[k][1] + by_c[k][2] + by_c[k][3]))[:10]
	chart = {
		"data": {
			"labels": top,
			"datasets": [
				{"name": _("Dispatched"), "values": [by_c[c][0] for c in top]},
				{"name": _("In FG stock"), "values": [by_c[c][1] for c in top]},
				{"name": _("In process"), "values": [by_c[c][2] for c in top]},
				{"name": _("To cast"), "values": [by_c[c][3] for c in top]},
			],
		},
		"type": "bar",
		"barOptions": {"stacked": 1},
		"colors": ["#34d399", "#4da3ff", "#fbbf24", "#9aa4ae"],
		"height": 260,
	}
	summary = [
		{"label": _("Open lines"), "value": len(data), "datatype": "Int"},
		{"label": _("Balance (MT)"), "value": round(sum(d["balance_mt"] for d in data), 2), "datatype": "Float"},
		{"label": _("Balance value"), "value": sum(d["balance_value"] for d in data), "datatype": "Currency"},
		{"label": _("Overdue lines"), "value": len([d for d in data if d["status"] == _("Overdue")]), "datatype": "Int", "indicator": "Red"},
		{"label": _("At risk"), "value": len([d for d in data if d["status"] == _("At risk")]), "datatype": "Int", "indicator": "Orange"},
	]
	return columns, data, None, chart, summary


def _bal(item, warehouse):
	if not warehouse:
		return 0
	return flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": warehouse}, "actual_qty"))
