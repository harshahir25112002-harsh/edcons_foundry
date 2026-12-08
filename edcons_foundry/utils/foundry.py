"""Shared automation engine for EDCONS Foundry.

Everything that posts stock, writes the activity log, sends alerts or moves a heat
through its stages goes through here, so every document behaves the same way.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate, now_datetime, nowdate

STAGES = [
	"Charging",
	"Tapped",
	"Poured",
	"Shot Blasted",
	"Inspected",
	"In Finished Goods",
	"Dispatched",
]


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


def return_item_for(material):
	s = get_settings()
	return {
		"DI": s.di_return_item,
		"CI": s.ci_return_item,
		"MS": s.ms_return_item,
		"Steel": s.steel_return_item,
	}.get(material or "DI") or s.di_return_item


# ---------------------------------------------------------------- stock helpers
def valuation_rate(item_code, warehouse=None):
	rate = 0
	if warehouse:
		rate = frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "valuation_rate")
	if not rate:
		rate = frappe.db.get_value("Item", item_code, "valuation_rate")
	if not rate:
		rate = frappe.db.get_value("Item Price", {"item_code": item_code, "buying": 1}, "price_list_rate")
	return flt(rate)


def stock_qty(item_code, warehouse, posting_date=None):
	if not (item_code and warehouse):
		return 0
	from erpnext.stock.utils import get_stock_balance

	return flt(get_stock_balance(item_code, warehouse, posting_date or nowdate()))


def make_stock_entry(ref_doc, entry_type, items, posting_date=None, remarks=None, submit=True):
	"""Create (and submit) a Stock Entry linked back to the foundry document.

	items: list of dicts with item_code, qty, s_warehouse/t_warehouse, optional basic_rate,
	foundry_heat, is_finished_item (Repack).
	"""
	items = [i for i in items if flt(i.get("qty")) > 0]
	if not items:
		return None
	se = frappe.new_doc("Stock Entry")
	se.stock_entry_type = entry_type
	se.purpose = entry_type
	se.company = ref_doc.get("company") or default_company()
	se.set_posting_time = 1
	se.posting_date = posting_date or ref_doc.get("posting_date") or nowdate()
	se.foundry_reference_doctype = ref_doc.doctype
	se.foundry_reference_name = ref_doc.name
	se.remarks = remarks or _("Auto-created from {0} {1}").format(ref_doc.doctype, ref_doc.name)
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
		if entry_type == "Material Receipt" and not row.get("basic_rate"):
			d["allow_zero_valuation_rate"] = 1
		se.append("items", d)
	se.flags.ignore_permissions = True
	se.insert()
	if submit:
		se.submit()
	return se.name


def cancel_linked_stock_entries(ref_doc):
	for name in frappe.get_all(
		"Stock Entry",
		filters={
			"foundry_reference_doctype": ref_doc.doctype,
			"foundry_reference_name": ref_doc.name,
			"docstatus": 1,
		},
		pluck="name",
	):
		se = frappe.get_doc("Stock Entry", name)
		se.flags.ignore_permissions = True
		se.cancel()
	for name in frappe.get_all(
		"Stock Entry",
		filters={
			"foundry_reference_doctype": ref_doc.doctype,
			"foundry_reference_name": ref_doc.name,
			"docstatus": 0,
		},
		pluck="name",
	):
		frappe.delete_doc("Stock Entry", name, ignore_permissions=True)


def cancel_linked_docs(ref_doc, doctype):
	"""Cancel child documents (e.g. Casting Rejection) auto-created by ref_doc."""
	for name in frappe.get_all(
		doctype,
		filters={"reference_doctype": ref_doc.doctype, "reference_name": ref_doc.name, "docstatus": 1},
		pluck="name",
	):
		d = frappe.get_doc(doctype, name)
		d.flags.ignore_permissions = True
		d.cancel()


# ---------------------------------------------------------------- activity log + alerts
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
		frappe.publish_realtime(
			"foundry_activity",
			{"type": activity_type, "message": message, "rule": rule},
			after_commit=True,
		)
	except Exception:
		frappe.log_error(title="Foundry activity log failed")


def users_with_role(role):
	return frappe.get_all(
		"Has Role",
		filters={"role": role, "parenttype": "User"},
		pluck="parent",
		distinct=True,
	)


def notify(roles, subject, ref_doc=None, rule=None):
	"""In-app notification (bell) to every enabled user with any of the roles + activity log entry."""
	if isinstance(roles, str):
		roles = [roles]
	users = set()
	for r in roles:
		users.update(users_with_role(r))
	enabled = set(frappe.get_all("User", filters={"enabled": 1, "name": ["in", list(users) or [""]]}, pluck="name"))
	for u in enabled:
		if u in ("Administrator", "Guest"):
			continue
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
	log_activity("Alert", subject, ref_doc, rule)


# ---------------------------------------------------------------- heats
def heat_doctype(name):
	if not name:
		return None
	if frappe.db.exists("Foundry Heat", name):
		return "Foundry Heat"
	if frappe.db.exists("Cupola Heat", name):
		return "Cupola Heat"
	return None


def advance_stage(heat, stage):
	"""Move a heat forward to `stage` (never backwards)."""
	dt = heat_doctype(heat)
	if not dt:
		return
	current = frappe.db.get_value(dt, heat, "stage") or "Charging"
	if STAGES.index(stage) > STAGES.index(current):
		frappe.db.set_value(dt, heat, "stage", stage, update_modified=False)


def reset_stage(heat, stage):
	dt = heat_doctype(heat)
	if dt:
		frappe.db.set_value(dt, heat, "stage", stage, update_modified=False)


def refresh_heat_results(heat):
	"""Recalculate FAR, good, rejected, return metal, yield for a heat from submitted documents."""
	dt = heat_doctype(heat)
	if not dt:
		return
	doc = frappe.db.get_value(dt, heat, ["total_metallic"], as_dict=True)
	far = flt(
		frappe.db.sql(
			"""select sum(l.weight) from `tabFoundry Production Line` l
			join `tabFoundry Production Report` p on p.name = l.parent
			where p.docstatus = 1 and l.heat = %s""",
			heat,
		)[0][0]
	)
	knockout_rej = flt(
		frappe.db.sql(
			"""select sum(l.rejected_weight) from `tabFoundry Production Line` l
			join `tabFoundry Production Report` p on p.name = l.parent
			where p.docstatus = 1 and l.heat = %s""",
			heat,
		)[0][0]
	)
	later_rej = flt(
		frappe.db.sql(
			"""select sum(weight) from `tabCasting Rejection`
			where docstatus = 1 and heat = %s and stage != 'Knockout'""",
			heat,
		)[0][0]
	)
	rejected = knockout_rej + later_rej
	metallic = flt(doc.total_metallic)
	values = {
		"far_weight": far,
		"good_weight": max(far - rejected, 0),
		"yield_pct": (far / metallic * 100) if metallic else 0,
	}
	if dt == "Foundry Heat":
		loss = metallic * flt(get_settings().melting_loss_pct) / 100
		values.update(
			{
				"rejected_weight": rejected,
				"melting_loss_kg": loss if far else 0,
				"return_metal_kg": max(metallic - far - loss, 0) if far else 0,
				"rejection_pct": (rejected / far * 100) if far else 0,
			}
		)
	frappe.db.set_value(dt, heat, values, update_modified=False)


# ---------------------------------------------------------------- sand
SAND_FIELD_MAP = {
	"Moisture %": "moisture",
	"Green Compression Strength": "gcs",
	"Compactability %": "compactability",
	"Permeability": "permeability",
	"L.O.I %": "loi",
	"V.M %": "vm",
	"Active Clay %": "active_clay",
	"Total Clay %": "total_clay",
	"Mould Hardness": "mould_hardness",
	"Dry Mixing Time (s)": "dry_mixing_sec",
	"Wet Mixing Time (s)": "wet_mixing_sec",
	"AFS No": "afs_no",
}


def check_sand(spec, values):
	"""Compare a dict-like of sand results against a Sand Specification. Returns list of deviations."""
	if not spec:
		return []
	out = []
	for p in frappe.get_cached_doc("Sand Specification", spec).parameters:
		field = SAND_FIELD_MAP.get(p.parameter)
		if not field:
			continue
		val = flt(values.get(field))
		if not val:
			continue
		if flt(p.min_value) and val < flt(p.min_value):
			out.append(f"{p.parameter} {val} < {p.min_value}")
		if flt(p.max_value) and val > flt(p.max_value):
			out.append(f"{p.parameter} {val} > {p.max_value}")
	return out


# ---------------------------------------------------------------- maintenance
def next_due(last_done, frequency):
	"""Next due date for a PM frequency (PR 24 schedules)."""
	from frappe.utils import add_days, add_months

	if not last_done:
		return None
	days = {"Daily": 1, "Weekly": 7, "Bi-Weekly": 14}.get(frequency)
	if days:
		return add_days(last_done, days)
	months = {"Monthly": 1, "In Two Months": 2, "Quarterly": 3, "Half Yearly": 6, "Yearly": 12}.get(frequency)
	return add_months(last_done, months or 1)


# ---------------------------------------------------------------- misc
def item_weight(item_code):
	return flt(frappe.db.get_value("Item", item_code, "book_weight"))


def month_start(d):
	d = getdate(d)
	return d.replace(day=1)


# latest stage first: where each stage comes from (child table, parent, heat field)
STAGE_SOURCES = [
	("Dispatched", "Delivery Note Item", "Delivery Note", "foundry_heat"),
	("In Finished Goods", "Finishing Inspection Item", "Finishing Inspection", "heat"),
	("Inspected", "First Line Inspection Item", "First Line Inspection", "heat"),
	("Shot Blasted", "Shot Blast Line", "Shot Blast Log", "heat"),
	("Poured", "Foundry Production Line", "Foundry Production Report", "heat"),
]


def restore_stage(heat, exclude=None):
	"""After a cancel, put the heat back on the furthest stage its still-submitted documents prove.
	`exclude` is the document being cancelled."""
	dt = heat_doctype(heat)
	if not dt:
		return
	for stage, child, parent, field in STAGE_SOURCES:
		if frappe.db.sql(
			f"""select 1 from `tab{child}` c join `tab{parent}` p on p.name = c.parent
			where p.docstatus = 1 and c.{field} = %s and p.name != %s limit 1""",
			(heat, exclude or ""),
		):
			return reset_stage(heat, stage)
	reset_stage(heat, "Tapped" if frappe.db.get_value(dt, heat, "docstatus") == 1 else "Charging")


def restore_heats(doc, table, field="heat"):
	"""restore_stage + refresh_heat_results for every heat on a cancelled document."""
	for heat in {r.get(field) for r in doc.get(table) or [] if r.get(field)}:
		restore_stage(heat, exclude=doc.name)
		refresh_heat_results(heat)
