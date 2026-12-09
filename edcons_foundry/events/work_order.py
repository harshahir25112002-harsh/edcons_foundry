"""Work Order for a casting: foundry stores, no separate material transfer (the liquid metal is used
straight from the melting shop at shakeout), and the customer, marking and pattern of the order."""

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
	if doc.sales_order:
		so = frappe.db.get_value("Sales Order", doc.sales_order, ["customer"], as_dict=True) or {}
		doc.foundry_customer = so.get("customer")
		# the exact order line when known (the same casting can be ordered with markings A, B, C)
		where = {"name": doc.sales_order_item} if doc.get("sales_order_item") else {"parent": doc.sales_order, "item_code": doc.production_item}
		row = frappe.db.get_value("Sales Order Item", where, ["marking", "foundry_pattern"], as_dict=True)
		if row:
			doc.foundry_marking = doc.foundry_marking or row.marking
			doc.foundry_pattern = doc.foundry_pattern or row.foundry_pattern
	if not doc.foundry_pattern:
		p = find_pattern(doc.production_item, doc.get("foundry_customer"))
		if p:
			doc.foundry_pattern = p.name
