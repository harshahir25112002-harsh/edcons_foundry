"""Work Order for a casting: foundry stores, no separate material transfer (the liquid metal is used
straight from the melting shop at shakeout), and the customer, marking and pattern of the plan line
(the planner may have chosen another pattern than the order), else of the order line."""

import frappe

from edcons_foundry.events.sales_order import find_pattern
from edcons_foundry.utils.foundry import get_settings


def before_validate(doc, method=None):
	if not frappe.db.get_value("Item", doc.production_item, "is_casting"):
		return
	s = get_settings()
	doc.skip_transfer = 1
	if s.melting_warehouse:
		doc.source_warehouse = s.melting_warehouse
		doc.wip_warehouse = s.melting_warehouse
		for d in doc.get("required_items") or []:
			d.source_warehouse = s.melting_warehouse
	if s.wip_warehouse:
		doc.fg_warehouse = s.wip_warehouse
	# 1. the plan line: what the planner decided
	if doc.get("production_plan_item") and frappe.get_meta("Production Plan Item").has_field("foundry_pattern"):
		plan = frappe.db.get_value("Production Plan Item", doc.production_plan_item, ["marking", "foundry_pattern"], as_dict=True)
		if plan:
			doc.foundry_marking = doc.foundry_marking or plan.marking
			doc.foundry_pattern = doc.foundry_pattern or plan.foundry_pattern
	# 2. the order line (the same casting can be ordered with markings A, B, C)
	if doc.sales_order:
		so = frappe.db.get_value("Sales Order", doc.sales_order, ["customer"], as_dict=True) or {}
		doc.foundry_customer = so.get("customer")
		where = {"name": doc.sales_order_item} if doc.get("sales_order_item") else {"parent": doc.sales_order, "item_code": doc.production_item}
		row = frappe.db.get_value("Sales Order Item", where, ["marking", "foundry_pattern"], as_dict=True)
		if row:
			doc.foundry_marking = doc.foundry_marking or row.marking
			doc.foundry_pattern = doc.foundry_pattern or row.foundry_pattern
	# 3. else the best pattern there is
	if not doc.foundry_pattern:
		p = find_pattern(doc.production_item, doc.get("foundry_customer"))
		if p:
			doc.foundry_pattern = p.name
