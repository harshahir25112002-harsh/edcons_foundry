# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt
"""PR 21: castings in every stage of the shop, by customer and item, with value."""

import frappe
from frappe import _
from frappe.utils import flt

from edcons_foundry.utils.foundry import get_settings


def execute(filters=None):
	f = frappe._dict(filters or {})
	s = get_settings()
	whs = {"cast": s.wip_cast_warehouse, "uf": s.wip_uf_warehouse, "fg": s.fg_warehouse}
	columns = [
		{"label": _("Customer / Item"), "fieldname": "label", "fieldtype": "Data", "width": 280},
		{"label": _("Item"), "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "hidden": 1},
		{"label": _("Book Wt (kg)"), "fieldname": "bw", "fieldtype": "Float", "precision": 1, "width": 95},
		{"label": _("Rough Cast (pcs)"), "fieldname": "cast", "fieldtype": "Float", "precision": 0, "width": 115},
		{"label": _("Unfinished (pcs)"), "fieldname": "uf", "fieldtype": "Float", "precision": 0, "width": 115},
		{"label": _("Finished (pcs)"), "fieldname": "fg", "fieldtype": "Float", "precision": 0, "width": 105},
		{"label": _("Total (pcs)"), "fieldname": "total", "fieldtype": "Float", "precision": 0, "width": 90},
		{"label": _("Total (kg)"), "fieldname": "kg", "fieldtype": "Float", "precision": 0, "width": 95},
		{"label": _("Value"), "fieldname": "value", "fieldtype": "Currency", "width": 120},
		{"label": _("Open Orders (pcs)"), "fieldname": "ordered", "fieldtype": "Float", "precision": 0, "width": 125},
	]
	wh_list = [w for w in whs.values() if w]
	if not wh_list:
		return columns, [], _("Set the warehouses in Foundry Settings")
	cond = "b.warehouse in %(whs)s and b.actual_qty != 0"
	if f.item_code:
		cond += " and b.item_code = %(item_code)s"
	if f.item_group:
		cond += " and it.item_group = %(item_group)s"
	bins = frappe.db.sql(
		f"""select b.item_code, b.warehouse, b.actual_qty, b.stock_value, ifnull(it.book_weight, 0) bw
		from `tabBin` b join `tabItem` it on it.name = b.item_code where {cond}""",
		dict(f, whs=tuple(wh_list)),
		as_dict=True,
	)
	items = {}
	for b in bins:
		r = items.setdefault(b.item_code, {"item_code": b.item_code, "bw": b.bw, "cast": 0, "uf": 0, "fg": 0, "value": 0})
		for key, wh in whs.items():
			if b.warehouse == wh:
				r[key] += flt(b.actual_qty)
		r["value"] += flt(b.stock_value)
	# customer = who the casting is made for: open sales orders first, else last production line
	cust = {}
	ordered = {}
	if items:
		for r in frappe.db.sql(
			"""select i.item_code, o.customer, sum((i.qty - i.delivered_qty) * i.conversion_factor) bal
			from `tabSales Order Item` i join `tabSales Order` o on o.name = i.parent
			where o.docstatus = 1 and o.status not in ('Closed','Completed') and i.qty > i.delivered_qty and i.item_code in %s group by i.item_code, o.customer
			order by bal desc""",
			(tuple(items),),
			as_dict=True,
		):
			cust.setdefault(r.item_code, r.customer)
			ordered[r.item_code] = ordered.get(r.item_code, 0) + flt(r.bal)
		for r in frappe.db.sql(
			"""select l.item_code, l.customer from `tabFoundry Production Line` l join `tabFoundry Production Report` p on p.name = l.parent
			where p.docstatus = 1 and l.item_code in %s and ifnull(l.customer, '') != '' order by l.creation desc""",
			(tuple(items),),
			as_dict=True,
		):
			cust.setdefault(r.item_code, r.customer)
	groups = {}
	for code, r in items.items():
		c = cust.get(code) or _("No customer")
		if f.customer and c != f.customer:
			continue
		r["total"] = r["cast"] + r["uf"] + r["fg"]
		r["kg"] = r["total"] * flt(r["bw"])
		r["ordered"] = ordered.get(code, 0)
		groups.setdefault(c, []).append(r)
	data = []
	for c in sorted(groups, key=lambda k: -sum(x["value"] for x in groups[k])):
		rows = sorted(groups[c], key=lambda x: -x["value"])
		head = {"label": c, "indent": 0}
		for k in ("cast", "uf", "fg", "total", "kg", "value", "ordered"):
			head[k] = sum(flt(x[k]) for x in rows)
		data.append(head)
		for r in rows:
			data.append(dict(r, label=r["item_code"], indent=1, parent_label=c))
	tot = {k: sum(flt(d.get(k)) for d in data if d.get("indent") == 0) for k in ("cast", "uf", "fg", "kg", "value")}
	summary = [
		{"label": _("Rough cast"), "value": tot["cast"], "datatype": "Float"},
		{"label": _("Unfinished"), "value": tot["uf"], "datatype": "Float"},
		{"label": _("Finished"), "value": tot["fg"], "datatype": "Float", "indicator": "Green"},
		{"label": _("Total weight (MT)"), "value": round(tot["kg"] / 1000, 2), "datatype": "Float"},
		{"label": _("Stock value"), "value": tot["value"], "datatype": "Currency"},
	]
	return columns, data, None, None, summary
