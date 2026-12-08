"""One-time and every-migrate setup. Every step is idempotent: it only creates what is missing
and never overwrites values the user has changed."""

import frappe
from frappe import _

from edcons_foundry.utils.gst import backfill_hsn

APP_ICON_LABEL = "EDCONS Foundry"
WORKSPACE = "Foundry"

# ------------------------------------------------------------------ seed data (from client sheets)
ITEM_GROUPS = [
	("Raw Material", None),
	("Primary RM", "Raw Material"),
	("Ferro Alloys", "Raw Material"),
	("Secondary RM", "Raw Material"),
	("Foundry Return", "Raw Material"),
	("Foundry Consumables", None),
	("Foundry Chemicals", None),
	("Finishing Consumables", None),
	("Production Consumables", None),
	("Packing Materials", None),
	("Repair and Maintenance Spares", None),
	("Laboratory Consumables", None),
	("Finished Castings", None),
	("Manhole Covers and Frames", "Finished Castings"),
	("Gratings", "Finished Castings"),
	("Pipe Fittings", "Finished Castings"),
	("Valves", "Finished Castings"),
	("Engineering Castings", "Finished Castings"),
	("Street Furniture", "Finished Castings"),
	("Export Castings", "Finished Castings"),
	("Trading Goods", None),
	("Scrap and Rejection", None),
]

WAREHOUSES = [
	("rm_warehouse", "Raw Material Store"),
	("consumable_warehouse", "Consumable and Spares Store"),
	("return_warehouse", "Foundry Return Yard"),
	("wip_cast_warehouse", "WIP - Cast Rough"),
	("wip_uf_warehouse", "WIP - Unfinished"),
	("fg_warehouse", "Finished Goods Store"),
]

RETURN_ITEMS = [
	("di_return_item", "DI RETURN", "DI Return Metal"),
	("ci_return_item", "CI RETURN", "CI Return Metal"),
	("ms_return_item", "MS RETURN", "MS Return Metal"),
	("steel_return_item", "OTHERS RETURN", "Others / Steel Return Metal"),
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

# PR 46 values (PR 32 differs; PR 32 kept as second spec) – client to confirm the current one
SAND_SPECS = {
	"FM Mould - PR 46": ("Machine Mould (FM)", "PR 46", [
		("Moisture %", 2.8, 3.6, "%"), ("Green Compression Strength", 1000, 1500, "g/cm²"),
		("Compactability %", 38, 45, "%"), ("Permeability", 155, 200, ""), ("L.O.I %", 5.5, 6.5, "%"),
		("V.M %", 2.8, 3.5, "%"), ("Active Clay %", 8, 10, "%"), ("Total Clay %", 0, 13, "%"),
		("Mould Hardness", 80, 0, "", "80 frame / 95 cover min"), ("Dry Mixing Time (s)", 10, 20, "s"),
		("Wet Mixing Time (s)", 120, 150, "s"),
	]),
	"FM Mould - PR 32": ("Machine Mould (FM)", "PR 32", [
		("Moisture %", 3.2, 3.8, "%"), ("Green Compression Strength", 1100, 1500, "g/cm²"),
		("Compactability %", 38, 42, "%"), ("Permeability", 155, 175, ""),
	]),
	"Hand Mould - PR 46": ("Hand Mould", "PR 46", [
		("Moisture %", 3.3, 4.5, "%"), ("Green Compression Strength", 500, 0, "g/cm²"),
		("Compactability %", 40, 55, "%"), ("Permeability", 150, 185, ""), ("L.O.I %", 5.5, 6.5, "%"),
		("V.M %", 2.8, 3.5, "%"), ("Active Clay %", 8, 12, "%"), ("Total Clay %", 15, 20, "%"),
		("Mould Hardness", 60, 0, "", "60 frame / 65 cover min"),
	]),
	"Hand Mould - PR 32": ("Hand Mould", "PR 32", [
		("Moisture %", 3.5, 5.5, "%"), ("Green Compression Strength", 700, 0, "g/cm²"),
		("Compactability %", 40, 55, "%"), ("Permeability", 150, 165, ""),
	]),
	"Return Sand": ("Return Sand", "PR 46", [
		("L.O.I %", 4.5, 5.0, "%"), ("Active Clay %", 5, 7, "%"), ("Total Clay %", 10, 12, "%"),
	]),
}

# PR 47
INOCULATION = [
	(25, 0.075, "A", "Blue"), (40, 0.12, "B", "Grey"), (50, 0.15, "C", "Black"), (60, 0.18, "D", "Yellow"),
	(70, 0.21, "E", "Pink"), (85, 0.27, "F", "Red"), (100, 0.30, "G", "White"),
]

# PR 31 – Production Maintenance Checklist (FM line), (task, frequency, times per day)
FM_DAILY = [
	("Remove extra sand from mould line", "3/Day", 3),
	("Clean sensors", "2/Day", 2),
	("Clean machine", "2/Day", 2),
	("Multipiston valve cleaning", "3/Day", 3),
	("Clean sand mixture", "2/Day", 2),
	("Remove sand from knockout", "1/Day", 1),
	("Remove sand from bucket elevator", "1/Day", 1),
	("Change heat number", "1/Day", 1),
]

# PR 24 – 21 machine sheets: machine -> [(frequency, [tasks])]
PM_TEMPLATES = {
	"VME Mixer": [
		("Weekly", ["Clean the machine", "Grease the bearings", "Check bolt tightness", "Check scraper blades adjustment",
			"Check pneumatic and water connection", "Oil level", "Check sensors"]),
		("Bi-Weekly", ["Setting and adjustment of RTC and load cell", "Setting and adjustment of water circuit", "Check power connection"]),
		("Yearly", ["Replace gear oil and oil seals", "Replace scraper blade", "Replace filters of dust collector", "Forced blower fan alignment"]),
	],
	"Knockout": [
		("Weekly", ["Clean the machine", "Grease the bearings", "Check bolt tightness", "Check V-belt tensioning"]),
		("Monthly", ["Check power connections"]),
	],
	"FM Moulding Machine": [
		("Weekly", ["Clean the machine", "Grease the bearings", "Check bolt tightness", "Check all cylinders ram",
			"Check hose tightness", "Check hydraulic oil level", "Check sensors"]),
		("Bi-Weekly", ["Bolster and stripper assembly", "Power connection"]),
		("In Two Months", ["HPP filter replacement"]),
		("Yearly", ["HPP heat exchanger and water pipeline cleaning", "Change oil seals"]),
	],
	"Shakeout": [
		("Weekly", ["Clean the machine", "Grease the bearings", "Check bolt tightness", "Check V-belt tensioning"]),
		("Monthly", ["Check power connections"]),
	],
	"Transfer Car": [
		("Weekly", ["Clean the machine", "Check brake adjustment", "Grease the bearing and chain", "Check bolt tightness", "Check sensors"]),
		("Yearly", ["Check line alignment", "Motor bearing greasing", "Check tie rod and rail clamp tightness"]),
	],
	"Polygonal Screen": [
		("Weekly", ["Clean the machine", "Check gear box oil level", "Dust collector bag cleaning"]),
		("Monthly", ["Check coupling condition opening the cover", "Check net condition for blockage",
			"Tighten control and power connection of motor", "Lubricate all bearings"]),
		("Yearly", ["Check coupling alignment", "Grease motor bearings", "Change key of gear box output shaft"]),
	],
	"Rope Hoist": [
		("Bi-Weekly", ["Clean the machine", "Check eye bolt tightness", "Check wires", "Check brakes", "Check rope tightness",
			"Oiling lifting hook and rope"]),
		("Monthly", ["Check current collector and power connections", "Check structural bolt tightness"]),
		("Yearly", ["Grease motor bearing"]),
	],
	"EOT Crane": [
		("Bi-Weekly", ["Clean the machine", "Check sensors", "Oiling lifting hook and rope", "Gear box oil level", "Line wheels", "Check brakes"]),
		("Monthly", ["Check current collector and power connections", "Check structural bolt tightness"]),
		("Yearly", ["Change gear oil and oil seals"]),
	],
	"Shot Blasting Machine": [
		("Weekly", ["Clean the machine", "Bucket belt tensioning", "Greasing on rotating parts", "ID fan belt tensioning",
			"Check gear box oil level", "Check sensors", "Dust collector bag cleaning", "Hook drag chain tensioning", "Shots level checking"]),
		("Monthly", ["Blade, control cage, impeller wear and tear checking", "Check net condition for blockage", "FL oil level checking",
			"Tighten control and power connection", "Check bolt tightness"]),
		("Yearly", ["Check coupling alignment", "Check chain, wheel, belt conditions", "Grease motor bearings",
			"Change key of gear box output shaft", "Change gear box oil and oil seals"]),
	],
	"Intensive Sand Mixer": [
		("Weekly", ["Clean the machine", "Check gear box oil level", "Check V-belt and pulleys", "Check sensors and limit switch",
			"Check the scraper clearance against the wear plate", "Check all scraper / rotor blades against wear and tear",
			"Check the condition of the carbide tips", "Tighten all bolts and batch hopper openings"]),
		("Monthly", ["Check proper functioning of discharge door", "Check power connection", "Check pneumatic cylinder connection",
			"Lubricate the bearing housing", "Check all couplings for alignment"]),
		("Yearly", ["Grease motor bearing, change oil seals of gear boxes", "Change gear oil", "Change scraper blade set"]),
	],
	"Core Sand Mixer": [
		("Weekly", ["Check the scraper clearance against the wear plate", "Check all scraper / rotor blades against wear and tear",
			"Check the condition of the carbide tips", "Tighten all nut bolts"]),
		("Monthly", ["Check power connection", "Check gear box oil level", "Check all couplings for alignment"]),
		("Yearly", ["Grease motor bearing, change oil seals of gear boxes", "Change gear oil", "Replace scraper blade set"]),
	],
	"Induction Furnace Set": [
		("Weekly", ["Clean the machine thoroughly", "Grease the tilting unit",
			"Check bolt tightness of busbars, COS, MF capacitors and FRP coil support", "Check all the cylinders ram",
			"Check water hose tightness", "Check DM water level", "Check hydraulic pipeline and oil level", "Check crucible lining",
			"Check sensors", "Check RO water quality", "Check DM water quality"]),
		("Monthly", ["Power connection of cables from transformer", "Power connection of panel, busbar, capacitor, HMI, DM unit"]),
		("In Two Months", ["HPP filter replacement", "HPP oil filtration", "Check LPM of individual coil of crucible",
			"Check LPM of DM water in panel, busbar, capacitor bank", "Strainer cleaning", "Heat exchanger cleaning"]),
		("Yearly", ["DM unit motor bearing greasing and seal change", "Change all rubber seals of water pipeline",
			"Change oil seals of hydraulics", "Coil grouting", "Check DM pump impeller condition", "Change coil insulation"]),
	],
	"Pumps": [
		("Bi-Weekly", ["Nut bolt tightening"]),
		("Monthly", ["Check power connection", "Diesel pump engine oil level"]),
		("Yearly", ["Motor bearing grease and seal change", "Check impeller condition",
			"Diesel pump air filter, mobil filter, engine oil replacement", "Petrol pump servicing"]),
	],
	"Cooling Tower": [
		("Weekly", ["Greasing in motor fan", "Fan and fan guard nut bolt tightening"]),
		("Monthly", ["Check power connection"]),
		("Yearly", ["Motor bearing greasing and seal change"]),
	],
	"CP Compressor": [
		("Weekly", ["Check oil leakage", "Clean air filter"]),
		("Monthly", ["Check power connection"]),
		("Half Yearly", ["Nut bolt tightening", "Spares replacement as per Elgi kit"]),
		("Yearly", ["Motor bearing greasing"]),
	],
	"Air Dryer": [
		("Weekly", ["Check power connection"]),
		("Half Yearly", ["Heat exchanger servicing", "Nut bolt tightening", "Spares replacement as per Elgi kit"]),
	],
	"Distribution Panels": [
		("Monthly", ["Check for nut bolt tightening", "Blow air for dust removal"]),
	],
	"VCB": [
		("Yearly", ["Check for nut bolt tightening", "Blow air for dust removal", "Check for over voltage and over load tripping"]),
	],
	"Transformers": [
		("Yearly", ["Check for nut bolt tightening", "Blow air for dust removal", "Oil filtration", "Check breather"]),
	],
	"Belt Conveyor": [
		("Weekly", ["Clean the machine", "Check gear box oil level", "Check belt tensioning", "Roller condition", "Belt adjustment"]),
		("Monthly", ["Lubricate all bearings", "Motor power connection tightening"]),
		("Yearly", ["Grease motor bearings", "Change key of motor output shaft", "Change gear oil and oil seals"]),
	],
	"Bucket Elevator": [
		("Weekly", ["Clean the machine", "Check gear box oil level", "Check belt tensioning", "Roller condition", "Belt adjustment"]),
		("Monthly", ["Lubricate all bearings", "Motor power connection tightening"]),
		("Yearly", ["Grease motor bearings", "Change key of motor output shaft", "Change gear oil and oil seals"]),
	],
}


# ------------------------------------------------------------------ entry points
def after_install():
	run_setup()


def after_migrate():
	run_setup()


@frappe.whitelist()
def run_setup():
	"""Create every missing master. Safe to run again (button on Foundry Settings)."""
	if frappe.session.user not in ("Administrator",) and frappe.flags.in_request:
		frappe.only_for("System Manager")
	steps = [
		make_item_groups,
		make_metal_grades,
		make_defects,
		make_sand_specs,
		make_inoculation_chart,
		make_checklist_templates,
		make_company_masters,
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


def _insert(doc):
	d = frappe.get_doc(doc)
	d.flags.ignore_permissions = True
	d.flags.ignore_mandatory = True
	d.insert()
	return d


def make_item_groups():
	root = frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ["in", ["", None]]}, "name") or "All Item Groups"
	for name, parent in ITEM_GROUPS:
		if frappe.db.exists("Item Group", name):
			continue
		_insert({"doctype": "Item Group", "item_group_name": name, "parent_item_group": parent or root, "is_group": 1 if parent is None else 0})
	# groups that received children must be groups
	for _name, parent in ITEM_GROUPS:
		if parent and not frappe.db.get_value("Item Group", parent, "is_group"):
			frappe.db.set_value("Item Group", parent, "is_group", 1)


def make_metal_grades():
	for g in METAL_GRADES:
		if not frappe.db.exists("Metal Grade", g["grade_name"]):
			_insert({"doctype": "Metal Grade", **g})


def make_defects():
	for name, cat in DEFECTS:
		if not frappe.db.exists("Casting Defect", name):
			_insert({"doctype": "Casting Defect", "defect_name": name, "category": cat})


def make_sand_specs():
	for name, (mould_type, source, params) in SAND_SPECS.items():
		if frappe.db.exists("Sand Specification", name):
			continue
		rows = []
		for p in params:
			rows.append({"parameter": p[0], "min_value": p[1], "max_value": p[2], "uom": p[3], "note": p[4] if len(p) > 4 else ""})
		_insert({"doctype": "Sand Specification", "spec_name": name, "mould_type": mould_type, "source_document": source, "parameters": rows})


def make_inoculation_chart():
	chart = frappe.get_doc("Inoculation Chart")
	if chart.rows:
		return
	for kg, inoc, ladle, colour in INOCULATION:
		chart.append("rows", {"molten_metal_kg": kg, "inoculation_kg": inoc, "ladle_capacity": kg, "marking": f"{ladle} - {colour}"})
	chart.flags.ignore_permissions = True
	chart.save()


def make_checklist_templates():
	if not frappe.db.exists("Foundry Checklist Template", "FM Line Daily (PR 31)"):
		_insert(
			{
				"doctype": "Foundry Checklist Template",
				"template_name": "FM Line Daily (PR 31)",
				"checklist_type": "Daily Machine Checklist",
				"department": "Moulding",
				"tasks": [{"task": t, "frequency": f, "times_per_day": n} for t, f, n in FM_DAILY],
			}
		)
	for machine, groups in PM_TEMPLATES.items():
		name = f"PM - {machine}"
		if frappe.db.exists("Foundry Checklist Template", name):
			continue
		tasks = [{"task": t, "frequency": freq, "times_per_day": 1} for freq, items in groups for t in items]
		_insert(
			{
				"doctype": "Foundry Checklist Template",
				"template_name": name,
				"checklist_type": "Preventive Maintenance",
				"department": "Maintenance",
				"tasks": tasks,
			}
		)


def make_company_masters():
	"""Warehouses, return-metal items, furnaces and Foundry Settings defaults. Needs a Company."""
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

	parent = frappe.db.get_value("Warehouse", {"company": company, "is_group": 1, "parent_warehouse": ["in", ["", None]]}, "name")
	for field, wh_name in WAREHOUSES:
		full = f"{wh_name} - {abbr}"
		if not frappe.db.exists("Warehouse", full):
			_insert({"doctype": "Warehouse", "warehouse_name": wh_name, "company": company, "parent_warehouse": parent})
		if not settings.get(field):
			settings.set(field, full)
			changed = True

	for field, code, name in RETURN_ITEMS:
		if not frappe.db.exists("Item", code):
			_insert(
				{
					"doctype": "Item",
					"item_code": code,
					"item_name": name,
					"item_group": "Foundry Return",
					"stock_uom": "Kg" if frappe.db.exists("UOM", "Kg") else "Nos",
					"is_stock_item": 1,
					"valuation_rate": settings.return_metal_rate or 41.5,
					"description": _("Runners, risers, spill and re-melted rejections"),
				}
			)
		if not settings.get(field):
			settings.set(field, code)
			changed = True

	for name, ftype, cap in FURNACES:
		if not frappe.db.exists("Foundry Furnace", name):
			_insert({"doctype": "Foundry Furnace", "furnace_name": name, "furnace_type": ftype, "capacity_kg": cap, "enabled": 1})

	for field, spec in (("default_spec_fm", "FM Mould - PR 46"), ("default_spec_hand", "Hand Mould - PR 46")):
		if not settings.get(field) and frappe.db.exists("Sand Specification", spec):
			settings.set(field, spec)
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
