"""Data for the Foundry Command Centre page. One call returns everything the page draws."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

from edcons_foundry.utils.foundry import STAGES, get_settings, month_start


def _sum(sql, params=None):
	return flt(frappe.db.sql(sql, params or {})[0][0])


def _days(end, n):
	end = getdate(end)
	return [add_days(end, -i) for i in range(n - 1, -1, -1)]


@frappe.whitelist()
def get_command_centre(date=None, days=30):
	frappe.has_permission("Foundry Heat", "read", throw=True)
	date = getdate(date or nowdate())
	days = min(max(cint(days) or 30, 7), 180)
	s = get_settings()
	return {
		"date": str(date),
		"kpis": _kpis(date, s),
		"flow": _flow(date, s),
		"heats": _heat_chips(date),
		"charts": _charts(date, days, s),
		"activity": get_activity(limit=40),
		"rules": dict(
			frappe.db.sql(
				"select rule, count(*) from `tabFoundry Activity` where date(activity_time) = %s and ifnull(rule, '') != '' group by rule",
				(date,),
			)
		),
		"settings": {"kwh_target": flt(s.kwh_per_mt_target), "rejection_limit": flt(s.rejection_alert_pct) or 8},
	}


# ------------------------------------------------------------------ KPIs
def _daily_melt(start, end):
	rows = frappe.db.sql(
		"""select posting_date d, count(name) heats, sum(total_metallic) metallic, sum(far_weight) far,
			sum(rejected_weight) rej, sum(total_charge_cost) cost, sum(units_consumed) kwh
		from `tabFoundry Heat` where docstatus = 1 and posting_date between %s and %s group by posting_date""",
		(start, end),
		as_dict=True,
	)
	return {str(r.d): r for r in rows}


def _kpis(date, s):
	series_days = _days(date, 14)
	melt = _daily_melt(series_days[0], date)

	def val(d, key):
		return flt(melt.get(str(d), {}).get(key)) if str(d) in melt else 0

	def series(fn):
		return [round(fn(d), 2) for d in series_days]

	melt_mt = series(lambda d: val(d, "metallic") / 1000)
	yld = series(lambda d: val(d, "far") / val(d, "metallic") * 100 if val(d, "metallic") else 0)
	rej = series(lambda d: val(d, "rej") / val(d, "far") * 100 if val(d, "far") else 0)
	kwh = series(lambda d: val(d, "kwh") / (val(d, "metallic") / 1000) if val(d, "metallic") and val(d, "kwh") else 0)
	cost = series(lambda d: val(d, "cost") / val(d, "metallic") if val(d, "metallic") else 0)

	ms = month_start(date)
	month_mt = _sum("select sum(total_metallic) from `tabFoundry Heat` where docstatus=1 and posting_date between %s and %s", (ms, date)) / 1000
	fg_value = _sum("select sum(stock_value) from `tabBin` where warehouse = %s", (s.fg_warehouse,)) if s.fg_warehouse else 0
	wip_pcs = _sum("select sum(actual_qty) from `tabBin` where warehouse in %s", ((s.wip_cast_warehouse or "", s.wip_uf_warehouse or ""),))
	pending_orders = _sum(
		"""select sum((i.qty - i.delivered_qty) * i.conversion_factor) from `tabSales Order Item` i
		join `tabSales Order` o on o.name = i.parent
		where o.docstatus = 1 and o.status not in ('Closed', 'Completed', 'On Hold') and i.qty > i.delivered_qty"""
	)
	overdue_pm = frappe.db.count("PM Job", {"docstatus": 0, "status": "Overdue"})
	open_bd = frappe.db.count("Breakdown Log", {"docstatus": 0, "status": "Open"})

	def k(key, label, value, unit, spark=None, good="up", target=None, fmt="num"):
		prev = spark[-2] if spark and len(spark) > 1 else None
		return {"key": key, "label": label, "value": value, "unit": unit, "spark": spark or [], "prev": prev, "good": good, "target": target, "fmt": fmt}

	return [
		k("melt", _("Melt today"), melt_mt[-1], "MT", melt_mt),
		k("month", _("Melt this month"), round(month_mt, 2), "MT"),
		k("yield", _("Yield"), yld[-1], "%", yld),
		k("rejection", _("Rejection"), rej[-1], "%", rej, good="down", target=flt(s.rejection_alert_pct) or 8),
		k("power", _("Power"), kwh[-1], "kWh/MT", kwh, good="down", target=flt(s.kwh_per_mt_target)),
		k("cost", _("Metal cost"), cost[-1], "₹/kg", cost, good="down", fmt="currency"),
		k("wip", _("Castings in WIP"), int(wip_pcs), "pcs"),
		k("fg", _("Finished stock"), round(fg_value / 100000, 2), "₹ lakh", fmt="currency"),
		k("orders", _("Order balance"), int(pending_orders), "pcs"),
		k("maint", _("PM overdue / breakdowns"), f"{overdue_pm} / {open_bd}", "", good="down"),
	]


# ------------------------------------------------------------------ plant flow
def _bin_total(warehouse, field="actual_qty"):
	if not warehouse:
		return 0
	return _sum(f"select sum({field}) from `tabBin` where warehouse = %s", (warehouse,))


def _flow(date, s):
	stage_counts = dict(
		frappe.db.sql(
			"""select stage, count(*) from `tabFoundry Heat` where docstatus < 2 and posting_date >= %s group by stage""",
			(add_days(date, -30),),
		)
	)
	today = {
		"poured_pcs": _sum(
			"""select sum(l.nos) from `tabFoundry Production Line` l join `tabFoundry Production Report` p on p.name=l.parent
			where p.docstatus=1 and p.posting_date=%s""",
			(date,),
		),
		"blasted_pcs": _sum("select sum(total_pcs) from `tabShot Blast Log` where docstatus=1 and posting_date=%s", (date,)),
		"fli_good": _sum("select sum(total_good) from `tabFirst Line Inspection` where docstatus=1 and posting_date=%s", (date,)),
		"finished": _sum("select sum(total_finished) from `tabFinishing Inspection` where docstatus=1 and posting_date=%s", (date,)),
		"dispatched_kg": _sum(
			"""select sum(i.stock_qty * ifnull(it.book_weight, 0)) from `tabDelivery Note Item` i
			join `tabDelivery Note` d on d.name=i.parent join `tabItem` it on it.name=i.item_code
			where d.docstatus=1 and d.posting_date=%s""",
			(date,),
		),
		"rejected_pcs": _sum("select sum(qty) from `tabCasting Rejection` where docstatus=1 and posting_date=%s", (date,)),
		"sand_batches": _sum("select sum(total_batches) from `tabSand Mix Batch Log` where docstatus<2 and posting_date=%s", (date,)),
		"moulds": _sum("select sum(complete_moulds) from `tabMoulding Checklist` where posting_date=%s", (date,)),
		"receipts": _sum("select count(name) from `tabPurchase Receipt` where docstatus=1 and posting_date=%s", (date,)),
		"tapped_kg": _sum("select sum(total_metallic) from `tabFoundry Heat` where docstatus=1 and posting_date=%s", (date,)),
		"heats_today": _sum("select count(name) from `tabFoundry Heat` where docstatus<2 and posting_date=%s", (date,)),
		"deliveries": _sum("select count(name) from `tabDelivery Note` where docstatus=1 and posting_date=%s", (date,)),
	}
	# order matches the 12 illustrated stations of the plant drawing
	return {
		"stations": [
			{"key": "receiving", "label": _("Receiving"), "value": today["receipts"], "unit": _("receipts today"), "route": "List/Purchase Receipt"},
			{"key": "store", "label": _("RM store"), "value": _bin_total(s.rm_warehouse), "unit": "kg", "route": "query-report/Stock Balance"},
			{"key": "furnace", "label": _("Furnace"), "value": today["heats_today"], "unit": _("heats today"), "route": "List/Foundry Heat"},
			{"key": "sand", "label": _("Sand plant"), "value": today["sand_batches"], "unit": _("batches"), "route": "List/Sand Mix Batch Log"},
			{"key": "moulding", "label": _("Moulding"), "value": today["moulds"], "unit": _("moulds"), "route": "List/Moulding Checklist"},
			{"key": "pouring", "label": _("Pouring"), "value": round(today["tapped_kg"] / 1000, 1), "unit": _("t poured"), "route": "List/Pouring Log"},
			{"key": "knockout", "label": _("Knockout"), "value": today["poured_pcs"], "unit": _("pcs cast"), "route": "List/Foundry Production Report"},
			{"key": "blast", "label": _("Shot blast"), "value": today["blasted_pcs"], "unit": "pcs", "route": "List/Shot Blast Log"},
			{"key": "fli", "label": _("First line QC"), "value": today["fli_good"], "unit": _("pcs passed"), "route": "List/First Line Inspection"},
			{"key": "finish", "label": _("Finishing"), "value": _bin_total(s.wip_uf_warehouse), "unit": _("pcs waiting"), "route": "List/Finishing Inspection"},
			{"key": "fg", "label": _("FG store"), "value": _bin_total(s.fg_warehouse), "unit": "pcs", "route": "query-report/Finishing Stock in Hand"},
			{"key": "dispatch", "label": _("Dispatch"), "value": today["deliveries"], "unit": _("trucks today"), "route": "List/Delivery Note"},
		],
		"return_yard": {
			"kg": _bin_total(s.return_warehouse),
			"rejected_today": int(today["rejected_pcs"]),  # knockout rejections are Casting Rejections too
		},
		"stage_counts": {st: stage_counts.get(st, 0) for st in STAGES},
	}


def _heat_chips(date):
	"""Heats that are still moving through the plant, newest first."""
	return frappe.db.sql(
		"""select name, furnace, grade, material, stage, total_metallic, far_weight, yield_pct, tapping_temp,
			chemistry_status, posting_date, shift
		from `tabFoundry Heat`
		where docstatus = 1 and (stage != 'Dispatched' or posting_date = %s) and posting_date >= %s
		order by posting_date desc, creation desc limit 40""",
		(date, add_days(date, -21)),
		as_dict=True,
	)


# ------------------------------------------------------------------ charts
def _charts(date, n, s):
	start = add_days(date, -(n - 1))
	days = _days(date, n)
	melt = _daily_melt(start, date)
	labels = [str(d) for d in days]

	def col(key):
		return [round(flt(melt.get(x, {}).get(key)), 1) if x in melt else 0 for x in labels]

	metallic = col("metallic")
	far = col("far")
	rej = col("rej")
	kwh = col("kwh")
	cost = col("cost")

	defects = frappe.db.sql(
		"""select defect, sum(qty) qty from (
			select r.defect, r.qty from `tabCasting Rejection` r where r.docstatus=1 and r.posting_date between %(s)s and %(e)s and r.stage != 'Knockout'
			union all
			select l.defect, l.rejected_nos from `tabFoundry Production Line` l join `tabFoundry Production Report` p on p.name=l.parent
			where p.docstatus=1 and p.posting_date between %(s)s and %(e)s and ifnull(l.rejected_nos,0) > 0
		) x group by defect order by qty desc limit 10""",
		{"s": start, "e": date},
		as_dict=True,
	)
	moulders = frappe.db.sql(
		"""select l.moulder, sum(l.nos) cast, sum(ifnull(l.rejected_nos,0)) rej, sum(l.weight) kg
		from `tabFoundry Production Line` l join `tabFoundry Production Report` p on p.name=l.parent
		where p.docstatus=1 and p.posting_date between %s and %s group by l.moulder order by kg desc limit 12""",
		(start, date),
		as_dict=True,
	)
	stages = frappe.db.sql(
		"""select r.stage, sum(r.qty) qty from `tabCasting Rejection` r where r.docstatus=1 and r.posting_date between %s and %s group by r.stage""",
		(start, date),
		as_dict=True,
	)
	orders = frappe.db.sql(
		"""select o.customer, sum((i.qty - i.delivered_qty) * i.conversion_factor) pending, sum(i.delivered_qty * i.conversion_factor) delivered
		from `tabSales Order Item` i join `tabSales Order` o on o.name=i.parent
		where o.docstatus=1 and o.status not in ('Closed','Completed') group by o.customer
		having pending > 0 order by pending desc limit 10""",
		as_dict=True,
	)
	warehouses = [w for w in (s.rm_warehouse, s.return_warehouse, s.wip_cast_warehouse, s.wip_uf_warehouse, s.fg_warehouse) if w]
	stock = frappe.db.sql(
		"""select warehouse, sum(stock_value) value from `tabBin` where warehouse in %s group by warehouse""",
		(tuple(warehouses) or ("",),),
		as_dict=True,
	)
	charge_mix = frappe.db.sql(
		"""select c.item_code, sum(c.qty_kg) kg from `tabFoundry Heat Charge` c join `tabFoundry Heat` h on h.name=c.parent
		where h.docstatus=1 and h.posting_date between %s and %s group by c.item_code order by kg desc limit 10""",
		(start, date),
		as_dict=True,
	)
	return {
		"labels": labels,
		"melt_mt": [round(x / 1000, 2) for x in metallic],
		"far_mt": [round(x / 1000, 2) for x in far],
		"yield_pct": [round(f / m * 100, 1) if m else None for f, m in zip(far, metallic)],
		"rejection_pct": [round(r / f * 100, 1) if f else None for r, f in zip(rej, far)],
		"kwh_per_mt": [round(k / (m / 1000)) if m and k else None for k, m in zip(kwh, metallic)],
		"cost_per_kg": [round(c / m, 2) if m else None for c, m in zip(cost, metallic)],
		"defects": defects,
		"moulders": moulders,
		"rejection_stage": stages,
		"orders": orders,
		"stock": stock,
		"charge_mix": charge_mix,
	}


# ------------------------------------------------------------------ feed + summary
@frappe.whitelist()
def get_activity(limit=40, since=None):
	filters = {}
	if since:
		filters["activity_time"] = [">", since]
	return frappe.get_all(
		"Foundry Activity",
		filters=filters,
		fields=["name", "activity_time", "activity_type", "message", "reference_doctype", "reference_name", "rule"],
		order_by="activity_time desc",
		limit=min(cint(limit) or 40, 200),
	)


@frappe.whitelist()
def get_day_summary(date=None):
	date = getdate(date or nowdate())
	m = _daily_melt(date, date).get(str(date)) or frappe._dict()
	metallic = flt(m.get("metallic"))
	far = flt(m.get("far"))
	rej = flt(m.get("rej"))
	out = {
		"heats": cint(m.get("heats")),
		"melt_mt": round(metallic / 1000, 2),
		"yield_pct": round(far / metallic * 100, 1) if metallic else 0,
		"rejection_pct": round(rej / far * 100, 1) if far else 0,
		"kwh_per_mt": round(flt(m.get("kwh")) / (metallic / 1000)) if metallic and m.get("kwh") else 0,
		"cost_per_kg": round(flt(m.get("cost")) / metallic, 2) if metallic else 0,
	}
	out["table"] = [
		(_("Heats"), out["heats"]),
		(_("Metal melted (MT)"), out["melt_mt"]),
		(_("Yield %"), out["yield_pct"]),
		(_("Rejection %"), out["rejection_pct"]),
		(_("Power kWh/MT"), out["kwh_per_mt"]),
		(_("Metal cost ₹/kg"), out["cost_per_kg"]),
	]
	return out
