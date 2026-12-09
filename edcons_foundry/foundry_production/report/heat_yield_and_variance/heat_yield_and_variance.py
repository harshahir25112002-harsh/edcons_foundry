# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt

from edcons_foundry.utils.foundry import get_settings


def execute(filters=None):
	f = frappe._dict(filters or {})
	cond, values = ["h.docstatus = 1"], {}
	for key, col in (("from_date", "h.posting_date >= %(from_date)s"), ("to_date", "h.posting_date <= %(to_date)s"),
			("furnace", "h.furnace = %(furnace)s"), ("grade", "h.grade = %(grade)s"), ("material", "h.material = %(material)s")):
		if f.get(key):
			cond.append(col)
			values[key] = f.get(key)
	data = frappe.db.sql(
		f"""select h.name, h.posting_date, h.furnace, h.grade, h.status, h.total_charge, h.molten_weight,
			h.melting_loss_pct, h.total_poured, h.leftover_kg, h.good_castings, h.good_weight, h.return_kg,
			h.rejected_weight, h.yield_pct, h.variance_pct, h.kwh_per_mt, h.cost_per_kg, h.tensile_result, h.lots_count
		from `tabFoundry Heat` h where {" and ".join(cond)} order by h.posting_date, h.name""",
		values,
		as_dict=True,
	)
	s = get_settings()
	for d in data:
		d.loss_flag = "⚠" if flt(d.melting_loss_pct) > flt(s.melting_loss_pct) else ""
	columns = [
		{"fieldname": "name", "label": _("Heat"), "fieldtype": "Link", "options": "Foundry Heat", "width": 130},
		{"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 90},
		{"fieldname": "furnace", "label": _("Furnace"), "fieldtype": "Link", "options": "Workstation", "width": 90},
		{"fieldname": "grade", "label": _("Grade"), "fieldtype": "Link", "options": "Metal Grade", "width": 100},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 80},
		{"fieldname": "total_charge", "label": _("Charge kg"), "fieldtype": "Float", "precision": 0, "width": 90},
		{"fieldname": "molten_weight", "label": _("Molten kg"), "fieldtype": "Float", "precision": 0, "width": 90},
		{"fieldname": "melting_loss_pct", "label": _("Melt Loss %"), "fieldtype": "Percent", "width": 85},
		{"fieldname": "loss_flag", "label": "", "fieldtype": "Data", "width": 30},
		{"fieldname": "total_poured", "label": _("Poured kg"), "fieldtype": "Float", "precision": 0, "width": 90},
		{"fieldname": "leftover_kg", "label": _("Ladle Leftover kg"), "fieldtype": "Float", "precision": 0, "width": 90},
		{"fieldname": "lots_count", "label": _("Lots"), "fieldtype": "Int", "width": 55},
		{"fieldname": "good_castings", "label": _("Good Pcs"), "fieldtype": "Int", "width": 80},
		{"fieldname": "good_weight", "label": _("Good kg"), "fieldtype": "Float", "precision": 0, "width": 85},
		{"fieldname": "return_kg", "label": _("Return kg"), "fieldtype": "Float", "precision": 0, "width": 85},
		{"fieldname": "rejected_weight", "label": _("Rejected kg"), "fieldtype": "Float", "precision": 0, "width": 85},
		{"fieldname": "yield_pct", "label": _("Yield %"), "fieldtype": "Percent", "width": 80},
		{"fieldname": "variance_pct", "label": _("vs Target"), "fieldtype": "Float", "precision": 1, "width": 80},
		{"fieldname": "kwh_per_mt", "label": _("kWh / MT"), "fieldtype": "Float", "precision": 0, "width": 80},
		{"fieldname": "cost_per_kg", "label": _("Metal Cost / kg"), "fieldtype": "Currency", "width": 95},
		{"fieldname": "tensile_result", "label": _("Tensile"), "fieldtype": "Data", "width": 70},
	]
	chart = None
	if data:
		chart = {
			"data": {
				"labels": [d.name for d in data][-40:],
				"datasets": [{"name": _("Yield %"), "values": [flt(d.yield_pct, 1) for d in data][-40:]}],
			},
			"type": "bar",
			"yMarkers": [{"label": _("Target"), "value": flt(s.target_yield_pct)}] if s.target_yield_pct else [],
		}
	return columns, data, None, chart
