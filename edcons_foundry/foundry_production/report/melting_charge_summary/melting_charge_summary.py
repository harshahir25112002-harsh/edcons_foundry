# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt
"""PR 9: month-wise melting and charge summary. One row per month, one column per charge item."""

import frappe
from frappe import _
from frappe.utils import add_months, flt, getdate, nowdate

from edcons_foundry.utils.foundry import month_start


def execute(filters=None):
	f = frappe._dict(filters or {})
	to_date = getdate(f.to_date or nowdate())
	from_date = getdate(f.from_date or add_months(month_start(to_date), -11))
	items = frappe.db.sql(
		"""select c.item_code, sum(c.qty_kg) kg from `tabFoundry Heat Charge` c join `tabFoundry Heat` h on h.name = c.parent
		where h.docstatus = 1 and h.posting_date between %s and %s group by c.item_code order by kg desc""",
		(from_date, to_date),
		as_dict=True,
	)
	item_codes = [i.item_code for i in items]
	columns = [{"label": _("Month"), "fieldname": "month", "fieldtype": "Data", "width": 100}, {"label": _("Heats"), "fieldname": "heats", "fieldtype": "Int", "width": 65}]
	for code in item_codes:
		columns.append({"label": code, "fieldname": _col(code), "fieldtype": "Float", "precision": 0, "width": 110})
	columns += [
		{"label": _("Total Metallic (kg)"), "fieldname": "metallic", "fieldtype": "Float", "precision": 0, "width": 130},
		{"label": _("Additions (kg)"), "fieldname": "additions", "fieldtype": "Float", "precision": 0, "width": 110},
		{"label": _("FAR (kg)"), "fieldname": "far", "fieldtype": "Float", "precision": 0, "width": 100},
		{"label": _("Yield %"), "fieldname": "yield_pct", "fieldtype": "Percent", "width": 80},
		{"label": _("Return Generated (kg)"), "fieldname": "return_kg", "fieldtype": "Float", "precision": 0, "width": 140},
		{"label": _("Charge Cost"), "fieldname": "cost", "fieldtype": "Currency", "width": 120},
		{"label": _("Metal ₹/kg"), "fieldname": "cost_per_kg", "fieldtype": "Currency", "width": 95},
		{"label": _("Check"), "fieldname": "check", "fieldtype": "Data", "width": 220},
	]
	charge = frappe.db.sql(
		"""select date_format(h.posting_date, '%%Y-%%m') ym, c.item_code, sum(c.qty_kg) kg
		from `tabFoundry Heat Charge` c join `tabFoundry Heat` h on h.name = c.parent
		where h.docstatus = 1 and h.posting_date between %s and %s group by ym, c.item_code""",
		(from_date, to_date),
		as_dict=True,
	)
	heads = frappe.db.sql(
		"""select date_format(posting_date, '%%Y-%%m') ym, count(*) heats, sum(total_metallic) metallic, sum(total_additions) additions,
			sum(far_weight) far, sum(return_metal_kg) return_kg, sum(total_charge_cost) cost
		from `tabFoundry Heat` where docstatus = 1 and posting_date between %s and %s group by ym order by ym""",
		(from_date, to_date),
		as_dict=True,
	)
	data = []
	for h in heads:
		row = {
			"month": getdate(h.ym + "-01").strftime("%b %Y"),
			"heats": h.heats,
			"metallic": flt(h.metallic),
			"additions": flt(h.additions),
			"far": flt(h.far),
			"return_kg": flt(h.return_kg),
			"cost": flt(h.cost),
			"yield_pct": flt(h.far) / flt(h.metallic) * 100 if flt(h.metallic) else 0,
			"cost_per_kg": flt(h.cost) / flt(h.metallic) if flt(h.metallic) else 0,
		}
		for c in charge:
			if c.ym == h.ym:
				row[_col(c.item_code)] = flt(c.kg)
		# the client's April PR 9 showed 111 % yield; flag impossible numbers instead of printing them
		if row["yield_pct"] > 100:
			row["check"] = _("FAR more than charge: check weights")
		elif row["far"] and row["yield_pct"] < 50:
			row["check"] = _("Yield below 50 %: production reports missing?")
		data.append(row)
	if data:
		tot = {"month": _("Total"), "bold": 1}
		for col in columns[1:]:
			if col["fieldtype"] in ("Float", "Int", "Currency") and col["fieldname"] != "cost_per_kg":
				tot[col["fieldname"]] = sum(flt(r.get(col["fieldname"])) for r in data)
		tot["yield_pct"] = tot["far"] / tot["metallic"] * 100 if tot.get("metallic") else 0
		tot["cost_per_kg"] = tot["cost"] / tot["metallic"] if tot.get("metallic") else 0
		data.append(tot)
	top = item_codes[:6]
	chart = {
		"data": {
			"labels": [r["month"] for r in data if not r.get("bold")],
			"datasets": [{"name": code, "values": [round(flt(r.get(_col(code))) / 1000, 2) for r in data if not r.get("bold")]} for code in top],
		},
		"type": "bar",
		"barOptions": {"stacked": 1},
		"height": 260,
	}
	return columns, data, _("Tonnes by charge item, month by month"), chart


def _col(item_code):
	"""Column name for a charge item: prefixed so it can never clash with month/heats/far/cost..., and
	reduced to letters, digits and underscores (item codes may hold '(', '/', '.')."""
	import re

	return "ch_" + re.sub(r"[^a-z0-9_]", "_", frappe.scrub(item_code or ""))
