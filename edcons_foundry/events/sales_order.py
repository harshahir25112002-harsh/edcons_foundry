"""Sales Order → pattern check (reserve it, or raise a pattern request), production planning and
the customer's own metal."""

import frappe
from frappe import _
from frappe.utils import cint, flt, nowdate

from edcons_foundry.utils.foundry import get_settings, log_activity, notify


def on_submit(doc, method=None):
	reserve_patterns(doc)
	log_activity("Sales", _("Sales Order {0} from {1}: {2} line(s)").format(doc.name, doc.customer_name or doc.customer, len(doc.items)), doc, "Sales Order: pattern check")


def on_cancel(doc, method=None):
	release_patterns(doc.name)


def is_casting(item_code):
	return cint(frappe.db.get_value("Item", item_code, "is_casting"))


def find_pattern(item_code, customer=None):
	"""Best pattern for an item: the customer's own first, then ours; usable ones first."""
	rows = frappe.get_all(
		"Foundry Pattern",
		filters={"item_code": item_code, "status": ["!=", "Scrapped"]},
		fields=["name", "status", "customer", "reserved_for"],
		order_by="creation asc",
	)
	order = {"Available": 0, "Reserved": 1, "Under Repair": 2, "To Make": 3, "To Buy": 3}

	def rank(p):
		return (0 if p.customer == customer else (1 if not p.customer else 2), order.get(p.status, 9))

	rows = [p for p in rows if not p.customer or p.customer == customer]
	return sorted(rows, key=rank)[0] if rows else None


def reserve_patterns(so):
	items = [(d.item_code, d.name) for d in so.items] + [(d.item_code, None) for d in so.get("packed_items") or []]
	done = {}
	for item_code, so_item in items:
		if not is_casting(item_code):
			continue
		if item_code in done:
			name, text = done[item_code]
		else:
			p = find_pattern(item_code, so.customer)
			if p and p.status == "Available":
				frappe.db.set_value("Foundry Pattern", p.name, {"status": "Reserved", "reserved_for": so.name, "reserved_on": nowdate()})
				name, text = p.name, _("Reserved")
			elif p and p.status == "Reserved":
				name = p.name
				text = _("Reserved") if p.reserved_for == so.name else _("Shared with {0}").format(p.reserved_for)
			elif p:
				name, text = p.name, _(p.status)
			else:
				req = frappe.get_doc(
					{
						"doctype": "Foundry Pattern",
						"item_code": item_code,
						"customer": so.customer,
						"status": "To Make",
						"requested_by_order": so.name,
						"recover_from_customer": 1,
						"notes": _("Requested automatically by Sales Order {0}: no pattern existed. Make or buy it, enter the cost, then set Status = Available.").format(so.name),
					}
				)
				req.flags.ignore_permissions = True
				req.insert()
				name, text = req.name, _("Requested (to make)")
				notify(
					["Manufacturing Manager", "Foundry Supervisor"],
					_("No pattern for {0} (Sales Order {1}). Pattern request {2} raised: make or buy it.").format(item_code, so.name, req.name),
					req,
					"Pattern request raised",
				)
			done[item_code] = (name, text)
		if so_item:
			frappe.db.set_value("Sales Order Item", so_item, {"foundry_pattern": name, "pattern_status": text}, update_modified=False)


def release_patterns(so_name):
	for p in frappe.get_all("Foundry Pattern", filters={"reserved_for": so_name}, pluck="name"):
		frappe.db.set_value("Foundry Pattern", p, {"status": "Available", "reserved_for": None, "reserved_on": None})


# ------------------------------------------------------------------ buttons on the Sales Order
@frappe.whitelist()
def plan_production(sales_order):
	"""Make a Production Plan for this order (one line per order line, with marking and pattern; the
	hidden casting BOMs are made first). Submitting it creates the Work Orders."""
	so = frappe.get_doc("Sales Order", sales_order)
	so.check_permission("read")
	if so.docstatus != 1:
		frappe.throw(_("Submit the Sales Order first"))
	existing = frappe.db.sql(
		"""select pp.name from `tabProduction Plan` pp join `tabProduction Plan Sales Order` s on s.parent = pp.name
		where s.sales_order = %s and pp.docstatus < 2 limit 1""",
		so.name,
	)
	if existing:
		return existing[0][0]
	from edcons_foundry.events.item import ensure_casting_bom

	for row in list(so.items) + list(so.get("packed_items") or []):
		if is_casting(row.item_code):
			ensure_casting_bom(frappe.get_doc("Item", row.item_code))
	s = get_settings()
	pp = frappe.new_doc("Production Plan")
	pp.company = so.company
	pp.posting_date = nowdate()
	pp.get_items_from = "Sales Order"
	pp.append(
		"sales_orders",
		{"sales_order": so.name, "sales_order_date": so.transaction_date, "customer": so.customer, "grand_total": so.grand_total},
	)
	pp.get_items()
	if not pp.get("po_items"):
		frappe.throw(_("No casting in this order. On each casting Item tick Is Casting and enter the Casting Material and Casting Weight (kg)."))
	for row in pp.po_items:
		row.warehouse = s.wip_warehouse
	pp.flags.ignore_permissions = True
	pp.insert()
	return pp.name


@frappe.whitelist()
def receive_customer_material(sales_order):
	"""A new Material Receipt into this customer's own store (made if missing), with QC required."""
	so = frappe.get_doc("Sales Order", sales_order)
	so.check_permission("read")
	s = get_settings()
	wh = customer_store(so.customer, so.company)
	se = frappe.new_doc("Stock Entry")
	se.purpose = "Material Receipt"
	se.stock_entry_type = "Material Receipt"
	se.company = so.company
	se.foundry_customer = so.customer
	se.foundry_sales_order = so.name
	se.inspection_required = 1
	se.to_warehouse = wh
	se.remarks = _("Metal supplied by {0} for Sales Order {1}").format(so.customer_name or so.customer, so.name)
	rate = flt(so.get("customer_metal_rate")) or flt(s.customer_metal_rate)
	for item in filter(None, (s.di_return_item,)):
		se.append("items", {"item_code": item, "qty": 0, "t_warehouse": wh, "basic_rate": rate, "set_basic_rate_manually": 1})
	return se.as_dict()


def customer_store(customer, company):
	s = get_settings()
	name = frappe.db.get_value("Warehouse", {"foundry_customer": customer, "company": company}, "name")
	if name:
		return name
	parent = s.customer_material_warehouse
	if not parent:
		frappe.throw(_("Set the Customer Material Store (group) in Foundry Settings"))
	if not frappe.db.get_value("Warehouse", parent, "is_group"):
		frappe.db.set_value("Warehouse", parent, "is_group", 1)
	wh = frappe.get_doc(
		{
			"doctype": "Warehouse",
			"warehouse_name": _("Customer Material - {0}").format(frappe.db.get_value("Customer", customer, "customer_name") or customer)[:120],
			"company": company,
			"parent_warehouse": parent,
			"foundry_customer": customer,
		}
	)
	wh.flags.ignore_permissions = True
	wh.insert()
	return wh.name
