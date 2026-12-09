"""Item → a casting gets its BOM (liquid metal per casting) by itself, so Production Plans and
Work Orders work without anybody making BOMs."""

import frappe
from frappe import _
from frappe.utils import flt

from edcons_foundry.utils.foundry import default_company, get_settings


def on_update(doc, method=None):
	if doc.get("is_casting") and doc.get("casting_material") and flt(doc.get("book_weight")):
		try:
			ensure_casting_bom(doc)
		except Exception:
			frappe.log_error(title=f"Casting BOM for {doc.name}")
			frappe.msgprint(_("Could not make the casting BOM for {0}; see Error Log").format(doc.name), indicator="orange", alert=True)


def ensure_casting_bom(item):
	s = get_settings()
	liquid = s.liquid_ci_item if item.get("casting_material") == "CI" else s.liquid_di_item
	if not liquid or not frappe.db.exists("Item", liquid):
		return None
	qty = round(flt(item.get("pour_weight")) or flt(item.get("book_weight")) * (flt(s.pour_factor) or 1.35), 3)
	bom = frappe.db.get_value("BOM", {"item": item.name, "is_default": 1, "is_active": 1, "docstatus": 1}, "name")
	if bom:
		current = frappe.db.get_value("BOM Item", {"parent": bom, "item_code": liquid}, "qty")
		if current is not None and abs(flt(current) - qty) < 0.01:
			return bom
	b = frappe.new_doc("BOM")
	b.item = item.name
	b.company = s.company or default_company()
	b.quantity = 1
	b.is_active = 1
	b.is_default = 1
	b.rm_cost_as_per = "Valuation Rate"
	b.append("items", {"item_code": liquid, "qty": qty})
	b.flags.ignore_permissions = True
	b.insert()
	b.submit()
	return b.name
