# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt
"""PR 24: periodic maintenance schedule (machine-wise) performance vs plan."""

import frappe
from frappe import _
from frappe.utils import add_days, date_diff, flt, getdate, nowdate

FREQ_DAYS = {"Daily": 1, "Weekly": 7, "Bi-Weekly": 14, "Monthly": 30, "In Two Months": 61, "Quarterly": 91, "Half Yearly": 182, "Yearly": 365}


def execute(filters=None):
	f = frappe._dict(filters or {})
	to_date = getdate(f.to_date or nowdate())
	from_date = getdate(f.from_date or to_date.replace(month=1, day=1))
	days = date_diff(to_date, from_date) + 1
	today = getdate(nowdate())
	columns = [
		{"label": _("Machine / Task"), "fieldname": "label", "fieldtype": "Data", "width": 320},
		{"label": _("Schedule"), "fieldname": "frequency", "fieldtype": "Data", "width": 110},
		{"label": _("Planned"), "fieldname": "planned", "fieldtype": "Int", "width": 80},
		{"label": _("Performed"), "fieldname": "performed", "fieldtype": "Int", "width": 90},
		{"label": _("Compliance %"), "fieldname": "compliance", "fieldtype": "Percent", "width": 110},
		{"label": _("Last Done"), "fieldname": "last_done", "fieldtype": "Date", "width": 100},
		{"label": _("Next Due"), "fieldname": "next_due", "fieldtype": "Date", "width": 100},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 100},
	]
	pf = {"active": 1}
	if f.machine:
		pf["machine"] = f.machine
	plans = frappe.get_all("PM Plan", filters=pf, fields=["name", "machine"])
	done = {}
	for r in frappe.db.sql(
		"""select j.pm_plan, t.task, count(*) n from `tabPM Job` j join `tabPM Job Task` t on t.parent = j.name
		where j.docstatus = 1 and j.status = 'Done' and t.done = 1 and j.completed_on between %s and %s
		group by j.pm_plan, t.task""",
		(from_date, to_date),
		as_dict=True,
	):
		done[(r.pm_plan, r.task)] = r.n
	data = []
	tot_p = tot_d = 0
	for p in plans:
		tasks = frappe.get_all("PM Plan Task", filters={"parent": p.name, "parenttype": "PM Plan"}, fields=["task", "frequency", "last_done", "next_due"], order_by="idx")
		rows = []
		for t in tasks:
			if t.frequency == "Daily":
				continue
			planned = max(int(days / FREQ_DAYS.get(t.frequency, 30)), 1)
			performed = done.get((p.name, t.task), 0)
			nd = getdate(t.next_due) if t.next_due else None
			status = _("Overdue") if nd and nd < today else _("Due soon") if nd and nd <= add_days(today, 7) else _("OK")
			if f.status and f.status != status:
				continue
			rows.append(
				{
					"label": t.task,
					"indent": 1,
					"parent_label": p.machine,
					"frequency": _(t.frequency),
					"planned": planned,
					"performed": performed,
					"compliance": min(performed / planned * 100, 100),
					"last_done": t.last_done,
					"next_due": t.next_due,
					"status": status,
				}
			)
		if not rows:
			continue
		pl = sum(r["planned"] for r in rows)
		pe = sum(min(r["performed"], r["planned"]) for r in rows)
		tot_p += pl
		tot_d += pe
		overdue = len([r for r in rows if r["status"] == _("Overdue")])
		data.append(
			{
				"label": p.machine,
				"indent": 0,
				"planned": pl,
				"performed": pe,
				"compliance": pe / pl * 100 if pl else 0,
				"status": _("{0} overdue").format(overdue) if overdue else _("OK"),
			}
		)
		data.extend(rows)
	machines = [d for d in data if d["indent"] == 0]
	chart = {
		"data": {"labels": [m["label"] for m in machines], "datasets": [{"name": _("Compliance %"), "values": [round(flt(m["compliance"])) for m in machines]}]},
		"type": "bar",
		"colors": ["#34d399"],
		"height": 240,
	}
	summary = [
		{"label": _("Machines"), "value": len(machines), "datatype": "Int"},
		{"label": _("Planned"), "value": tot_p, "datatype": "Int"},
		{"label": _("Performed"), "value": tot_d, "datatype": "Int"},
		{"label": _("Compliance"), "value": round(tot_d / tot_p * 100, 1) if tot_p else 0, "datatype": "Percent", "indicator": "Green" if tot_p and tot_d / tot_p >= 0.9 else "Red"},
	]
	return columns, data, None, chart, summary
