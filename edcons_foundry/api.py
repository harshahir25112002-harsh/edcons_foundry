"""Data for the Foundry Command Centre page: one call returns the whole board.

The board follows the flow: order -> pattern -> plan -> moulding -> heat QC -> pouring -> lots
(shakeout, finishing, final QC) -> dispatch -> invoice -> labour. Every card says how many jobs wait
at that stage and opens the list behind it.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

from edcons_foundry.tasks import day_figures


def _one(sql, values=None):
	r = frappe.db.sql(sql, values or {})
	return r[0][0] if r and r[0] else 0


@frappe.whitelist()
def get_command_centre(date=None):
	frappe.has_permission("Casting Lot", "read", throw=True)
	date = getdate(date or nowdate())
	return {
		"date": str(date),
		"kpis": _kpis(date),
		"flow": _flow(),
		"heats": _heats(date),
		"charts": _charts(date),
		"activity": get_activity(limit=30),
	}


def _kpis(date):
	d = day_figures(date)
	week = frappe.db.sql(
		"""select sum(good_weight) good, sum(total_charge) charge from `tabFoundry Heat`
		where docstatus = 1 and posting_date between %s and %s and good_weight > 0""",
		(add_days(date, -6), date),
		as_dict=True,
	)[0]
	checked = d.moulds + d.shaken + d.approved + d.final_rejected
	rejected = d.moulds_rejected + d.finishing_rejected + d.final_rejected
	return [
		{"label": _("Heats poured"), "value": d.heats, "fmt": "int"},
		{"label": _("Molten metal"), "value": d.molten, "fmt": "kg"},
		{"label": _("kWh / MT"), "value": flt(d.kwh / d.molten * 1000) if d.molten else 0, "fmt": "int"},
		{"label": _("Yield (7 days)"), "value": flt(week.good / week.charge * 100, 1) if flt(week.charge) else 0, "fmt": "pct"},
		{"label": _("Moulds made"), "value": d.moulds, "fmt": "int"},
		{"label": _("Rejection today"), "value": flt(rejected / checked * 100, 1) if checked else 0, "fmt": "pct", "bad_above": 8},
		{"label": _("Approved castings"), "value": d.approved, "fmt": "int"},
		{"label": _("Dispatched"), "value": d.dispatch_value, "fmt": "money"},
	]


def _flow():
	lot_counts = dict(
		frappe.db.sql("select status, count(*) from `tabCasting Lot` where status != 'Dispatched' group by status")
	)
	lot_pcs = dict(
		frappe.db.sql(
			"""select status, sum(case when status in ('Approved', 'Packed') then balance_qty else castings_expected end)
			from `tabCasting Lot` where status != 'Dispatched' group by status"""
		)
	)
	orders = _one(
		"""select count(distinct so.name) from `tabSales Order` so
		join `tabSales Order Item` soi on soi.parent = so.name
		join `tabItem` i on i.name = soi.item_code and i.is_casting = 1
		where so.docstatus = 1 and so.status not in ('Closed', 'Completed', 'On Hold')
			and not exists (select 1 from `tabProduction Plan Sales Order` p join `tabProduction Plan` pp on pp.name = p.parent
				where p.sales_order = so.name and pp.docstatus < 2)"""
	)
	wo = frappe.db.sql(
		"""select count(*) n, sum(greatest(wo.moulds_approved - wo.moulds_poured, 0)) waiting
		from `tabWork Order` wo join `tabItem` i on i.name = wo.production_item and i.is_casting = 1
		where wo.docstatus = 1 and wo.status in ('Not Started', 'In Process')""",
		as_dict=True,
	)[0]
	heats_qc = _one("select count(*) from `tabFoundry Heat` where docstatus = 0 and status in ('QC Pending', 'QC Rejected')")
	heats_charging = _one("select count(*) from `tabFoundry Heat` where docstatus = 0 and status = 'Charging'")
	patterns = _one("select count(*) from `tabFoundry Pattern` where status in ('To Make', 'To Buy', 'Under Repair')")
	mr = _one("select count(*) from `tabMaterial Request` where docstatus = 1 and status in ('Pending', 'Partially Ordered')")
	to_bill = _one("select count(*) from `tabDelivery Note` where docstatus = 1 and is_return = 0 and per_billed < 100 and status not in ('Closed')")
	labour = frappe.db.sql(
		"""select sum(case when verified = 0 then labour_amount else 0 end) to_verify,
			sum(case when verified = 1 then labour_amount else 0 end) to_pay
		from (
			select l.verified, l.labour_amount from `tabMoulding Line` l join `tabMoulding Entry` m on m.name = l.parent
			where m.docstatus = 1 and ifnull(l.paid, 0) = 0 and l.labour_amount > 0
			union all
			select o.verified, o.labour_amount from `tabLot Operation` o
			where o.status = 'Approved' and ifnull(o.paid, 0) = 0 and o.labour_amount > 0
		) x""",
		as_dict=True,
	)[0]

	def card(key, label, count, sub, route, state="wait"):
		return {"key": key, "label": label, "count": cint(count), "sub": sub, "route": route, "state": state if cint(count) else "ok"}

	ready = cint(lot_counts.get("Approved")) + cint(lot_counts.get("Packed"))
	return [
		card("mr", _("Raw material to buy"), mr, _("re-order requests open"), ["List", "Material Request", {"status": "Pending"}]),
		card("orders", _("Orders to plan"), orders, _("click Plan Production on the order"), ["List", "Sales Order", {"docstatus": 1, "status": ["not in", ["Closed", "Completed"]]}]),
		card("patterns", _("Patterns needed"), patterns, _("to make / buy / repair"), ["List", "Foundry Pattern", {"status": ["in", ["To Make", "To Buy", "Under Repair"]]}]),
		card("wo", _("Work Orders open"), wo.n, _("{0} moulds waiting to pour").format(cint(wo.waiting)), ["List", "Work Order", {"docstatus": 1, "status": ["in", ["Not Started", "In Process"]]}], "run"),
		card("heats", _("Heats at QC"), heats_qc, _("{0} charging").format(heats_charging), ["List", "Foundry Heat", {"docstatus": 0}], "alert"),
		card("shakeout", _("Lots to shake out"), lot_counts.get("Poured"), _("{0} castings").format(cint(lot_pcs.get("Poured"))), ["List", "Casting Lot", {"status": "Poured"}]),
		card("finishing", _("Lots in finishing"), cint(lot_counts.get("Shaken Out")) + cint(lot_counts.get("In Finishing")), _("blast, grind, paint ..."), ["List", "Casting Lot", {"status": ["in", ["Shaken Out", "In Finishing"]]}], "run"),
		card("final", _("Lots at final QC"), lot_counts.get("Final QC"), _("{0} castings").format(cint(lot_pcs.get("Final QC"))), ["List", "Casting Lot", {"status": "Final QC"}]),
		card("blocked", _("Blocked lots"), lot_counts.get("Blocked"), _("load test failed – NCR open"), ["List", "Casting Lot", {"status": "Blocked"}], "alert"),
		card("ready", _("Ready to dispatch"), ready, _("{0} castings").format(cint(lot_pcs.get("Approved")) + cint(lot_pcs.get("Packed"))), ["List", "Casting Lot", {"status": ["in", ["Approved", "Packed"]]}], "done"),
		card("bill", _("Delivered, not billed"), to_bill, _("make the Sales Invoice"), ["List", "Delivery Note", {"docstatus": 1, "per_billed": ["<", 100]}]),
		card("labour", _("Labour to verify"), 1 if flt(labour.to_verify) else 0, _("₹{0} to verify, ₹{1} to pay").format(flt(labour.to_verify, 0), flt(labour.to_pay, 0)), ["query-report", "Labour Register", {}]),
	]


def _heats(date):
	return frappe.get_all(
		"Foundry Heat",
		filters={"posting_date": date, "docstatus": ["<", 2]},
		fields=["name", "status", "grade", "furnace", "molten_weight", "total_poured", "yield_pct", "lots_count"],
		order_by="creation",
	)


def _charts(date):
	start = add_days(date, -29)
	days = [str(add_days(start, i)) for i in range(30)]
	melt = {
		str(r.d): r
		for r in frappe.db.sql(
			"""select posting_date d, sum(molten_weight) molten, sum(good_weight) good, sum(total_charge) charge
			from `tabFoundry Heat` where docstatus = 1 and posting_date between %s and %s group by posting_date""",
			(start, date),
			as_dict=True,
		)
	}
	defects = frappe.db.sql(
		"""select coalesce(nullif(defect, ''), %s) defect, sum(rejected_qty) qty from `tabLot Operation`
		where status = 'Approved' and rejected_qty > 0 and work_date between %s and %s
		group by 1 order by qty desc limit 8""",
		(_("Not given"), start, date),
		as_dict=True,
	)
	return {
		"days": [frappe.utils.formatdate(d, "dd-MM") for d in days],
		"molten": [flt(melt[d].molten) if d in melt else 0 for d in days],
		"yield": [flt(melt[d].good / melt[d].charge * 100, 1) if d in melt and flt(melt[d].charge) and flt(melt[d].good) else 0 for d in days],
		"defects": {"labels": [r.defect for r in defects], "values": [cint(r.qty) for r in defects]},
	}


@frappe.whitelist()
def get_activity(limit=30, since=None):
	filters = {}
	if since:
		filters["activity_time"] = [">", since]
	return frappe.get_all(
		"Foundry Activity",
		filters=filters,
		fields=["name", "activity_time", "activity_type", "message", "reference_doctype", "reference_name", "rule"],
		order_by="activity_time desc",
		limit=min(cint(limit) or 30, 200),
	)
