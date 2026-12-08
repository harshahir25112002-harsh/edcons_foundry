# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt
"""PR 27 / PR 28: meter readings with heats and kWh per tonne against the target."""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from edcons_foundry.utils.foundry import get_settings


def execute(filters=None):
	f = frappe._dict(filters or {})
	f.to_date = getdate(f.to_date or nowdate())
	f.from_date = getdate(f.from_date or add_days(f.to_date, -29))
	s = get_settings()
	target = flt(s.kwh_per_mt_target)
	rate = flt(s.power_rate)
	columns = [
		{"label": _("Date"), "fieldname": "reading_date", "fieldtype": "Date", "width": 100},
		{"label": _("Meter"), "fieldname": "meter", "fieldtype": "Data", "width": 140},
		{"label": _("Furnace"), "fieldname": "furnace", "fieldtype": "Data", "width": 90},
		{"label": _("Reading"), "fieldname": "reading", "fieldtype": "Float", "precision": 1, "width": 100},
		{"label": _("Consumed (kWh)"), "fieldname": "consumed_kwh", "fieldtype": "Float", "precision": 0, "width": 120},
		{"label": _("Heats 400 kg"), "fieldname": "heats_400", "fieldtype": "Int", "width": 95},
		{"label": _("Heats 1000 kg"), "fieldname": "heats_1000", "fieldtype": "Int", "width": 100},
		{"label": _("Melted (MT)"), "fieldname": "melted_mt", "fieldtype": "Float", "precision": 3, "width": 95},
		{"label": _("kWh / MT"), "fieldname": "kwh_per_mt", "fieldtype": "Float", "precision": 0, "width": 90},
		{"label": _("vs Target"), "fieldname": "vs_target", "fieldtype": "Float", "precision": 0, "width": 90},
		{"label": _("Power Cost"), "fieldname": "cost", "fieldtype": "Currency", "width": 110},
		{"label": _("Reading"), "fieldname": "name", "fieldtype": "Link", "options": "Meter Reading", "width": 130},
	]
	filt = {"reading_date": ["between", [f.from_date, f.to_date]]}
	if f.meter:
		filt["meter"] = f.meter
	if f.furnace:
		filt["furnace"] = f.furnace
	rows = frappe.get_all(
		"Meter Reading",
		filters=filt,
		fields=["name", "reading_date", "meter", "furnace", "reading", "consumed_kwh", "heats_400", "heats_1000", "melted_mt", "kwh_per_mt"],
		order_by="reading_date asc, reading_time asc",
	)
	for r in rows:
		r.vs_target = flt(r.kwh_per_mt) - target if flt(r.kwh_per_mt) and target else 0
		r.cost = flt(r.consumed_kwh) * rate
	furnace_rows = [r for r in rows if r.meter == "Furnace VCB"] or rows
	labels = [frappe.format(r.reading_date, {"fieldtype": "Date"}) for r in furnace_rows]
	chart = {
		"data": {
			"labels": labels,
			"datasets": [{"name": _("kWh / MT"), "values": [round(flt(r.kwh_per_mt)) for r in furnace_rows]}],
			"yMarkers": [{"label": _("Target"), "value": target}] if target else [],
		},
		"type": "line",
		"colors": ["#fbbf24"],
		"lineOptions": {"regionFill": 1},
		"height": 240,
	}
	kwh = sum(flt(r.consumed_kwh) for r in furnace_rows)
	# the furnace VCB is a sub-meter of the main incoming: cost the main meter only, or the furnace kWh would be paid twice
	cost_rows = [r for r in rows if r.meter == "Main VCB Incoming"] or rows
	mt = sum(flt(r.melted_mt) for r in furnace_rows)
	summary = [
		{"label": _("Furnace kWh"), "value": kwh, "datatype": "Float"},
		{"label": _("Melted (MT)"), "value": round(mt, 2), "datatype": "Float"},
		{"label": _("Average kWh / MT"), "value": round(kwh / mt) if mt else 0, "datatype": "Float", "indicator": "Red" if mt and target and kwh / mt > target else "Green"},
		{"label": _("Power cost"), "value": sum(flt(r.cost) for r in cost_rows), "datatype": "Currency"},
	]
	return columns, rows, None, chart, summary
