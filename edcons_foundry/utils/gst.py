"""HSN codes for foundry items.

India Compliance refuses to save an Item without a valid HSN/SAC code ("HSN/SAC Code is required").
Items this app creates (liquid and return metal, scrap, pattern and labour charges, demo items) and items staff add for the foundry get a
correct 8-digit code here, before India Compliance checks. A code someone has entered is never
changed. Codes are the usual ones for these goods [ASSUMED – confirm with the client's accountant].
"""

import frappe

HSN_DESCRIPTIONS = {
	"73251000": "Cast articles of non-malleable cast iron (manhole covers, gratings, castings)",
	"73259910": "Other cast articles of iron or steel",
	"72011000": "Non-alloy pig iron",
	"72041000": "Waste and scrap of cast iron",
	"72044900": "Other ferrous waste and scrap",
	"72021100": "Ferro-manganese",
	"72022100": "Ferro-silicon",
	"72029990": "Other ferro-alloys (Fe-Si-Mg)",
	"27131200": "Calcined petroleum coke (carburiser)",
	"27040030": "Hard coke",
	"25210090": "Limestone flux",
	"25081010": "Bentonite",
	"27011920": "Coal (coal dust)",
	"25051011": "Silica sand",
	"84821011": "Ball bearings",
	"40103290": "V-belts",
	"84879000": "Machinery parts n.e.s. (spares)",
	"38249900": "Foundry chemicals and binders",
	"68042210": "Grinding wheels",
	"39232990": "Plastic packing material",
	"84803000": "Moulding patterns",
	"998898": "Other manufacturing services (contract labour)",
}

# exact item codes first (the app's own and the demo items)
HSN_BY_ITEM = {
	"LIQUID METAL DI": "72011000",
	"LIQUID METAL CI": "72011000",
	"FOUNDRY SCRAP": "72041000",
	"PATTERN CHARGES": "84803000",
	"LABOUR CHARGES": "998898",
	"DI RETURN": "72041000",
	"CI RETURN": "72041000",
	"MS RETURN": "72044900",
	"OTHERS RETURN": "72044900",
	"PIG IRON": "72011000",
	"MS SCRAP": "72044900",
	"CI SCRAP": "72041000",
	"CARBURISER": "27131200",
	"FESIMG": "72029990",
	"FESI INOCULANT": "72022100",
	"FERRO MANGANESE": "72021100",
	"HARD COKE": "27040030",
	"LIME STONE": "25210090",
	"BENTONITE": "25081010",
	"COAL DUST": "27011920",
	"NEW SAND": "25051011",
	"BEARING 6205": "84821011",
	"V BELT B-52": "40103290",
}

# then by item group (the app's groups, see install.ITEM_GROUPS)
HSN_BY_GROUP = {
	"Finished Castings": "73251000",
	"Manhole Covers and Frames": "73251000",
	"Gratings": "73251000",
	"Pipe Fittings": "73251000",
	"Valves": "73251000",
	"Engineering Castings": "73251000",
	"Street Furniture": "73251000",
	"Export Castings": "73251000",
	"Foundry Return": "72041000",
	"Liquid Metal": "72011000",
	"Foundry Consumables": "38249900",
	"Foundry Services": "998898",
	"Scrap and Rejection": "72041000",
	"Primary RM": "72011000",
	"Ferro Alloys": "72029990",
	"Foundry Chemicals": "38249900",
	"Finishing Consumables": "68042210",
	"Repair and Maintenance Spares": "84879000",
	"Packing Materials": "39232990",
}


def hsn_for(item_code=None, item_group=None, is_casting=0):
	if item_code and item_code in HSN_BY_ITEM:
		return HSN_BY_ITEM[item_code]
	if is_casting:
		return "73251000"
	return HSN_BY_GROUP.get(item_group or "")


def has_hsn_field():
	return frappe.get_meta("Item").has_field("gst_hsn_code")


def ensure_hsn_code(code):
	"""Make sure the GST HSN Code record exists (gst_hsn_code is a Link to it)."""
	if not code or not frappe.db.exists("DocType", "GST HSN Code") or frappe.db.exists("GST HSN Code", code):
		return
	d = frappe.new_doc("GST HSN Code")
	d.hsn_code = code
	d.description = HSN_DESCRIPTIONS.get(code, "")
	d.flags.ignore_permissions = True
	d.flags.ignore_mandatory = True
	d.insert(ignore_if_duplicate=True)


def item_before_validate(doc, method=None):
	"""Doc event on Item: fill a missing HSN code for foundry items."""
	if doc.get("gst_hsn_code") or not doc.meta.has_field("gst_hsn_code"):
		return
	code = hsn_for(doc.item_code, doc.item_group, doc.get("is_casting"))
	if code:
		ensure_hsn_code(code)
		doc.gst_hsn_code = code


def backfill_hsn():
	"""Give existing foundry items that have no HSN code one (runs on every migrate)."""
	if not has_hsn_field():
		return
	items = frappe.get_all(
		"Item",
		filters={"gst_hsn_code": ["in", ["", None]]},
		fields=["name", "item_group", "is_casting"],
	)
	for it in items:
		code = hsn_for(it.name, it.item_group, it.is_casting)
		if code:
			ensure_hsn_code(code)
			frappe.db.set_value("Item", it.name, "gst_hsn_code", code, update_modified=False)
