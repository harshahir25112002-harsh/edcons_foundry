"""One-time and every-migrate setup. Every step is idempotent: it only creates what is missing
and never overwrites values the user has changed."""

import json

import frappe
from frappe import _
from frappe.utils import cint

from edcons_foundry.utils.gst import backfill_hsn, ensure_hsn_code

APP_ICON_LABEL = "EDCONS Foundry"
WORKSPACE = "Foundry"
MODULES = ("Foundry Masters", "Foundry Production")
OLD_MODULES = ("Foundry Quality", "Foundry Maintenance")
KEEP_REPORTS = {"Lot Tracker", "Heat Yield and Variance", "Foundry Profitability", "Rejection Analysis", "Labour Register"}
KEEP_PRINT_FORMATS = {"Casting Lot Label", "Casting Lot Certificate"}
KEEP_PAGES = {"foundry-command-centre"}

# ------------------------------------------------------------------ seed data
ITEM_GROUPS = [
	("Raw Material", None),
	("Primary RM", "Raw Material"),
	("Ferro Alloys", "Raw Material"),
	("Secondary RM", "Raw Material"),
	("Foundry Return", "Raw Material"),
	("Liquid Metal", "Raw Material"),
	("Foundry Consumables", None),
	("Finishing Consumables", None),
	("Packing Materials", None),
	("Finished Castings", None),
	("Manhole Covers and Frames", "Finished Castings"),
	("Gratings", "Finished Castings"),
	("Pipe Fittings", "Finished Castings"),
	("Engineering Castings", "Finished Castings"),
	("Scrap and Rejection", None),
	("Foundry Services", None),
]

# Foundry Settings field -> warehouse name (company abbreviation is added)
WAREHOUSES = [
	("rm_warehouse", "Raw Material Store", 0),
	("rejected_warehouse", "Rejected Material Store", 0),
	("customer_material_warehouse", "Customer Material Store", 1),
	("melting_warehouse", "Melting Shop", 0),
	("wip_warehouse", "WIP - Castings", 0),
	("fg_warehouse", "Finished Goods Store", 0),
	("return_warehouse", "Foundry Return Yard", 0),
]

# Foundry Settings field -> (item code, name, group, stock item, valuation rate, HSN/SAC, description)
ITEMS = [
	("liquid_di_item", "LIQUID METAL DI", "Liquid Metal - DI", "Liquid Metal", 1, 0, "72011000", "Molten ductile iron from a heat (inside the Melting Shop only)"),
	("liquid_ci_item", "LIQUID METAL CI", "Liquid Metal - CI", "Liquid Metal", 1, 0, "72011000", "Molten grey iron from a heat (inside the Melting Shop only)"),
	("di_return_item", "DI RETURN", "DI Return Metal", "Foundry Return", 1, 41.5, "72041000", "Runners, risers, ladle leftover and remelted DI rejections"),
	("ci_return_item", "CI RETURN", "CI Return Metal", "Foundry Return", 1, 38, "72041000", "Runners, risers, ladle leftover and remelted CI rejections"),
	("scrap_item", "FOUNDRY SCRAP", "Foundry Scrap (for sale)", "Scrap and Rejection", 1, 30, "72041000", "Rejected castings sold as scrap"),
	("new_sand_item", "NEW SAND", "New Silica Sand", "Foundry Consumables", 1, 2.5, "25051011", "New sand for green sand preparation"),
	("bentonite_item", "BENTONITE", "Bentonite", "Foundry Consumables", 1, 9, "25081010", "Binder for green sand"),
	("coal_dust_item", "COAL DUST", "Coal Dust", "Foundry Consumables", 1, 14, "27011920", "Additive for green sand"),
	("pattern_charge_item", "PATTERN CHARGES", "Pattern Charges", "Foundry Services", 0, 0, "84803000", "Pattern cost recovered from the customer"),
	("labour_item", "LABOUR CHARGES", "Foundry Labour Charges", "Foundry Services", 0, 0, "998898", "Contract labour (moulding, pouring, fettling, painting ...)"),
]

# Typical ductile and grey iron limits [ASSUMED – confirm with client QA]
METAL_GRADES = [
	{
		"grade_name": "GJS-500-7",
		"material": "DI",
		"standard": "IS 1865 / EN 1563",
		"c_min": 3.4, "c_max": 3.8, "si_min": 2.2, "si_max": 2.8, "mn_max": 0.4, "p_max": 0.05, "s_max": 0.02,
		"mg_min": 0.03, "mg_max": 0.06, "ce_min": 4.2, "ce_max": 4.6,
		"uts_min": 500, "proof_min": 320, "elongation_min": 7, "hardness_min": 170, "hardness_max": 230,
		"nodularity_min": 80, "tapping_temp_min": 1480, "tapping_temp_max": 1540, "pouring_temp_min": 1360,
	},
	{
		"grade_name": "GJS-400-15",
		"material": "DI",
		"standard": "IS 1865 / EN 1563",
		"c_min": 3.4, "c_max": 3.85, "si_min": 2.3, "si_max": 2.9, "mn_max": 0.3, "p_max": 0.05, "s_max": 0.02,
		"mg_min": 0.03, "mg_max": 0.06, "ce_min": 4.2, "ce_max": 4.65,
		"uts_min": 400, "proof_min": 250, "elongation_min": 15, "hardness_min": 130, "hardness_max": 180,
		"nodularity_min": 85, "tapping_temp_min": 1480, "tapping_temp_max": 1540, "pouring_temp_min": 1360,
	},
	{
		"grade_name": "FG 260",
		"material": "CI",
		"standard": "IS 210",
		"c_min": 3.1, "c_max": 3.5, "si_min": 1.8, "si_max": 2.4, "mn_max": 0.8, "p_max": 0.2, "s_max": 0.12,
		"ce_min": 3.8, "ce_max": 4.2, "uts_min": 260, "hardness_min": 180, "hardness_max": 240,
		"tapping_temp_min": 1420, "tapping_temp_max": 1500, "pouring_temp_min": 1330,
	},
]

# furnaces are standard Workstations ticked "Is Furnace"
FURNACES = [
	("IF-1000", "Induction", 1000),
	("IF-400", "Induction", 400),
	("Cupola", "Cupola", 3000),
]

DEFECTS = [
	("Blow Hole", "Moulding"), ("Sand Inclusion", "Moulding"), ("Sand Fall", "Moulding"), ("Mismatch", "Moulding"),
	("Swell", "Moulding"), ("Scab", "Moulding"), ("Crush", "Moulding"), ("Shrinkage", "Melting"),
	("Slag Inclusion", "Melting"), ("Low Nodularity", "Melting"), ("Hard Spot / Chill", "Melting"),
	("Cold Shut", "Pouring"), ("Misrun", "Pouring"), ("Short Pour", "Pouring"), ("Core Shift", "Core"),
	("Core Broken", "Core"), ("Crack", "Finishing"), ("Grinding Damage", "Finishing"), ("Broken", "Finishing"),
	("Under Weight", "Dimensional"), ("Over Weight", "Dimensional"), ("Dimension Out", "Dimensional"),
	("Rocking / Fitment", "Dimensional"), ("Marking Missing", "Other"), ("Load Test Failure", "Other"),
]

# (operation, pay basis, rate) [ASSUMED – typical contract rates, the client sets the real ones]
LABOUR_RATES = [
	("Moulding", "Piece", 12),
	("Pouring", "Kg", 0.5),
	("Shakeout", "Kg", 0.3),
	("Shot Blasting", "Kg", 0.6),
	("Grinding", "Piece", 6),
	("Welding", "Piece", 15),
	("Heat Treatment", "Kg", 1.5),
	("Painting", "Piece", 3),
	("Final QC", "Day", 600),
	("Packing", "Piece", 1),
]

NCR_PROCEDURE = "Casting Load Test Failure"
SUPERVISOR_ROLE = "Foundry Supervisor"


# ------------------------------------------------------------------ entry points
def after_install():
	run_setup()
	first_time_settings()


def after_migrate():
	run_setup()


@frappe.whitelist()
def run_setup():
	"""Create every missing master. Safe to run again (button on Foundry Settings)."""
	if frappe.session.user not in ("Administrator",) and frappe.flags.in_request:
		frappe.only_for("System Manager")
	steps = [
		remove_obsolete,
		make_role,
		make_item_groups,
		make_metal_grades,
		make_defects,
		make_quality_procedure,
		make_salary_component,
		make_company_masters,
		hide_bom_screens,
		backfill_hsn,
		setup_desktop,
	]
	for step in steps:
		try:
			step()
		except Exception:
			frappe.log_error(title=f"EDCONS Foundry setup: {step.__name__}")
	frappe.db.commit()
	return _("Foundry setup complete")


def first_time_settings():
	"""Standard ERPNext settings the foundry flow relies on. Only on install, so a later change by the
	client is kept. [ASSUMED] auto re-order on, 20% over-production allowed for moulding extras."""
	try:
		frappe.db.set_single_value("Stock Settings", "auto_indent", 1)
		meta = frappe.get_meta("Manufacturing Settings")
		if meta.has_field("overproduction_percentage_for_work_order"):
			frappe.db.set_single_value("Manufacturing Settings", "overproduction_percentage_for_work_order", 20)
		frappe.db.commit()
	except Exception:
		frappe.log_error(title="EDCONS Foundry: first-time settings")


def _insert(doc):
	d = frappe.get_doc(doc)
	d.flags.ignore_permissions = True
	d.flags.ignore_mandatory = True
	d.insert()
	return d


# ------------------------------------------------------------------ clean-up of the old 63-doctype design
def remove_obsolete():
	"""Custom fields, reports, pages and print formats of the old design go away; data tables stay."""
	path = frappe.get_app_path("edcons_foundry", "fixtures", "custom_field.json")
	with open(path, encoding="utf-8") as f:
		keep_fields = {d["name"] for d in json.load(f)}
	for name in frappe.get_all("Custom Field", filters={"module": ["in", MODULES + OLD_MODULES]}, pluck="name"):
		if name not in keep_fields:
			frappe.delete_doc("Custom Field", name, ignore_permissions=True, force=True)

	for doctype, keep in (("Report", KEEP_REPORTS), ("Print Format", KEEP_PRINT_FORMATS), ("Page", KEEP_PAGES)):
		for name in frappe.get_all(doctype, filters={"module": ["in", MODULES + OLD_MODULES]}, pluck="name"):
			if name not in keep:
				frappe.delete_doc(doctype, name, ignore_permissions=True, force=True, ignore_missing=True)
	for name in frappe.get_all("Workspace", filters={"module": ["in", OLD_MODULES]}, pluck="name"):
		frappe.delete_doc("Workspace", name, ignore_permissions=True, force=True, ignore_missing=True)

	for module in OLD_MODULES:
		if frappe.db.exists("Module Def", module) and not frappe.db.exists("DocType", {"module": module}):
			frappe.delete_doc("Module Def", module, ignore_permissions=True, force=True)


# ------------------------------------------------------------------ screens without BOM
# ERPNext's Production Plan and Work Order need a BOM, so the system keeps a one-line BOM per casting in
# the background (events/item.py). The client never sees it: these parts of the standard screens are
# hidden with standard Property Setters (Customize Form), together with the sub-assembly, material
# planning, operations and job card parts the foundry does not use.
HIDE_FIELDS = {
	"Production Plan": ["sub_assemblies_tab", "raw_material_tab"],
	"Production Plan Item": ["bom_no", "include_exploded_items"],
	"Work Order": [
		"bom_no",
		"use_multi_level_bom",
		"operations_section",
		"transfer_material_against",
		"operations",
		"section_break_ndpq",
		"required_items",
		"section_break_22",
		"job_card_tab",
		"material_request_tab",
	],
}


def hide_bom_screens():
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	for doctype, fields in HIDE_FIELDS.items():
		meta = frappe.get_meta(doctype)
		for fieldname in fields:
			df = meta.get_field(fieldname)
			if not df:
				continue
			for prop, value in (("hidden", 1), ("in_list_view", 0)):
				if prop == "in_list_view" and not df.get("in_list_view"):
					continue
				if cint(df.get(prop)) == value:
					continue
				try:
					make_property_setter(doctype, fieldname, prop, value, "Check", validate_fields_for_doctype=False)
				except Exception:
					frappe.log_error(title=f"EDCONS Foundry: hide {doctype}.{fieldname}")
		frappe.clear_cache(doctype=doctype)


# ------------------------------------------------------------------ masters
def make_role():
	if not frappe.db.exists("Role", SUPERVISOR_ROLE):
		_insert({"doctype": "Role", "role_name": SUPERVISOR_ROLE, "desk_access": 1})


def make_item_groups():
	root = frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ["in", ["", None]]}, "name") or "All Item Groups"
	parents = {p for _n, p in ITEM_GROUPS if p}
	for name, parent in ITEM_GROUPS:
		if frappe.db.exists("Item Group", name):
			continue
		_insert({"doctype": "Item Group", "item_group_name": name, "parent_item_group": parent or root, "is_group": 1 if name in parents else 0})
	for parent in parents:
		if not frappe.db.get_value("Item Group", parent, "is_group"):
			frappe.db.set_value("Item Group", parent, "is_group", 1)


def make_metal_grades():
	for g in METAL_GRADES:
		if not frappe.db.exists("Metal Grade", g["grade_name"]):
			_insert({"doctype": "Metal Grade", **g})


def make_defects():
	for name, cat in DEFECTS:
		if not frappe.db.exists("Casting Defect", name):
			_insert({"doctype": "Casting Defect", "defect_name": name, "category": cat})


def make_quality_procedure():
	"""A failed load test raises a standard Non Conformance (NCR) under this procedure."""
	if frappe.db.exists("DocType", "Quality Procedure") and not frappe.db.exists("Quality Procedure", NCR_PROCEDURE):
		_insert({"doctype": "Quality Procedure", "quality_procedure_name": NCR_PROCEDURE})


def make_salary_component():
	"""Piece-rate pay for employees goes through payroll as Additional Salary (only when HRMS is installed)."""
	if not frappe.db.exists("DocType", "Salary Component"):
		return
	name = frappe.db.get_single_value("Foundry Settings", "labour_salary_component") or "Foundry Piece Rate"
	if not frappe.db.exists("Salary Component", name):
		_insert(
			{
				"doctype": "Salary Component",
				"salary_component": name,
				"salary_component_abbr": "FPR",
				"type": "Earning",
				"description": _("Piece / kg / hour rate pay from the foundry shop floor"),
			}
		)


def make_company_masters():
	"""Warehouses, foundry items, furnaces, labour rates and Foundry Settings defaults. Needs a Company."""
	settings = frappe.get_doc("Foundry Settings")
	company = settings.company or frappe.db.get_single_value("Global Defaults", "default_company")
	if not company or not frappe.db.exists("Company", company):
		company = frappe.db.get_value("Company", {}, "name")
	if not company:
		return  # setup wizard not done yet; runs again on next migrate or from the Settings button
	abbr = frappe.get_cached_value("Company", company, "abbr")
	changed = False
	if not settings.company:
		settings.company = company
		changed = True

	root = frappe.db.get_value("Warehouse", {"company": company, "is_group": 1, "parent_warehouse": ["in", ["", None]]}, "name")
	for field, wh_name, is_group in WAREHOUSES:
		full = f"{wh_name} - {abbr}"
		if not frappe.db.exists("Warehouse", full):
			_insert({"doctype": "Warehouse", "warehouse_name": wh_name, "company": company, "parent_warehouse": root, "is_group": is_group})
		if not settings.get(field):
			settings.set(field, full)
			changed = True

	uom = "Kg" if frappe.db.exists("UOM", "Kg") else "Nos"
	for field, code, name, group, is_stock, rate, hsn, desc in ITEMS:
		if not frappe.db.exists("Item", code):
			ensure_hsn_code(hsn)
			item = {
				"doctype": "Item",
				"item_code": code,
				"item_name": name,
				"item_group": group,
				"stock_uom": uom if is_stock else "Nos",
				"is_stock_item": is_stock,
				"include_item_in_manufacturing": 1 if is_stock else 0,
				"is_sales_item": 1 if code in ("PATTERN CHARGES", "FOUNDRY SCRAP") else 0,
				"is_purchase_item": 1 if code in ("LABOUR CHARGES", "NEW SAND", "BENTONITE", "COAL DUST") else 0,
				"valuation_rate": rate,
				"description": desc,
			}
			if frappe.get_meta("Item").has_field("gst_hsn_code"):
				item["gst_hsn_code"] = hsn
			_insert(item)
		if not settings.get(field):
			settings.set(field, code)
			changed = True

	for name, ftype, cap in FURNACES:
		if not frappe.db.exists("Workstation", name):
			_insert(
				{
					"doctype": "Workstation",
					"workstation_name": name,
					"production_capacity": 1,
					"is_furnace": 1,
					"furnace_type": ftype,
					"melting_capacity_kg": cap,
				}
			)

	if not settings.labour_rates:
		for op, basis, rate in LABOUR_RATES:
			settings.append("labour_rates", {"operation": op, "basis": basis, "rate": rate, "worker_type": "Contractor"})
		changed = True

	if changed:
		settings.flags.ignore_permissions = True
		settings.flags.ignore_mandatory = True
		settings.save()


def setup_desktop():
	"""One desktop icon, "EDCONS Foundry", that opens the Foundry workspace (every form, report and the
	Command Centre on one page). Frappe v16 also generates an icon per public workspace; that one is
	hidden so the desktop shows a single foundry icon. Does nothing on versions without Desktop Icon."""
	if not frappe.db.exists("DocType", "Desktop Icon"):
		return
	meta = frappe.get_meta("Desktop Icon")
	values = {
		"label": APP_ICON_LABEL,
		"icon_type": "App",
		"link_type": "External",
		"link": f"/app/{frappe.scrub(WORKSPACE).replace('_', '-')}",
		"logo_url": "/assets/edcons_foundry/images/foundry.svg",
		"app": "edcons_foundry",
		"hidden": 0,
		"standard": 1,
		"idx": 1,
	}
	values = {k: v for k, v in values.items() if meta.has_field(k) or k == "label"}
	name = frappe.db.get_value("Desktop Icon", {"icon_type": "App", "app": "edcons_foundry"}, "name") or (
		APP_ICON_LABEL if frappe.db.exists("Desktop Icon", APP_ICON_LABEL) else None
	)
	if name:
		frappe.db.set_value("Desktop Icon", name, {k: v for k, v in values.items() if k != "label"}, update_modified=False)
	else:
		icon = frappe.new_doc("Desktop Icon")
		icon.update(values)
		icon.flags.ignore_permissions = True
		icon.insert(ignore_links=True, ignore_if_duplicate=True)
		name = icon.name
	# the auto-generated workspace icon would be a second "Foundry" icon on the desktop
	for dup in frappe.get_all("Desktop Icon", filters={"icon_type": "Link", "link_to": WORKSPACE, "owner": ["!=", "Guest"]}, pluck="name"):
		frappe.db.set_value("Desktop Icon", dup, {"hidden": 1, "parent_icon": name} if meta.has_field("parent_icon") else {"hidden": 1}, update_modified=False)
	try:
		from frappe.desk.doctype.desktop_icon.desktop_icon import clear_every_users_desktop_icons

		clear_every_users_desktop_icons()
	except Exception:
		frappe.cache.delete_key("desktop_icons")
		frappe.cache.delete_key("bootinfo")
