"""Scheduled jobs (see hooks.scheduler_events)."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, nowdate

from edcons_foundry.utils.foundry import get_settings, log_activity, notify

FINISHED_LOT = ("Approved", "Packed", "Dispatched", "Blocked")


def close_finished_heats():
	"""Every night: refresh yield on poured heats and close a heat once every lot of it has passed final QC."""
	from edcons_foundry.foundry_production.doctype.foundry_heat.foundry_heat import refresh_heat_closing

	closed = []
	for heat in frappe.get_all("Foundry Heat", filters={"docstatus": 1, "status": "Poured"}, pluck="name"):
		try:
			statuses = frappe.get_all("Casting Lot", filters={"heat": heat}, pluck="status")
			done = statuses and all(st in FINISHED_LOT for st in statuses)
			refresh_heat_closing(heat, close=bool(done))
			if done:
				closed.append(heat)
		except Exception:
			frappe.log_error(title=f"Foundry heat closing {heat}")
	if closed:
		log_activity("Production", _("Heats closed tonight: {0}").format(", ".join(closed)), None, "Heat closing")
	frappe.db.commit()


def rejection_alerts():
	"""Weekly: who and which defect caused rejections above the alert % (moulding and lot steps)."""
	s = get_settings()
	limit = flt(s.rejection_alert_pct) or 8
	since = add_days(nowdate(), -7)
	rows = frappe.db.sql(
		"""select coalesce(nullif(o.contractor, ''), nullif(o.employee, ''), '-') worker, o.operation,
			sum(o.qty_in) qty_in, sum(o.rejected_qty) rejected,
			group_concat(distinct o.defect separator ', ') defects
		from `tabLot Operation` o
		where o.status = 'Approved' and o.work_date >= %s and o.operation not in ('Pouring')
		group by worker, o.operation""",
		since,
		as_dict=True,
	)
	rows += frappe.db.sql(
		"""select coalesce(nullif(l.contractor, ''), nullif(l.employee, ''), '-') worker, 'Moulding' operation,
			sum(l.moulds_made) qty_in, sum(l.moulds_rejected) rejected,
			group_concat(distinct l.reject_reason separator ', ') defects
		from `tabMoulding Line` l join `tabMoulding Entry` m on m.name = l.parent
		where m.docstatus = 1 and m.posting_date >= %s
		group by worker""",
		since,
		as_dict=True,
	)
	bad = []
	for r in rows:
		pct = flt(r.rejected) / flt(r.qty_in) * 100 if flt(r.qty_in) else 0
		if pct > limit:
			bad.append(_("{0} – {1}: {2}% rejected ({3} of {4}){5}").format(
				r.worker, r.operation, flt(pct, 1), cint(r.rejected), cint(r.qty_in), f" – {r.defects}" if r.defects else ""
			))
	if bad:
		notify(
			["Manufacturing Manager", "Foundry Supervisor", "Quality Manager"],
			_("Rejection above {0}% last week: {1}").format(limit, "; ".join(bad))[:1000],
			None,
			"Weekly rejection alert",
		)


def day_figures(date):
	"""The day in numbers (daily summary e-mail and Command Centre)."""
	heats = frappe.db.sql(
		"""select count(*) n, sum(molten_weight) molten, sum(total_poured) poured, sum(power_kwh) kwh
		from `tabFoundry Heat` where docstatus = 1 and posting_date = %s""",
		date,
		as_dict=True,
	)[0]
	moulds = frappe.db.sql(
		"""select sum(l.moulds_made) made, sum(l.moulds_rejected) rejected
		from `tabMoulding Line` l join `tabMoulding Entry` m on m.name = l.parent
		where m.docstatus = 1 and m.posting_date = %s""",
		date,
		as_dict=True,
	)[0]
	steps = frappe.db.sql(
		"""select sum(case when operation = 'Shakeout' then qty_out else 0 end) shaken,
			sum(case when operation not in ('Pouring', 'Shakeout') then rejected_qty else 0 end) fin_rej,
			sum(labour_amount) labour
		from `tabLot Operation` where status = 'Approved' and work_date = %s""",
		date,
		as_dict=True,
	)[0]
	approved = frappe.db.sql(
		"""select sum(approved_qty) qty, sum(final_rejected) rej from `tabCasting Lot`
		where date(final_approved_on) = %s""",
		date,
		as_dict=True,
	)[0]
	dispatched = frappe.db.sql(
		"""select sum(i.qty) qty, sum(i.base_net_amount) value from `tabDelivery Note Item` i
		join `tabDelivery Note` d on d.name = i.parent where d.docstatus = 1 and d.is_return = 0 and d.posting_date = %s""",
		date,
		as_dict=True,
	)[0]
	return frappe._dict(
		heats=cint(heats.n), molten=flt(heats.molten), poured=flt(heats.poured), kwh=flt(heats.kwh),
		moulds=cint(moulds.made), moulds_rejected=cint(moulds.rejected),
		shaken=cint(steps.shaken), finishing_rejected=cint(steps.fin_rej), labour=flt(steps.labour),
		approved=cint(approved.qty), final_rejected=cint(approved.rej),
		dispatched=cint(dispatched.qty), dispatch_value=flt(dispatched.value),
	)


def send_daily_summary():
	s = get_settings()
	recipients = [r.strip() for r in (s.daily_summary_recipients or "").replace(",", "\n").split("\n") if r.strip()]
	if not recipients:
		return
	date = nowdate()
	d = day_figures(date)
	blocked = frappe.db.count("Casting Lot", {"status": "Blocked"})
	waiting_qc = frappe.db.count("Foundry Heat", {"docstatus": 0, "status": ["in", ["QC Pending", "QC Rejected"]]})
	rows = [
		(_("Heats poured"), d.heats),
		(_("Molten metal (kg)"), flt(d.molten, 0)),
		(_("Poured (kg)"), flt(d.poured, 0)),
		(_("kWh per MT"), flt(d.kwh / d.molten * 1000, 0) if d.molten else "-"),
		(_("Moulds made / rejected"), f"{d.moulds} / {d.moulds_rejected}"),
		(_("Castings shaken out"), d.shaken),
		(_("Rejected in finishing"), d.finishing_rejected),
		(_("Approved by final QC / rejected"), f"{d.approved} / {d.final_rejected}"),
		(_("Dispatched (pcs / ₹)"), f"{d.dispatched} / {flt(d.dispatch_value, 0)}"),
		(_("Labour earned (₹)"), flt(d.labour, 0)),
		(_("Heats waiting for QC"), waiting_qc),
		(_("Blocked lots"), blocked),
	]
	table = "".join(f"<tr><td style='padding:4px 12px'>{k}</td><td style='padding:4px 12px;text-align:right'><b>{v}</b></td></tr>" for k, v in rows)
	frappe.sendmail(
		recipients=recipients,
		subject=_("Foundry summary {0}").format(frappe.utils.formatdate(date)),
		message=f"<h3>{_('Foundry summary')} {frappe.utils.formatdate(date)}</h3><table border='1' style='border-collapse:collapse'>{table}</table>",
	)
