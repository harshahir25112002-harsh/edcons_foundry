"""Delivery Note → heat stage Dispatched, Load Test link, activity log."""

import frappe
from frappe import _
from frappe.utils import flt

from edcons_foundry.utils.foundry import advance_stage, log_activity, reset_stage


def on_submit(doc, method=None):
	heats = {d.foundry_heat for d in doc.items if d.get("foundry_heat")}
	for heat in heats:
		advance_stage(heat, "Dispatched")
	if not doc.get("load_test_report"):
		lt = frappe.db.get_value(
			"Load Test Report",
			{"docstatus": 1, "customer": doc.customer, "delivery_note": ["in", ["", None]], "sales_order": ["in", _sales_orders(doc)]},
			"name",
		)
		if lt:
			frappe.db.set_value("Load Test Report", lt, "delivery_note", doc.name)
			doc.db_set("load_test_report", lt)
	castings = [d for d in doc.items if frappe.db.get_value("Item", d.item_code, "is_casting")]
	if castings:
		kg = sum(flt(d.stock_qty) * flt(frappe.db.get_value("Item", d.item_code, "book_weight")) for d in castings)
		log_activity(
			"Sales",
			_("{0} dispatched to {1}: {2} castings, {3} kg{4}").format(
				doc.name,
				doc.customer_name or doc.customer,
				int(sum(flt(d.stock_qty) for d in castings)),
				flt(kg, 1),
				_(", heats {0}").format(", ".join(sorted(heats))) if heats else "",
			),
			doc,
			"Delivery Note submitted",
		)


def on_cancel(doc, method=None):
	for heat in {d.foundry_heat for d in doc.items if d.get("foundry_heat")}:
		still = frappe.db.sql(
			"""select 1 from `tabDelivery Note Item` i join `tabDelivery Note` d on d.name = i.parent
			where d.docstatus = 1 and i.foundry_heat = %s and d.name != %s limit 1""",
			(heat, doc.name),
		)
		if not still:
			reset_stage(heat, "In Finished Goods")


def _sales_orders(doc):
	return list({d.against_sales_order for d in doc.items if d.get("against_sales_order")}) or [""]
