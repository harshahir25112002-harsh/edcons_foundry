# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	f = frappe._dict(filters or {})
	v = {"f": f.get("from_date") or "2000-01-01", "t": f.get("to_date") or "2100-01-01"}
	rows = frappe.db.sql(
		"""select m.posting_date work_date, 'Moulding Entry' source_doctype, m.name source, 'Moulding' operation,
			l.worker_type, l.contractor, l.employee, l.item_code, l.labour_basis, l.labour_qty, l.labour_rate, l.labour_amount,
			l.verified, l.paid, l.payment_doctype, l.payment_ref
		from `tabMoulding Line` l join `tabMoulding Entry` m on m.name = l.parent
		where m.docstatus = 1 and l.labour_amount > 0 and m.posting_date between %(f)s and %(t)s
		union all
		select o.work_date, 'Casting Lot', c.name, o.operation,
			o.worker_type, o.contractor, o.employee, c.item_code, o.labour_basis, o.labour_qty, o.labour_rate, o.labour_amount,
			o.verified, o.paid, o.payment_doctype, o.payment_ref
		from `tabLot Operation` o join `tabCasting Lot` c on c.name = o.parent
		where o.status = 'Approved' and o.labour_amount > 0 and o.work_date between %(f)s and %(t)s
		order by work_date, source""",
		v,
		as_dict=True,
	)
	data = []
	for r in rows:
		if f.get("worker_type") and r.worker_type != f.worker_type:
			continue
		if f.get("contractor") and r.contractor != f.contractor:
			continue
		if f.get("employee") and r.employee != f.employee:
			continue
		if f.get("status") == "Unpaid" and r.paid:
			continue
		if f.get("status") == "Paid" and not r.paid:
			continue
		if f.get("status") == "Not Verified" and r.verified:
			continue
		r.worker = r.contractor if r.worker_type != "Employee" else r.employee
		r.state = _("Paid") if r.paid else (_("Verified") if r.verified else _("To Verify"))
		data.append(r)
	columns = [
		{"fieldname": "work_date", "label": _("Date"), "fieldtype": "Date", "width": 90},
		{"fieldname": "worker_type", "label": _("Type"), "fieldtype": "Data", "width": 85},
		{"fieldname": "worker", "label": _("Worker / Contractor"), "fieldtype": "Data", "width": 160},
		{"fieldname": "operation", "label": _("Work"), "fieldtype": "Data", "width": 110},
		{"fieldname": "source_doctype", "label": _("From"), "fieldtype": "Data", "hidden": 1},
		{"fieldname": "source", "label": _("Document"), "fieldtype": "Dynamic Link", "options": "source_doctype", "width": 150},
		{"fieldname": "item_code", "label": _("Casting"), "fieldtype": "Link", "options": "Item", "width": 120},
		{"fieldname": "labour_basis", "label": _("Basis"), "fieldtype": "Data", "width": 60},
		{"fieldname": "labour_qty", "label": _("Qty"), "fieldtype": "Float", "precision": 2, "width": 80},
		{"fieldname": "labour_rate", "label": _("Rate"), "fieldtype": "Currency", "width": 80},
		{"fieldname": "labour_amount", "label": _("Amount"), "fieldtype": "Currency", "width": 100},
		{"fieldname": "state", "label": _("Status"), "fieldtype": "Data", "width": 85},
		{"fieldname": "payment_doctype", "label": _("Paid Through"), "fieldtype": "Data", "hidden": 1},
		{"fieldname": "payment_ref", "label": _("Payment"), "fieldtype": "Dynamic Link", "options": "payment_doctype", "width": 150},
	]
	total = sum(flt(r.labour_amount) for r in data)
	unpaid = sum(flt(r.labour_amount) for r in data if not r.paid and r.verified)
	summary = [
		{"label": _("Total labour"), "value": total, "datatype": "Currency", "indicator": "blue"},
		{"label": _("Verified, not paid"), "value": unpaid, "datatype": "Currency", "indicator": "orange"},
		{"label": _("Not verified yet"), "value": sum(flt(r.labour_amount) for r in data if not r.verified), "datatype": "Currency", "indicator": "red"},
	]
	return columns, data, None, None, summary
