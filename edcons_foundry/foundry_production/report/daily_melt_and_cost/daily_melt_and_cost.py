# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt
"""PR 2 / PR 9: heats grouped by day. Each day row expands into its heats."""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate


def execute(filters=None):
	f = frappe._dict(filters or {})
	f.to_date = getdate(f.to_date or nowdate())
	f.from_date = getdate(f.from_date or add_days(f.to_date, -29))
	columns = [
		{"label": _("Day / Heat"), "fieldname": "label", "fieldtype": "Data", "width": 170},
		{"label": _("Heat"), "fieldname": "heat", "fieldtype": "Link", "options": "Foundry Heat", "width": 0, "hidden": 1},
		{"label": _("Furnace"), "fieldname": "furnace", "fieldtype": "Data", "width": 90},
		{"label": _("Grade"), "fieldname": "grade", "fieldtype": "Data", "width": 100},
		{"label": _("Heats"), "fieldname": "heats", "fieldtype": "Int", "width": 65},
		{"label": _("Charge (kg)"), "fieldname": "metallic", "fieldtype": "Float", "precision": 0, "width": 105},
		{"label": _("FAR (kg)"), "fieldname": "far", "fieldtype": "Float", "precision": 0, "width": 95},
		{"label": _("Yield %"), "fieldname": "yield_pct", "fieldtype": "Percent", "width": 80},
		{"label": _("Rejected (kg)"), "fieldname": "rejected", "fieldtype": "Float", "precision": 0, "width": 105},
		{"label": _("Rejection %"), "fieldname": "rejection_pct", "fieldtype": "Percent", "width": 95},
		{"label": _("Return (kg)"), "fieldname": "return_kg", "fieldtype": "Float", "precision": 0, "width": 95},
		{"label": _("kWh / MT"), "fieldname": "kwh_per_mt", "fieldtype": "Float", "precision": 0, "width": 85},
		{"label": _("Tap °C"), "fieldname": "tapping_temp", "fieldtype": "Float", "precision": 0, "width": 70},
		{"label": _("Charge Cost"), "fieldname": "cost", "fieldtype": "Currency", "width": 115},
		{"label": _("Metal ₹/kg"), "fieldname": "cost_per_kg", "fieldtype": "Currency", "width": 95},
		{"label": _("Chemistry"), "fieldname": "chemistry", "fieldtype": "Data", "width": 100},
	]
	cond = ["docstatus = 1", "posting_date between %(from_date)s and %(to_date)s"]
	for k in ("furnace", "grade", "shift"):
		if f.get(k):
			cond.append(f"{k} = %({k})s")
	heats = frappe.db.sql(
		f"""select name, posting_date, shift, furnace, grade, total_metallic, far_weight, rejected_weight, return_metal_kg,
			units_consumed, tapping_temp, total_charge_cost, chemistry_status
		from `tabFoundry Heat` where {' and '.join(cond)} order by posting_date desc, creation""",
		f,
		as_dict=True,
	)
	data, days = [], {}
	for h in heats:
		days.setdefault(h.posting_date, []).append(h)
	tot = frappe._dict(heats=0, metallic=0, far=0, rejected=0, return_kg=0, kwh=0, cost=0)
	chart_days, chart_mt, chart_yield = [], [], []
	for day in sorted(days, reverse=True):
		hs = days[day]
		d = _row(hs)
		data.append(dict(d, label=frappe.format(day, {"fieldtype": "Date"}), indent=0, heats=len(hs)))
		for h in hs:
			r = _row([h])
			data.append(
				dict(
					r,
					label=h.name,
					heat=h.name,
					furnace=h.furnace,
					grade=h.grade,
					tapping_temp=h.tapping_temp,
					chemistry=_(h.chemistry_status) if h.chemistry_status else "",
					indent=1,
					parent_label=frappe.format(day, {"fieldtype": "Date"}),
				)
			)
		tot.heats += len(hs)
		for k in ("metallic", "far", "rejected", "return_kg", "cost"):
			tot[k] += d[k]
		tot.kwh += sum(flt(h.units_consumed) for h in hs)
		chart_days.insert(0, frappe.format(day, {"fieldtype": "Date"}))
		chart_mt.insert(0, round(d["metallic"] / 1000, 2))
		chart_yield.insert(0, round(d["yield_pct"], 1))
	if heats:
		data.append(
			{
				"label": _("Total"),
				"bold": 1,
				"indent": 0,
				"heats": tot.heats,
				"metallic": tot.metallic,
				"far": tot.far,
				"rejected": tot.rejected,
				"return_kg": tot.return_kg,
				"cost": tot.cost,
				"yield_pct": tot.far / tot.metallic * 100 if tot.metallic else 0,
				"rejection_pct": tot.rejected / tot.far * 100 if tot.far else 0,
				"kwh_per_mt": tot.kwh / (tot.metallic / 1000) if tot.metallic and tot.kwh else 0,
				"cost_per_kg": tot.cost / tot.metallic if tot.metallic else 0,
			}
		)
	chart = {
		"data": {
			"labels": chart_days,
			"datasets": [
				{"name": _("Charge (MT)"), "values": chart_mt, "chartType": "bar"},
				{"name": _("Yield %"), "values": chart_yield, "chartType": "line"},
			],
		},
		"type": "axis-mixed",
		"colors": ["#ff6a2b", "#4da3ff"],
		"height": 260,
	}
	summary = []
	if heats:
		summary = [
			{"label": _("Heats"), "value": tot.heats, "datatype": "Int"},
			{"label": _("Metal melted (MT)"), "value": round(tot.metallic / 1000, 2), "datatype": "Float"},
			{"label": _("Yield"), "value": round(tot.far / tot.metallic * 100, 1) if tot.metallic else 0, "datatype": "Percent", "indicator": "Blue"},
			{
				"label": _("Rejection"),
				"value": round(tot.rejected / tot.far * 100, 1) if tot.far else 0,
				"datatype": "Percent",
				"indicator": "Red" if tot.far and tot.rejected / tot.far > 0.08 else "Green",
			},
			{"label": _("Metal cost / kg"), "value": tot.cost / tot.metallic if tot.metallic else 0, "datatype": "Currency"},
		]
	return columns, data, None, chart, summary


def _row(hs):
	m = sum(flt(h.total_metallic) for h in hs)
	far = sum(flt(h.far_weight) for h in hs)
	rej = sum(flt(h.rejected_weight) for h in hs)
	kwh = sum(flt(h.units_consumed) for h in hs)
	cost = sum(flt(h.total_charge_cost) for h in hs)
	return {
		"metallic": m,
		"far": far,
		"rejected": rej,
		"return_kg": sum(flt(h.return_metal_kg) for h in hs),
		"cost": cost,
		"yield_pct": far / m * 100 if m else 0,
		"rejection_pct": rej / far * 100 if far else 0,
		"kwh_per_mt": kwh / (m / 1000) if m and kwh else 0,
		"cost_per_kg": cost / m if m else 0,
	}
