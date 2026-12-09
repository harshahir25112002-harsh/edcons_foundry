"""Shared engine for EDCONS Foundry.

Everything that posts stock, works out labour pay, writes the activity feed or sends an alert
goes through here, so every screen behaves the same way.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime, nowdate

FINISHING_OPS = ["Shot Blasting", "Grinding", "Welding", "Heat Treatment", "Painting"]
LOT_STATUSES = ["Poured", "Shaken Out", "In Finishing", "Final QC", "Approved", "Blocked", "Packed", "Dispatched"]


# ---------------------------------------------------------------- settings
def get_settings():
	return frappe.get_cached_doc("Foundry Settings")


def default_company():
	s = get_settings()
	return s.company or frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
		"Global Defaults", "default_company"
	)


def require(value, label):
	if not value:
		frappe.throw(_("Please set {0} in Foundry Settings").format(frappe.bold(label)))
	return value


def liquid_item_for(material):
	s = get_settings()
	return require(s.liquid_ci_item if material == "CI" else s.liquid_di_item, _("Liquid Metal item"))


def return_item_for(material):
	s = get_settings()
	return require(s.ci_return_item if material == "CI" else s.di_return_item, _("Return Metal item"))


def item_route(item_code):
	"""Finishing steps for an item: the item's own list, else the default in Foundry Settings."""
	text = frappe.db.get_value("Item", item_code, "finishing_route") or get_settings().lot_route or ""
	steps = []
	for line in text.replace("\\n", "\n").replace(",", "\n").split("\n"):
		line = line.strip()
		match = next((op for op in FINISHING_OPS if op.lower() == line.lower()), None)
		if match and match not in steps:
			steps.append(match)
	return steps


def casting_weight(item_code):
	return flt(frappe.db.get_value("Item", item_code, "book_weight"))


def pour_weight_per_piece(item_code):
	w = frappe.db.get_value("Item", item_code, ["book_weight", "pour_weight"], as_dict=True) or {}
	return flt(w.get("pour_weight")) or flt(w.get("book_weight")) * (flt(get_settings().pour_factor) or 1.35)


# ---------------------------------------------------------------- stock
def valuation_rate(item_code, warehouse=None):
	rate = 0
	if warehouse:
		rate = frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "valuation_rate")
	if not rate:
		rate = frappe.db.get_value("Item", item_code, "valuation_rate")
	if not rate:
		rate = frappe.db.get_value("Item Price", {"item_code": item_code, "buying": 1}, "price_list_rate")
	return flt(rate)


def stock_qty(item_code, warehouse):
	if not (item_code and warehouse):
		return 0
	return flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"))


def make_stock_entry(ref_doc, purpose, items, posting_date=None, remarks=None, step=None):
	"""Create and submit a Stock Entry linked back to the foundry document.

	purpose: Material Issue / Material Receipt / Material Transfer / Repack.
	items: dicts with item_code, qty, s_warehouse / t_warehouse, optional basic_rate, foundry_heat,
	is_finished_item (Repack: the one item that is made).
	"""
	items = [i for i in items if flt(i.get("qty")) > 0]
	if not items:
		return None
	se = frappe.new_doc("Stock Entry")
	se.purpose = purpose
	se.stock_entry_type = purpose
	se.company = ref_doc.get("company") or default_company()
	se.set_posting_time = 1
	se.posting_date = posting_date or ref_doc.get("posting_date") or nowdate()
	_link(se, ref_doc, step)
	se.remarks = remarks or _("Made by {0} {1}").format(_(ref_doc.doctype), ref_doc.name)
	for row in items:
		d = {
			"item_code": row["item_code"],
			"qty": flt(row["qty"], 3),
			"s_warehouse": row.get("s_warehouse"),
			"t_warehouse": row.get("t_warehouse"),
			"foundry_heat": row.get("foundry_heat"),
		}
		if row.get("basic_rate"):
			d["basic_rate"] = flt(row["basic_rate"], 4)
			d["set_basic_rate_manually"] = 1
		if row.get("is_finished_item"):
			d["is_finished_item"] = 1
		if purpose == "Material Receipt" and not row.get("basic_rate"):
			d["allow_zero_valuation_rate"] = 1
		se.append("items", d)
	se.flags.ignore_permissions = True
	se.insert()
	se.submit()
	return se.name


def make_work_order_manufacture(ref_doc, work_order, good_qty, liquid_item, liquid_qty, wip_warehouse, posting_date=None, step=None, heat=None):
	"""Finish good castings against the Work Order with ERPNext's own Work Order helper, so the Work
	Order's produced qty and status move the standard way. The liquid metal used is set to the real
	figure from the shop floor."""
	from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry as wo_stock_entry

	s = get_settings()
	se = frappe.get_doc(wo_stock_entry(work_order, "Manufacture", good_qty))
	se.set_posting_time = 1
	se.posting_date = posting_date or nowdate()
	_link(se, ref_doc, step)
	production_item = frappe.db.get_value("Work Order", work_order, "production_item")
	fg = next(
		(r for r in se.items if r.item_code == production_item and not r.s_warehouse),
		None,
	)
	if not fg:
		frappe.throw(_("Could not prepare the finished castings line for Work Order {0}").format(work_order))
	fg_row = {k: v for k, v in fg.as_dict().items() if k not in ("name", "idx", "parent", "parentfield", "parenttype", "doctype", "creation", "modified", "owner", "modified_by", "docstatus")}
	fg_row.update({"qty": good_qty, "transfer_qty": good_qty, "t_warehouse": wip_warehouse, "s_warehouse": None, "foundry_heat": heat, "is_finished_item": 1})
	# exactly one liquid metal line, with the weight that really went into the good castings
	se.set("items", [])
	se.append("items", {"item_code": liquid_item, "qty": flt(liquid_qty, 3), "s_warehouse": s.melting_warehouse, "foundry_heat": heat})
	se.append("items", fg_row)
	se.remarks = _("Good castings from {0} {1}").format(_(ref_doc.doctype), ref_doc.name)
	se.flags.ignore_permissions = True
	se.insert()
	se.submit()
	return se.name


def _link(se, ref_doc, step=None):
	se.foundry_reference_doctype = ref_doc.doctype
	se.foundry_reference_name = ref_doc.name
	se.foundry_lot_step = step


def cancel_stock_entries(ref_doc, step=None):
	"""Cancel (newest first) the Stock Entries a foundry document made; only one step's if given."""
	filters = {"foundry_reference_doctype": ref_doc.doctype, "foundry_reference_name": ref_doc.name, "docstatus": 1}
	if step:
		filters["foundry_lot_step"] = step
	for name in frappe.get_all("Stock Entry", filters=filters, pluck="name", order_by="creation desc"):
		se = frappe.get_doc("Stock Entry", name)
		se.flags.ignore_permissions = True
		se.cancel()


def rejects_stock_rows(qty, item_code, book_weight, disposition, material, from_warehouse, heat=None):
	"""Stock rows that take rejected castings out of WIP: back to the Return Yard as return metal
	(Remelt), to scrap (Scrap) or out of stock (Dispose). Returns (purpose, rows) or (None, [])."""
	s = get_settings()
	qty = cint(qty)
	if qty <= 0:
		return None, []
	kg = flt(qty * flt(book_weight), 3)
	if disposition == "Dispose" or not kg:
		return "Material Issue", [{"item_code": item_code, "qty": qty, "s_warehouse": from_warehouse, "foundry_heat": heat}]
	target = s.scrap_item if disposition == "Scrap" and s.scrap_item else return_item_for(material)
	return "Repack", [
		{"item_code": item_code, "qty": qty, "s_warehouse": from_warehouse, "foundry_heat": heat},
		{"item_code": target, "qty": kg, "t_warehouse": s.return_warehouse, "is_finished_item": 1, "foundry_heat": heat},
	]


# ---------------------------------------------------------------- labour
def labour_defaults(operation):
	for r in get_settings().labour_rates or []:
		if r.operation == operation:
			return r
	return None


def set_labour(row, operation, pieces, kg):
	"""Fill pay basis, rate, qty and amount on a row that has worker_type / contractor / employee.
	Keeps what the user typed; only empty values are filled."""
	d = labour_defaults(operation)
	if d:
		if not row.get("labour_basis"):
			row.labour_basis = d.basis
		if not flt(row.get("labour_rate")):
			row.labour_rate = d.rate
		if not row.get("contractor") and not row.get("employee") and d.default_contractor and (row.get("worker_type") or "Contractor") == "Contractor":
			row.contractor = d.default_contractor
	if not row.get("labour_basis"):
		row.labour_basis = "Piece"
	if not flt(row.get("labour_qty")):
		row.labour_qty = flt(kg, 2) if row.labour_basis == "Kg" else (pieces if row.labour_basis == "Piece" else 0)
	has_worker = row.get("contractor") if (row.get("worker_type") or "Contractor") == "Contractor" else row.get("employee")
	row.labour_amount = flt(row.labour_qty) * flt(row.labour_rate) if has_worker else 0


def check_paid_rows_unchanged(doc, table):
	"""Paid labour lines cannot change any more (no double payment)."""
	if doc.is_new():
		return
	before = {r.name: r for r in (doc.get_doc_before_save() or frappe._dict()).get(table) or []}
	for row in doc.get(table):
		old = before.get(row.name)
		if old and old.paid:
			for f in ("labour_amount", "contractor", "employee", "worker_type"):
				if str(old.get(f) or "") != str(row.get(f) or ""):
					frappe.throw(_("Row {0}: labour is already paid through {1} {2}; it cannot change.").format(row.idx, old.payment_doctype, old.payment_ref))
			row.paid, row.payment_doctype, row.payment_ref = old.paid, old.payment_doctype, old.payment_ref


SUPERVISOR_ROLES = ("Foundry Supervisor", "Manufacturing Manager", "System Manager")


@frappe.whitelist()
def verify_labour(doctype, name):
	"""Supervisor verifies all labour lines of a Moulding Entry or Casting Lot."""
	if doctype not in ("Moulding Entry", "Casting Lot"):
		frappe.throw(_("Not allowed"))
	if not set(SUPERVISOR_ROLES) & set(frappe.get_roles()):
		frappe.throw(_("Only a Foundry Supervisor or Manufacturing Manager can verify labour"))
	doc = frappe.get_doc(doctype, name)
	table = "lines" if doctype == "Moulding Entry" else "operations"
	count = 0
	for row in doc.get(table):
		if flt(row.labour_amount) and not row.verified:
			frappe.db.set_value(row.doctype, row.name, "verified", 1, update_modified=False)
			count += 1
	doc.db_set({"labour_verified": 1, "verified_by": frappe.session.user})
	return count


# ---------------------------------------------------------------- activity feed + alerts
def log_activity(activity_type, message, ref_doc=None, rule=None):
	try:
		frappe.get_doc(
			{
				"doctype": "Foundry Activity",
				"activity_time": now_datetime(),
				"activity_type": activity_type,
				"message": message,
				"reference_doctype": ref_doc.doctype if ref_doc else None,
				"reference_name": ref_doc.name if ref_doc else None,
				"rule": rule,
			}
		).insert(ignore_permissions=True)
		frappe.publish_realtime("foundry_activity", {"type": activity_type, "message": message, "rule": rule}, after_commit=True)
	except Exception:
		frappe.log_error(title="Foundry activity log failed")


def users_with_role(role):
	return frappe.get_all("Has Role", filters={"role": role, "parenttype": "User"}, pluck="parent", distinct=True)


def notify(roles, subject, ref_doc=None, rule=None):
	"""Bell notification to every enabled user with any of the roles, plus an activity feed entry."""
	if isinstance(roles, str):
		roles = [roles]
	users = set()
	for r in roles:
		users.update(users_with_role(r))
	enabled = set(frappe.get_all("User", filters={"enabled": 1, "name": ["in", list(users) or [""]]}, pluck="name"))
	for u in enabled - {"Administrator", "Guest"}:
		try:
			frappe.get_doc(
				{
					"doctype": "Notification Log",
					"for_user": u,
					"type": "Alert",
					"subject": subject,
					"document_type": ref_doc.doctype if ref_doc else None,
					"document_name": ref_doc.name if ref_doc else None,
				}
			).insert(ignore_permissions=True)
		except Exception:
			frappe.log_error(title="Foundry notification failed")
	log_activity("Alert", subject, ref_doc, rule)


# ---------------------------------------------------------------- work orders and patterns
def bump(doctype, name, field, delta):
	if not (name and delta):
		return
	cur = flt(frappe.db.get_value(doctype, name, field))
	frappe.db.set_value(doctype, name, field, max(cur + flt(delta), 0), update_modified=False)


def check_against_grade(grade, chem):
	"""Deviations of a spectro result from the Metal Grade limits (list of text)."""
	if not grade:
		return []
	g = frappe.get_cached_doc("Metal Grade", grade)
	issues = []

	def rng(label, val, lo, hi):
		val = flt(val)
		if not val:
			return
		if flt(lo) and val < flt(lo):
			issues.append(_("{0} {1} below {2}").format(label, round(val, 3), lo))
		if flt(hi) and val > flt(hi):
			issues.append(_("{0} {1} above {2}").format(label, round(val, 3), hi))

	rng("C", chem.get("c"), g.c_min, g.c_max)
	rng("Si", chem.get("si"), g.si_min, g.si_max)
	rng("Mn", chem.get("mn"), 0, g.mn_max)
	rng("P", chem.get("p"), 0, g.p_max)
	rng("S", chem.get("s"), 0, g.s_max)
	rng("Mg", chem.get("mg"), g.mg_min, g.mg_max)
	rng("CE", chem.get("ce"), g.ce_min, g.ce_max)
	return issues
