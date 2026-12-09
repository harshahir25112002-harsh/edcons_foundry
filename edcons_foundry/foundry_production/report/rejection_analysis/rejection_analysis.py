# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import cint, flt


def execute(filters=None):
	"""Every rejection in one place: moulds, shakeout and finishing steps, and final QC."""
	f = frappe._dict(filters or {})
	group = f.get("group_by") or "Defect"
	v = {"f": f.get("from_date") or "2000-01-01", "t": f.get("to_date") or "2100-01-01"}
	rows = []
	for r in frappe.db.sql(
		"""select 'Moulding' stage, l.reject_reason defect, coalesce(nullif(l.contractor, ''), nullif(l.employee, ''), '-') worker,
			l.item_code item, '' heat, l.moulds_made inspected, l.moulds_rejected rejected, 0 kg, '' disposition
		from `tabMoulding Line` l join `tabMoulding Entry` m on m.name = l.parent
		where m.docstatus = 1 and m.posting_date between %(f)s and %(t)s""",
		v,
		as_dict=True,
	):
		rows.append(r)
	for r in frappe.db.sql(
		"""select o.operation stage, o.defect, coalesce(nullif(o.contractor, ''), nullif(o.employee, ''), '-') worker,
			c.item_code item, c.heat, o.qty_in inspected, o.rejected_qty rejected, o.rejected_qty * c.book_weight kg, o.disposition
		from `tabLot Operation` o join `tabCasting Lot` c on c.name = o.parent
		where o.status = 'Approved' and o.operation != 'Pouring' and o.work_date between %(f)s and %(t)s""",
		v,
		as_dict=True,
	):
		rows.append(r)
	for r in frappe.db.sql(
		"""select 'Final QC' stage, c.final_defect defect, '-' worker, c.item_code item, c.heat,
			c.final_qty inspected, c.final_rejected rejected, c.final_rejected * c.book_weight kg, c.final_disposition disposition
		from `tabCasting Lot` c where c.final_approved_on is not null and date(c.final_approved_on) between %(f)s and %(t)s""",
		v,
		as_dict=True,
	):
		rows.append(r)

	key = {"Defect": "defect", "Stage": "stage", "Worker": "worker", "Casting": "item", "Heat": "heat"}[group]
	agg = {}
	for r in rows:
		if f.get("stage") and r.stage != f.stage:
			continue
		k = r.get(key) or _("(not given)")
		a = agg.setdefault(k, frappe._dict(grp=k, inspected=0, rejected=0, kg=0, remelt=0, scrap=0, dispose=0))
		a.inspected += cint(r.inspected)
		a.rejected += cint(r.rejected)
		a.kg += flt(r.kg)
		if r.disposition in ("Remelt", "Scrap", "Dispose"):
			a[r.disposition.lower()] += cint(r.rejected)
	data = sorted(agg.values(), key=lambda a: -a.rejected)
	for a in data:
		a.pct = flt(a.rejected / a.inspected * 100, 2) if a.inspected else 0
	data = [a for a in data if a.rejected] if not f.get("show_zero") else data
	columns = [
		{"fieldname": "grp", "label": _(group), "fieldtype": "Data", "width": 180},
		{"fieldname": "inspected", "label": _("Checked"), "fieldtype": "Int", "width": 90},
		{"fieldname": "rejected", "label": _("Rejected"), "fieldtype": "Int", "width": 90},
		{"fieldname": "pct", "label": _("Rejection %"), "fieldtype": "Percent", "width": 95},
		{"fieldname": "kg", "label": _("Rejected kg"), "fieldtype": "Float", "precision": 0, "width": 95},
		{"fieldname": "remelt", "label": _("Remelted"), "fieldtype": "Int", "width": 85},
		{"fieldname": "scrap", "label": _("Scrapped"), "fieldtype": "Int", "width": 85},
		{"fieldname": "dispose", "label": _("Disposed"), "fieldtype": "Int", "width": 85},
	]
	chart = None
	if data:
		chart = {"data": {"labels": [str(a.grp) for a in data[:10]], "datasets": [{"name": _("Rejected"), "values": [a.rejected for a in data[:10]]}]}, "type": "bar"}
	return columns, data, None, chart
