"""Labour payments from the shop floor.

Pay is worked out on every Moulding Line and Casting Lot step (piece / kg / hour / day rates
from Foundry Settings). A supervisor verifies it. Here the verified, unpaid lines of a period are
turned into payments in one click:
  * Employee lines   -> one draft Additional Salary per employee (HRMS payroll pays it)
  * Contractor lines -> one draft Purchase Invoice per contractor (Accounts pays it)
Each line is marked paid with the document it went into, so nothing is paid twice. Cancelling or
deleting that document frees the lines again.
"""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate, strip_html

from edcons_foundry.utils.foundry import SUPERVISOR_ROLES, default_company, get_settings, log_activity, require


def unpaid_lines(from_date, to_date, verified_only=True):
	"""Every unpaid labour line with money on it, from submitted Moulding Entries and approved lot steps."""
	verified = "and l.verified = 1" if verified_only else ""
	moulding = frappe.db.sql(
		f"""
		select 'Moulding Line' as row_doctype, l.name as row_name, 'Moulding Entry' as source_doctype,
			m.name as source_name, m.posting_date as work_date, 'Moulding' as operation,
			l.worker_type, l.contractor, l.employee, l.labour_basis, l.labour_qty, l.labour_rate,
			l.labour_amount, l.verified, l.work_order, l.item_code
		from `tabMoulding Line` l join `tabMoulding Entry` m on m.name = l.parent
		where m.docstatus = 1 and ifnull(l.paid, 0) = 0 and l.labour_amount > 0 {verified}
			and m.posting_date between %(f)s and %(t)s
		""",
		{"f": from_date, "t": to_date},
		as_dict=True,
	)
	lots = frappe.db.sql(
		f"""
		select 'Lot Operation' as row_doctype, l.name as row_name, 'Casting Lot' as source_doctype,
			c.name as source_name, l.work_date, l.operation,
			l.worker_type, l.contractor, l.employee, l.labour_basis, l.labour_qty, l.labour_rate,
			l.labour_amount, l.verified, c.work_order, c.item_code
		from `tabLot Operation` l join `tabCasting Lot` c on c.name = l.parent
		where l.status = 'Approved' and ifnull(l.paid, 0) = 0 and l.labour_amount > 0 {verified}
			and l.work_date between %(f)s and %(t)s
		""",
		{"f": from_date, "t": to_date},
		as_dict=True,
	)
	return moulding + lots


@frappe.whitelist()
def create_labour_payments(from_date, to_date, company=None):
	"""Turn verified, unpaid labour of the period into draft Additional Salary / Purchase Invoice."""
	if not set(SUPERVISOR_ROLES + ("Accounts Manager", "HR Manager")) & set(frappe.get_roles()):
		frappe.throw(_("Only a Foundry Supervisor, Manufacturing, Accounts or HR Manager can create labour payments"))
	from_date, to_date = getdate(from_date), getdate(to_date)
	company = company or default_company()
	s = get_settings()
	lines = unpaid_lines(from_date, to_date)
	if not lines:
		frappe.msgprint(_("No verified, unpaid labour between {0} and {1}").format(from_date, to_date))
		return {"created": [], "skipped": 0}

	by_worker = defaultdict(list)
	for ln in lines:
		if ln.worker_type == "Employee" and ln.employee:
			by_worker[("Employee", ln.employee)].append(ln)
		elif ln.worker_type != "Employee" and ln.contractor:
			by_worker[("Contractor", ln.contractor)].append(ln)

	created, skipped, errors = [], 0, []
	has_hrms = bool(frappe.db.exists("DocType", "Additional Salary"))
	for (kind, worker), rows in by_worker.items():
		if kind == "Employee" and not has_hrms:
			skipped += len(rows)
			continue
		frappe.db.savepoint("foundry_labour_pay")
		try:
			if kind == "Employee":
				doctype, name = "Additional Salary", _additional_salary(worker, rows, company, to_date, s)
			else:
				doctype, name = "Purchase Invoice", _contractor_bill(worker, rows, company, from_date, to_date, s)
		except Exception as e:
			# e.g. an employee without a Salary Structure: the others are still paid
			frappe.db.rollback(save_point="foundry_labour_pay")
			errors.append(f"{worker}: {strip_html(str(e))[:200]}")
			continue
		for ln in rows:
			frappe.db.set_value(
				ln.row_doctype, ln.row_name, {"paid": 1, "payment_doctype": doctype, "payment_ref": name}, update_modified=False
			)
		created.append({"doctype": doctype, "name": name, "worker": worker, "lines": len(rows), "amount": sum(flt(r.labour_amount) for r in rows)})

	total = sum(c["amount"] for c in created)
	log_activity(
		"Labour",
		_("Labour {0} to {1}: {2} payment draft(s), ₹{3}").format(from_date, to_date, len(created), flt(total, 0)),
		None,
		"Labour payments created",
	)
	if skipped:
		frappe.msgprint(_("{0} employee line(s) were skipped: the HRMS app (Additional Salary) is not installed").format(skipped))
	if errors:
		frappe.msgprint("<br>".join(errors), title=_("Not created (lines stay unpaid)"), indicator="orange")
	return {"created": created, "skipped": skipped, "errors": errors}


def _summary(rows):
	"""One bill / salary line per operation, basis and rate."""
	groups = defaultdict(lambda: {"qty": 0.0, "amount": 0.0, "sources": set()})
	for r in rows:
		g = groups[(r.operation, r.labour_basis or "Piece", flt(r.labour_rate))]
		g["qty"] += flt(r.labour_qty)
		g["amount"] += flt(r.labour_amount)
		g["sources"].add(r.source_name)
	return groups


def _additional_salary(employee, rows, company, payroll_date, s):
	component = require(s.labour_salary_component, _("Salary Component for Piece Rate"))
	lines = [
		_("{0}: {1} {2} × ₹{3} = ₹{4} ({5})").format(op, flt(g["qty"], 2), basis, rate, flt(g["amount"], 2), ", ".join(sorted(g["sources"])[:6]))
		for (op, basis, rate), g in _summary(rows).items()
	]
	doc = frappe.new_doc("Additional Salary")
	doc.employee = employee
	doc.company = frappe.db.get_value("Employee", employee, "company") or company
	doc.salary_component = component
	doc.amount = flt(sum(flt(r.labour_amount) for r in rows), 2)
	doc.payroll_date = payroll_date
	doc.overwrite_salary_structure_amount = 0
	doc.flags.ignore_permissions = True
	doc.insert()
	doc.add_comment("Comment", _("Foundry labour:") + "<br>" + "<br>".join(lines))
	return doc.name


def _contractor_bill(supplier, rows, company, from_date, to_date, s):
	item = require(s.labour_item, _("Labour Charges item"))
	doc = frappe.new_doc("Purchase Invoice")
	doc.supplier = supplier
	doc.company = company
	doc.set_posting_time = 1
	doc.posting_date = nowdate()
	doc.bill_date = to_date
	doc.remarks = _("Foundry labour {0} to {1}").format(from_date, to_date)
	for (op, basis, rate), g in _summary(rows).items():
		qty = flt(g["qty"], 3) or 1
		doc.append(
			"items",
			{
				"item_code": item,
				"qty": qty,
				"rate": flt(g["amount"] / qty, 4),
				"description": _("{0} – {1} {2} @ ₹{3}<br>{4}").format(op, flt(g["qty"], 2), basis, rate, ", ".join(sorted(g["sources"])[:10])),
			},
		)
	doc.flags.ignore_permissions = True
	doc.set_missing_values()
	doc.insert()
	return doc.name


def free_lines(doc, method=None):
	"""Additional Salary / Purchase Invoice cancelled or deleted: its labour lines can be paid again."""
	for table in ("Moulding Line", "Lot Operation"):
		frappe.db.sql(
			f"""update `tab{table}` set paid = 0, payment_doctype = null, payment_ref = null
			where payment_doctype = %s and payment_ref = %s""",
			(doc.doctype, doc.name),
		)
