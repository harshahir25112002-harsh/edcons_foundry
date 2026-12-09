"""Sales Invoice → product charges come from the order as usual; this adds the pattern cost to be
recovered (once per pattern) and takes off the value of the metal the customer supplied."""

import frappe
from frappe import _
from frappe.utils import flt

from edcons_foundry.utils.foundry import get_settings


def before_validate(doc, method=None):
	if doc.docstatus != 0 or doc.get("is_return") or doc.get("skip_foundry_adjustment"):
		if doc.get("skip_foundry_adjustment") and flt(doc.get("customer_material_value")):
			doc.discount_amount = max(flt(doc.discount_amount) - flt(doc.customer_material_value), 0)
			doc.customer_material_kg = doc.customer_material_rate = doc.customer_material_value = 0
		return
	add_pattern_charges(doc)
	set_material_adjustment(doc)


def orders_of(doc):
	sos = {d.sales_order for d in doc.items if d.get("sales_order")}
	for d in doc.items:
		if d.get("dn_detail"):
			so = frappe.db.get_value("Delivery Note Item", d.dn_detail, "against_sales_order")
			if so:
				sos.add(so)
	return sos


def add_pattern_charges(doc):
	s = get_settings()
	if not s.pattern_charge_item:
		return
	sos = orders_of(doc)
	if not sos:
		return
	patterns = frappe.get_all(
		"Foundry Pattern",
		filters={"recover_from_customer": 1, "recovered": 0, "recovery_amount": [">", 0]},
		or_filters={"reserved_for": ["in", list(sos)], "requested_by_order": ["in", list(sos)]},
		fields=["name", "item_code", "recovery_amount", "reserved_for", "requested_by_order"],
	)
	have = {d.get("foundry_pattern") for d in doc.items if d.get("foundry_pattern")}
	item = frappe.db.get_value("Item", s.pattern_charge_item, ["item_name", "stock_uom", "gst_hsn_code"] if frappe.get_meta("Item").has_field("gst_hsn_code") else ["item_name", "stock_uom"], as_dict=True)
	for p in patterns:
		if p.name in have:
			continue
		row = doc.append(
			"items",
			{
				"item_code": s.pattern_charge_item,
				"item_name": item.item_name,
				"description": _("Pattern cost recovery – pattern {0} for {1}").format(p.name, p.item_code),
				"qty": 1,
				"uom": item.stock_uom,
				"stock_uom": item.stock_uom,
				"conversion_factor": 1,
				"rate": p.recovery_amount,
				"foundry_pattern": p.name,
				"sales_order": next((so for so in (p.reserved_for, p.requested_by_order) if so in sos), None),
				"cost_center": frappe.get_cached_value("Company", doc.company, "cost_center"),
			},
		)
		if item.get("gst_hsn_code") and row.meta.has_field("gst_hsn_code"):
			row.gst_hsn_code = item.gst_hsn_code


def set_material_adjustment(doc):
	s = get_settings()
	previous = flt(doc.get("customer_material_value"))
	received = flt(
		frappe.db.sql(
			"""select sum(d.transfer_qty) from `tabStock Entry Detail` d join `tabStock Entry` e on e.name = d.parent
			where e.docstatus = 1 and e.purpose = 'Material Receipt' and e.foundry_customer = %s""",
			doc.customer,
		)[0][0]
	)
	adjusted = flt(
		frappe.db.sql(
			"""select sum(customer_material_kg) from `tabSales Invoice`
			where docstatus = 1 and customer = %s and name != %s and is_return = 0""",
			(doc.customer, doc.name or ""),
		)[0][0]
	)
	balance = received - adjusted
	casting_kg = sum(
		flt(d.stock_qty or d.qty) * flt(frappe.db.get_value("Item", d.item_code, "book_weight"))
		for d in doc.items
		if frappe.db.get_value("Item", d.item_code, "is_casting")
	)
	kg = max(min(balance, casting_kg), 0)
	rate = 0
	for so in orders_of(doc):
		r = frappe.db.get_value("Sales Order", so, ["customer_supplies_metal", "customer_metal_rate"], as_dict=True)
		if r and r.customer_supplies_metal and flt(r.customer_metal_rate):
			rate = flt(r.customer_metal_rate)
			break
	rate = rate or flt(s.customer_metal_rate)
	value = flt(kg * rate, 2)
	doc.customer_material_kg = kg
	doc.customer_material_rate = rate if kg else 0
	doc.customer_material_value = value
	if value or previous:
		doc.apply_discount_on = doc.apply_discount_on or "Net Total"
		doc.discount_amount = max(flt(doc.discount_amount) - previous, 0) + value


def on_submit(doc, method=None):
	for d in doc.items:
		p = d.get("foundry_pattern")
		if not p:
			continue
		already = frappe.db.get_value("Foundry Pattern", p, ["recovered", "recovered_invoice"], as_dict=True)
		if already and already.recovered and already.recovered_invoice != doc.name:
			frappe.throw(_("Pattern {0} cost was already recovered in {1}. Remove that line.").format(p, already.recovered_invoice))
		frappe.db.set_value("Foundry Pattern", p, {"recovered": 1, "recovered_invoice": doc.name})


def on_cancel(doc, method=None):
	for d in doc.items:
		if d.get("foundry_pattern"):
			frappe.db.set_value("Foundry Pattern", d.foundry_pattern, {"recovered": 0, "recovered_invoice": None})
