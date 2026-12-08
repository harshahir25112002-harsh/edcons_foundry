# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt
"""PR 7: production per moulder / contractor, with all-stage rejections and the amount payable."""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from edcons_foundry.utils.foundry import month_start


def execute(filters=None):
	f = frappe._dict(filters or {})
	f.to_date = getdate(f.to_date or nowdate())
	f.from_date = getdate(f.from_date or month_start(f.to_date))
	columns = [
		{"label": _("Moulder / Item"), "fieldname": "label", "fieldtype": "Data", "width": 260},
		{"label": _("Type"), "fieldname": "moulder_type", "fieldtype": "Data", "width": 95},
		{"label": _("Cast (pcs)"), "fieldname": "cast", "fieldtype": "Int", "width": 90},
		{"label": _("Cast (kg)"), "fieldname": "kg", "fieldtype": "Float", "precision": 0, "width": 95},
		{"label": _("Rejected (pcs)"), "fieldname": "rej", "fieldtype": "Int", "width": 105},
		{"label": _("Rejected (kg)"), "fieldname": "rej_kg", "fieldtype": "Float", "precision": 0, "width": 100},
		{"label": _("Rejection %"), "fieldname": "rej_pct", "fieldtype": "Percent", "width": 95},
		{"label": _("Good (pcs)"), "fieldname": "good", "fieldtype": "Int", "width": 90},
		{"label": _("Good (kg)"), "fieldname": "good_kg", "fieldtype": "Float", "precision": 0, "width": 95},
		{"label": _("Rate Basis"), "fieldname": "rate_basis", "fieldtype": "Data", "width": 90},
		{"label": _("Rate"), "fieldname": "rate", "fieldtype": "Currency", "width": 80},
		{"label": _("Amount Payable"), "fieldname": "amount", "fieldtype": "Currency", "width": 120},
	]
	cond = "p.docstatus = 1 and p.posting_date between %(from_date)s and %(to_date)s"
	if f.moulder:
		cond += " and l.moulder = %(moulder)s"
	cast = frappe.db.sql(
		f"""select l.moulder, l.item_code, sum(l.nos) cast, sum(l.weight) kg, max(l.book_weight) bw
		from `tabFoundry Production Line` l join `tabFoundry Production Report` p on p.name = l.parent
		where {cond} group by l.moulder, l.item_code""",
		f,
		as_dict=True,
	)
	rej_cond = "docstatus = 1 and posting_date between %(from_date)s and %(to_date)s"
	if f.moulder:
		rej_cond += " and moulder = %(moulder)s"
	rej = {
		(r.moulder, r.item_code): r
		for r in frappe.db.sql(
			f"""select moulder, item_code, sum(qty) qty, sum(weight) kg from `tabCasting Rejection` where {rej_cond}
			group by moulder, item_code""",
			f,
			as_dict=True,
		)
	}
	moulders = {m.name: m for m in frappe.get_all("Foundry Moulder", fields=["name", "moulder_type", "rate_basis", "default_rate"])}
	groups = {}
	for c in cast:
		groups.setdefault(c.moulder or _("Not set"), []).append(c)
	data, chart_l, chart_kg, chart_pct = [], [], [], []
	for m in sorted(groups, key=lambda k: -sum(flt(x.kg) for x in groups[k])):
		md = moulders.get(m) or frappe._dict()
		rows = []
		for c in groups[m]:
			r = rej.get((c.moulder, c.item_code)) or frappe._dict()
			good = max(int(c.cast or 0) - int(r.qty or 0), 0)
			good_kg = max(flt(c.kg) - flt(r.kg), 0)
			amount = (good_kg if md.rate_basis != "Per Piece" else good) * flt(md.default_rate)
			rows.append(
				{
					"label": c.item_code,
					"parent_label": m,
					"indent": 1,
					"cast": c.cast,
					"kg": c.kg,
					"rej": r.qty or 0,
					"rej_kg": r.kg or 0,
					"rej_pct": flt(r.qty) / flt(c.cast) * 100 if c.cast else 0,
					"good": good,
					"good_kg": good_kg,
					"rate_basis": md.rate_basis,
					"rate": md.default_rate,
					"amount": amount,
				}
			)
		head = {
			"label": m,
			"indent": 0,
			"moulder_type": md.moulder_type,
			"rate_basis": md.rate_basis,
			"rate": md.default_rate,
		}
		for k in ("cast", "kg", "rej", "rej_kg", "good", "good_kg", "amount"):
			head[k] = sum(flt(r[k]) for r in rows)
		head["rej_pct"] = head["rej"] / head["cast"] * 100 if head["cast"] else 0
		data.append(head)
		data.extend(rows)
		chart_l.append(m)
		chart_kg.append(round(head["kg"]))
		chart_pct.append(round(head["rej_pct"], 1))
	chart = {
		"data": {"labels": chart_l, "datasets": [{"name": _("Cast kg"), "values": chart_kg, "chartType": "bar"}, {"name": _("Rejection %"), "values": chart_pct, "chartType": "line"}]},
		"type": "axis-mixed",
		"colors": ["#4da3ff", "#f05252"],
		"height": 240,
	}
	return columns, data, None, chart
