# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt
"""Rejections at every stage (knockout, shot blast, first line, finishing, customer return)
grouped the way the user picks, with the metal value lost."""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

GROUPS = {"Defect": "defect", "Moulder": "moulder", "Item": "item_code", "Stage": "stage", "Heat": "heat"}


def execute(filters=None):
	f = frappe._dict(filters or {})
	f.to_date = getdate(f.to_date or nowdate())
	f.from_date = getdate(f.from_date or add_days(f.to_date, -29))
	g1 = GROUPS.get(f.group_by or "Defect", "defect")
	g2 = GROUPS.get(f.then_by or "Moulder", "moulder")
	if g2 == g1:
		g2 = "item_code" if g1 != "item_code" else "defect"
	columns = [
		{"label": _(f.group_by or "Defect") + " / " + _(f.then_by or "Moulder"), "fieldname": "label", "fieldtype": "Data", "width": 260},
		{"label": _("Pieces"), "fieldname": "qty", "fieldtype": "Int", "width": 80},
		{"label": _("Weight (kg)"), "fieldname": "weight", "fieldtype": "Float", "precision": 0, "width": 100},
		{"label": _("Metal Value Lost"), "fieldname": "value", "fieldtype": "Currency", "width": 130},
		{"label": _("Share %"), "fieldname": "share", "fieldtype": "Percent", "width": 80},
		{"label": _("Cumulative %"), "fieldname": "cum", "fieldtype": "Percent", "width": 105},
		{"label": _("Documents"), "fieldname": "docs", "fieldtype": "Int", "width": 90},
	]
	cond = ["r.docstatus = 1", "r.posting_date between %(from_date)s and %(to_date)s"]
	for k in ("stage", "defect", "moulder", "item_code", "heat"):
		if f.get(k):
			cond.append(f"r.{k} = %({k})s")
	rows = frappe.db.sql(
		f"""select r.name, r.stage, r.defect, r.moulder, r.item_code, r.heat, r.qty, r.weight,
			ifnull(h.cost_per_kg, 0) cost_per_kg
		from `tabCasting Rejection` r left join `tabFoundry Heat` h on h.name = r.heat
		where {' and '.join(cond)}""",
		f,
		as_dict=True,
	)
	avg_cost = flt(
		frappe.db.sql(
			"select sum(total_charge_cost) / nullif(sum(total_metallic), 0) from `tabFoundry Heat` where docstatus=1 and posting_date between %(from_date)s and %(to_date)s",
			f,
		)[0][0]
	)
	tree = {}
	for r in rows:
		k1 = r.get(g1) or _("Not set")
		k2 = r.get(g2) or _("Not set")
		value = flt(r.weight) * (flt(r.cost_per_kg) or avg_cost)
		top = tree.setdefault(k1, {"qty": 0, "weight": 0, "value": 0, "docs": 0, "children": {}})
		ch = top["children"].setdefault(k2, {"qty": 0, "weight": 0, "value": 0, "docs": 0})
		for node in (top, ch):
			node["qty"] += int(r.qty or 0)
			node["weight"] += flt(r.weight)
			node["value"] += value
			node["docs"] += 1
	total = sum(t["qty"] for t in tree.values()) or 1
	data, cum = [], 0
	order = sorted(tree, key=lambda k: -tree[k]["qty"])
	for k1 in order:
		t = tree[k1]
		cum += t["qty"]
		data.append({"label": k1, "indent": 0, "qty": t["qty"], "weight": t["weight"], "value": t["value"], "docs": t["docs"], "share": t["qty"] / total * 100, "cum": cum / total * 100, "key": k1, "field": g1})
		for k2 in sorted(t["children"], key=lambda k: -t["children"][k]["qty"]):
			c = t["children"][k2]
			data.append({"label": k2, "indent": 1, "parent_label": k1, "qty": c["qty"], "weight": c["weight"], "value": c["value"], "docs": c["docs"], "share": c["qty"] / total * 100})
	if rows:
		data.append({"label": _("Total"), "bold": 1, "indent": 0, "qty": sum(t["qty"] for t in tree.values()), "weight": sum(t["weight"] for t in tree.values()), "value": sum(t["value"] for t in tree.values()), "docs": len(rows), "share": 100})
	top10 = order[:10]
	run = 0
	cum_vals = []
	for k in top10:
		run += tree[k]["qty"]
		cum_vals.append(round(run / total * 100, 1))
	chart = {
		"data": {
			"labels": top10,
			"datasets": [
				{"name": _("Pieces"), "values": [tree[k]["qty"] for k in top10], "chartType": "bar"},
				{"name": _("Cumulative %"), "values": cum_vals, "chartType": "line"},
			],
		},
		"type": "axis-mixed",
		"colors": ["#f05252", "#fbbf24"],
		"height": 260,
	}
	produced = flt(
		frappe.db.sql(
			"""select sum(l.nos) from `tabFoundry Production Line` l join `tabFoundry Production Report` p on p.name = l.parent
			where p.docstatus = 1 and p.posting_date between %(from_date)s and %(to_date)s""",
			f,
		)[0][0]
	)
	pcs = sum(t["qty"] for t in tree.values())
	summary = [
		{"label": _("Pieces rejected"), "value": pcs, "datatype": "Int", "indicator": "Red"},
		{"label": _("Rejection % of cast"), "value": round(pcs / produced * 100, 2) if produced else 0, "datatype": "Percent"},
		{"label": _("Weight lost (kg)"), "value": round(sum(t["weight"] for t in tree.values())), "datatype": "Float"},
		{"label": _("Metal value lost"), "value": sum(t["value"] for t in tree.values()), "datatype": "Currency"},
	]
	return columns, data, None, chart, summary
