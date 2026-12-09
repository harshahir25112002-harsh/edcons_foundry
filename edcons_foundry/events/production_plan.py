"""Production Plan → each line shows the order's marking and the pattern to use (the planner can change
the qty or the pattern when the plan differs from the order), the foundry check (pattern, metal,
capacity) and, on submit, the Work Orders are made and submitted for you. Nobody makes or opens a BOM:
the system keeps a one-line BOM per casting in the background because ERPNext needs one."""

import frappe
from frappe import _
from frappe.utils import cint, flt

from edcons_foundry.events.sales_order import find_pattern, is_casting
from edcons_foundry.utils.foundry import get_settings, log_activity, pour_weight_per_piece


def validate(doc, method=None):
	set_foundry_lines(doc)
	try:
		doc.foundry_check = foundry_check_html(doc)
	except Exception:
		frappe.log_error(title="Foundry check on Production Plan")


def set_foundry_lines(doc):
	if not frappe.get_meta("Production Plan Item").has_field("foundry_pattern"):
		return
	for r in doc.get("po_items") or []:
		if not is_casting(r.item_code):
			continue
		so_row = None
		if r.get("sales_order_item"):
			so_row = frappe.db.get_value("Sales Order Item", r.sales_order_item, ["marking", "foundry_pattern"], as_dict=True)
		if so_row:
			r.marking = so_row.marking
		if r.foundry_pattern:
			if frappe.db.get_value("Foundry Pattern", r.foundry_pattern, "item_code") != r.item_code:
				frappe.throw(_("Row {0}: pattern {1} is not a pattern of {2}").format(r.idx, r.foundry_pattern, r.item_code))
			continue
		customer = frappe.db.get_value("Sales Order", r.sales_order, "customer") if r.get("sales_order") else None
		p = find_pattern(r.item_code, customer)
		r.foundry_pattern = (so_row and so_row.foundry_pattern) or (p.name if p else None)


def on_submit(doc, method=None):
	if not any(is_casting(r.item_code) for r in doc.get("po_items") or []):
		return
	doc.make_work_order()
	made = []
	for name in frappe.get_all("Work Order", filters={"production_plan": doc.name, "docstatus": 0}, pluck="name"):
		wo = frappe.get_doc("Work Order", name)
		wo.flags.ignore_permissions = True
		wo.submit()
		made.append(name)
	if made:
		frappe.msgprint(_("Work Orders made and submitted: {0}").format(", ".join(made)), alert=True)
		log_activity("Production", _("Production Plan {0}: {1} Work Order(s) created").format(doc.name, len(made)), doc, "Work Orders created from plan")


def foundry_check_html(doc):
	s = get_settings()
	lines = []
	metal = {}
	cust = None
	if doc.get("sales_orders"):
		cust = doc.sales_orders[0].customer
	for r in doc.get("po_items") or []:
		if not is_casting(r.item_code):
			continue
		qty = flt(r.planned_qty)
		mat = frappe.db.get_value("Item", r.item_code, "casting_material") or "DI"
		kg = qty * pour_weight_per_piece(r.item_code)
		metal[mat] = metal.get(mat, 0) + kg
		if r.get("foundry_pattern"):
			p = frappe.db.get_value("Foundry Pattern", r.foundry_pattern, ["name", "status"], as_dict=True)
		else:
			p = find_pattern(r.item_code, cust)
		ok = p and p.status in ("Available", "Reserved")
		pat = f"{p.name} – {_(p.status)}" if p else _("No pattern")
		label = r.item_code + (f" ({r.marking})" if r.get("marking") else "")
		lines.append(
			f"<tr><td>{frappe.utils.escape_html(label)}</td><td style='text-align:right'>{qty:g}</td>"
			f"<td style='text-align:right'>{kg:,.0f}</td><td>{'✔' if ok else '✘'} {frappe.utils.escape_html(pat)}</td></tr>"
		)
	if not lines:
		return ""
	loss = 1 - flt(s.melting_loss_pct) / 100
	metallic_groups = ("Primary RM", "Secondary RM", "Foundry Return")
	stores = [w for w in (s.rm_warehouse, s.return_warehouse) if w]
	stock = flt(
		frappe.db.sql(
			"""select sum(b.actual_qty) from `tabBin` b join `tabItem` i on i.name = b.item_code
			where b.warehouse in %s and i.item_group in %s""",
			(tuple(stores) or ("",), metallic_groups),
		)[0][0]
	)
	need_total = sum(metal.values()) / (loss or 1)
	cap = flt(frappe.db.sql("select sum(melting_capacity_kg) from `tabWorkstation` where is_furnace = 1")[0][0])
	per_day = cap * (cint(s.heats_per_furnace_day) or 6)
	days = need_total / per_day if per_day else 0
	summary = [
		_("Liquid metal needed: {0} kg ({1})").format(f"{sum(metal.values()):,.0f}", ", ".join(f"{k} {v:,.0f} kg" for k, v in metal.items())),
		_("Charge needed with {0}% melting loss: {1} kg – metallic stock now {2} kg {3}").format(
			flt(s.melting_loss_pct), f"{need_total:,.0f}", f"{stock:,.0f}", "✔" if stock >= need_total else _("✘ buy more (re-order raises Material Requests)")
		),
		_("Furnace capacity: {0} kg per day → about {1} day(s) of melting").format(f"{per_day:,.0f}", f"{days:.1f}") if per_day else _("Set the melting capacity on the furnace Workstations"),
	]
	return (
		"<table class='table table-bordered table-sm'><tr><th>Casting</th><th>Qty</th><th>Liquid metal kg</th><th>Pattern</th></tr>"
		+ "".join(lines)
		+ "</table><ul>"
		+ "".join(f"<li>{frappe.utils.escape_html(x)}</li>" for x in summary)
		+ "</ul>"
	)
