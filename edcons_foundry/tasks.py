"""Scheduled jobs (see hooks.scheduler_events)."""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from edcons_foundry.utils.foundry import get_settings, log_activity, notify


def create_pm_jobs():
	"""One PM Job per machine and schedule when tasks of an active PM Plan fall due."""
	if not get_settings().auto_pm_jobs:
		return
	today = getdate(nowdate())
	for plan_name in frappe.get_all("PM Plan", filters={"active": 1}, pluck="name"):
		plan = frappe.get_doc("PM Plan", plan_name)
		due = {}
		for t in plan.tasks:
			if t.frequency == "Daily":
				continue  # daily items live on the Machine Daily Checklist
			if t.next_due and getdate(t.next_due) <= today:
				due.setdefault(t.frequency, []).append(t)
		for freq, tasks in due.items():
			if frappe.db.exists("PM Job", {"pm_plan": plan.name, "frequency": freq, "docstatus": 0}):
				continue
			job = frappe.get_doc(
				{
					"doctype": "PM Job",
					"machine": plan.machine,
					"pm_plan": plan.name,
					"frequency": freq,
					"due_date": min(getdate(t.next_due) for t in tasks),
					"status": "Open",
					"tasks": [{"task": t.task, "frequency": freq} for t in tasks],
				}
			)
			job.insert(ignore_permissions=True)
			log_activity("Maintenance", _("{0} PM job {1} created for {2} ({3} tasks)").format(freq, job.name, plan.machine, len(tasks)), job, "PM jobs auto-created")
	frappe.db.commit()


def mark_overdue_pm_jobs():
	jobs = frappe.get_all("PM Job", filters={"docstatus": 0, "status": "Open", "due_date": ["<", nowdate()]}, fields=["name", "machine", "due_date"])
	for j in jobs:
		frappe.db.set_value("PM Job", j.name, "status", "Overdue")
	if jobs:
		notify(
			["Maintenance Manager"],
			_("{0} PM job(s) overdue: {1}").format(len(jobs), ", ".join(sorted({j.machine for j in jobs}))[:200]),
			None,
			"PM overdue",
		)
	frappe.db.commit()


def calibration_reminders():
	days = int(get_settings().calibration_alert_days or 7)
	upto = add_days(nowdate(), days)
	latest = frappe.db.sql(
		"""select c.instrument, max(c.due_date) due from `tabInstrument Calibration` c group by c.instrument
		having due <= %s""",
		upto,
		as_dict=True,
	)
	for c in latest:
		over = getdate(c.due) < getdate(nowdate())
		notify(
			["Quality Manager"],
			_("Calibration of {0} {1} on {2}").format(c.instrument, _("was due") if over else _("falls due"), c.due),
			None,
			"Calibration due",
		)
	frappe.db.commit()


def moulder_rejection_alerts():
	limit = flt(get_settings().rejection_alert_pct) or 8
	since = add_days(nowdate(), -7)
	rows = frappe.db.sql(
		"""select l.moulder, sum(l.nos) cast,
			sum(ifnull(l.rejected_nos, 0)) + ifnull((select sum(r.qty) from `tabCasting Rejection` r
				where r.docstatus = 1 and r.moulder = l.moulder and r.stage != 'Knockout' and r.posting_date >= %(since)s), 0) rej
		from `tabFoundry Production Line` l join `tabFoundry Production Report` p on p.name = l.parent
		where p.docstatus = 1 and p.posting_date >= %(since)s and l.moulder is not null
		group by l.moulder""",
		{"since": since},
		as_dict=True,
	)
	for r in rows:
		pct = flt(r.rej) / flt(r.cast) * 100 if flt(r.cast) else 0
		if pct > limit:
			notify(
				["Manufacturing Manager", "Quality Manager"],
				_("Moulder {0}: {1}% rejection this week ({2} of {3}), limit {4}%").format(r.moulder, flt(pct, 1), int(r.rej), int(r.cast), limit),
				None,
				"Moulder rejection above limit",
			)
	frappe.db.commit()


def send_daily_summary():
	"""Day-close email to the recipients in Foundry Settings."""
	s = get_settings()
	recipients = [r.strip() for r in (s.daily_summary_recipients or "").splitlines() if r.strip()]
	from edcons_foundry.api import get_day_summary

	d = get_day_summary(nowdate())
	log_activity("Info", _("Day closed: {0} heats, {1} MT melted, yield {2}%, rejection {3}%").format(d["heats"], d["melt_mt"], d["yield_pct"], d["rejection_pct"]), None, "Daily summary")
	if not recipients:
		return
	rows = "".join(f"<tr><td style='padding:4px 12px'>{k}</td><td style='padding:4px 12px;text-align:right'><b>{v}</b></td></tr>" for k, v in d["table"])
	frappe.sendmail(
		recipients=recipients,
		subject=_("Foundry day summary {0}").format(frappe.format(nowdate(), {"fieldtype": "Date"})),
		message=f"<h3>EDCONS Foundry – {nowdate()}</h3><table>{rows}</table>",
	)
