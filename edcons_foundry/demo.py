"""Demo data for EDCONS Foundry (lean flow).

Walks the whole flow the way a user would, using the same buttons and SUBMITTING documents, so every
automation runs for real:

  buy pig iron (PO -> receipt with QC, part rejected) -> sales orders (markings A/B, a customer that
  supplies metal, an item with no pattern) -> pattern request made and reserved -> customer metal
  received with QC -> Plan Production -> Work Orders -> sand -> moulding -> heats (one fails the spectro
  test, alloy added, retest passes) -> pouring -> casting lots -> shakeout -> finishing steps with
  rejects (remelt / scrap) -> tensile -> final QC (one load test fails: lot blocked + NCR) -> packing ->
  delivery notes (lots picked) -> sales invoices (pattern charge + customer metal adjustment) ->
  labour verified and paid (contractor bills).

Run on a TEST / DEMO site (not the live company site):

    bench --site demo.local execute edcons_foundry.demo.make_demo_data

or Foundry Settings -> Load Demo Data. Every step is independent: if one fails it is reported with
its reason and the rest still run. After a run with failures it can simply be run again: each run makes
its own orders (with the next free customer PO number). Once heats are poured it refuses to run again
unless force=1.
"""

import traceback

import frappe
from frappe.utils import add_days, cint, flt, getdate, nowdate

from edcons_foundry.install import run_setup

GRADE = "GJS-500-7"
MOULDING_CONTRACTOR = "Demo Moulding Contractor"
SHOP_CONTRACTOR = "Demo Fettling Contractor"
PIG_SUPPLIER = "Demo Kolkata Pig Iron Co"

RAW = [
	# code, name, group, rate, opening qty (kg) – most pig iron comes through the Purchase Order
	("PIG IRON", "Pig Iron", "Primary RM", 48, 1500),
	("MS SCRAP", "M.S. Scrap", "Primary RM", 38, 4000),
	("CI SCRAP", "C.I. Scrap", "Primary RM", 34, 1500),
	("CARBURISER", "Carburiser (CPC)", "Ferro Alloys", 60, 300),
	("FESIMG", "Fe-Si-Mg (Nodulariser)", "Ferro Alloys", 155, 200),
	("FESI INOCULANT", "Fe-Si Inoculant", "Ferro Alloys", 140, 200),
	("FERRO MANGANESE", "Ferro Manganese HC", "Ferro Alloys", 95, 100),
]

CASTINGS = [
	# code, name, group, kg, load class, rate, finishing steps
	("MHC-600-D400", "600x600 DI D-400 Manhole Cover and Frame", "Manhole Covers and Frames", 85, "D400", 9800, ""),
	("GRATING-750-D400", "750x300 DI D-400 Channel Grating", "Gratings", 38, "D400", 4300, ""),
	("FLANGE-DN300", "DN 300 Flange PN-10", "Pipe Fittings", 12, "", 1350, ""),
	("BH-286085", "Bearing Housing 286085", "Engineering Castings", 34, "", 3900, "Shot Blasting\nGrinding"),
]

CUSTOMERS = [("SIP", "Demo SIP Infra Projects"), ("ECL", "Demo ECL Water Works"), ("KISWOK", "Demo Kiswok Industries")]

# existing patterns (BH-286085 has none: its Sales Order raises a pattern request)
PATTERNS = [("MHC-600-D400", None, 1), ("GRATING-750-D400", None, 2), ("FLANGE-DN300", "ECL", 4)]

# a DI charge, share of the total charge
RECIPE = [
	("PIG IRON", "Metallic", 0.30),
	("MS SCRAP", "Metallic", 0.33),
	("DI RETURN", "Metallic", 0.33),
	("CARBURISER", "Alloy", 0.015),
	("FESIMG", "Alloy", 0.015),
	("FESI INOCULANT", "Alloy", 0.005),
	("FERRO MANGANESE", "Alloy", 0.005),
]

GOOD_TEST = {"c": 3.62, "si": 2.48, "mn": 0.28, "p": 0.032, "s": 0.012, "mg": 0.045, "cu": 0.05, "cr": 0.03}
LOW_SI_TEST = {"c": 3.6, "si": 2.05, "mn": 0.27, "p": 0.031, "s": 0.012, "mg": 0.044}
TENSILE = {"uts": 548, "proof_stress": 352, "elongation": 9.5, "hardness": 205, "nodularity": 88}

LOG = []


def make_demo_data(force=0, notify_user=None):
	LOG.clear()
	if frappe.db.count("Foundry Heat", {"docstatus": 1}) and not cint(force):
		msg = "Heats already exist on this site; demo data not loaded. Use force=1 to add more anyway."
		print(msg)
		if notify_user:
			frappe.publish_realtime("msgprint", msg, user=notify_user)
		return
	frappe.flags.in_demo = True
	ctx = frappe._dict(so={}, wo={}, heats={}, dn={}, customers={})
	step("Masters from install", run_setup)
	ctx.s = frappe.get_doc("Foundry Settings")
	if not ctx.s.company:
		print("No Company found. Finish the ERPNext setup wizard first.")
		return
	ctx.company = ctx.s.company
	ctx.days = working_days(3)  # two days back and today
	d0, d1, d2 = ctx.days
	step("Items, customers, suppliers, patterns, labour rates", lambda: masters(ctx))
	step("Opening stock", lambda: opening_stock(ctx, add_days(d0, -3)))
	step("1. Buy pig iron: PO -> receipt with QC (200 kg rejected)", lambda: purchase(ctx, add_days(d0, -2)))
	step("1. Low stock -> Material Request", lambda: material_request(ctx, d0))
	for cust, title in (("SIP", "a set, markings A/B"), ("ECL", "customer supplies metal"), ("KISWOK", "casting with no pattern yet")):
		step(f"2. Sales Order {cust} ({title})", lambda cust=cust: sales_order(ctx, cust, add_days(d0, -1)))
	step("2. Pattern request made and reserved", lambda: make_requested_pattern(ctx))
	step("3. Customer metal received with QC", lambda: customer_material(ctx, d0))
	for cust in ("SIP", "ECL", "KISWOK"):
		step(f"4. Plan Production -> Work Orders ({cust})", lambda cust=cust: plan(ctx, cust))

	# day 1
	step(f"{d0}: sand preparation", lambda: sand(ctx, d0, bad=True))
	step(f"{d0}: moulding", lambda: moulding(ctx, d0, [("SIP", "MHC-600-D400", "A", 8, 0), ("SIP", "GRATING-750-D400", "", 6, 1)]))
	step(f"{d0}: heat 1 (spectro fail -> alloy -> retest pass) poured", lambda: heat(ctx, "H1", d0, 1000, [("SIP", "MHC-600-D400", "A", 8)], fail_first=True))
	step(f"{d0}: heat 2 poured", lambda: heat(ctx, "H2", d0, 570, [("SIP", "GRATING-750-D400", "", 5)], furnace="IF-400"))
	# day 2
	step(f"{d1}: sand preparation", lambda: sand(ctx, d1))
	step(f"{d1}: moulding", lambda: moulding(ctx, d1, [("SIP", "MHC-600-D400", "B", 6, 0), ("ECL", "FLANGE-DN300", "", 16, 1)]))
	step(f"{d1}: heat 3 poured", lambda: heat(ctx, "H3", d1, 750, [("SIP", "MHC-600-D400", "B", 6)]))
	step(f"{d1}: heat 4 with customer metal poured", lambda: heat(ctx, "H4", d1, 1050, [("ECL", "FLANGE-DN300", "", 15)], customer_kg=300))
	# today
	step(f"{d2}: sand preparation", lambda: sand(ctx, d2))
	step(f"{d2}: moulding", lambda: moulding(ctx, d2, [("KISWOK", "BH-286085", "", 6, 0), ("SIP", "GRATING-750-D400", "", 5, 0)]))
	step(f"{d2}: heat 5 poured", lambda: heat(ctx, "H5", d2, 1150, [("KISWOK", "BH-286085", "", 6), ("SIP", "GRATING-750-D400", "", 5)]))
	step("Test bars: tensile results on the heats", lambda: tensile(ctx))

	# lots through shakeout, finishing and final QC
	step("Lot H1/MHC-A: shakeout, finishing (1 crack -> remelt), final QC, pack", lambda: run_lot(
		ctx, "H1", "MHC-600-D400", runner=230, rejects={"Grinding": (1, "Crack", "Remelt")}, load=410, packages=1))
	step("Lot H2/Grating: shakeout (1 cold shut), load test FAILS -> blocked + NCR", lambda: run_lot(
		ctx, "H2", "GRATING-750-D400", runner=125, rejects={"Shakeout": (1, "Cold Shut", "Remelt")}, load=380))
	step("Lot H3/MHC-B: all steps, final QC, pack", lambda: run_lot(ctx, "H3", "MHC-600-D400", runner=170, load=425, packages=1))
	step("Lot H4/Flange: 2 blow holes scrapped, 3 remelted, 1 disposed at final QC", lambda: run_lot(
		ctx, "H4", "FLANGE-DN300", runner=240,
		rejects={"Shakeout": (2, "Blow Hole", "Scrap"), "Grinding": (3, "Grinding Damage", "Remelt")},
		final_reject=(1, "Dimension Out", "Dispose"), packages=2))
	step("Lot H5/Bearing housing: all steps, final QC, pack", lambda: run_lot(ctx, "H5", "BH-286085", runner=135, packages=1))
	step("Lot H5/Grating: shaken out, waiting in finishing", lambda: run_lot(ctx, "H5", "GRATING-750-D400", runner=120, steps=1))

	# dispatch and billing
	for cust in ("SIP", "ECL", "KISWOK"):
		step(f"Delivery Note for {cust} (lots picked)", lambda cust=cust: dispatch(ctx, cust))
		step(f"Sales Invoice for {cust}", lambda cust=cust: invoice(ctx, cust))
	step("Labour verified by supervisor", lambda: verify_all(ctx))
	step("Labour payments (contractor bills)", lambda: pay_labour(ctx))
	step("A heat being charged now (waiting for QC)", lambda: draft_heat(ctx))

	report = "\n".join(LOG)
	print(report)
	print("\nDemo data ready. Open /app/foundry-command-centre")
	fails = sum(1 for line in LOG if line.startswith("FAIL"))
	if fails:
		frappe.log_error(title=f"EDCONS demo data: {fails} step(s) failed", message=report)
	if notify_user:
		# each step on one line; a failed step also shows its reason on the next line
		summary = "\n".join("\n".join(line.split("\n")[:2]) if line.startswith("FAIL") else line.split("\n")[0] for line in LOG)
		frappe.publish_realtime(
			"msgprint",
			{
				"title": "EDCONS demo data",
				"indicator": "orange" if fails else "green",
				"message": (f"{fails} step(s) failed. The reason is under each FAIL line (full details in Error Log).<br>" if fails else "All steps OK.<br>")
				+ "<pre style='white-space:pre-wrap;max-height:60vh'>"
				+ frappe.utils.escape_html(summary)
				+ "</pre>",
			},
			user=notify_user,
		)
	return LOG


# ------------------------------------------------------------------ helpers
def step(title, fn):
	sp = "demo_" + frappe.generate_hash(length=8)
	frappe.db.savepoint(sp)
	frappe.local.message_log = []
	try:
		fn()
		frappe.db.commit()
		LOG.append(f"OK    {title}")
	except Exception as e:
		frappe.db.rollback(save_point=sp)
		# the reason in plain words first, then the last frames of the traceback (where it really failed)
		LOG.append(f"FAIL  {title}\n      -> {reason(e)}\n{traceback.format_exc(limit=-6)}")


def reason(e):
	msg = frappe.utils.strip_html(str(e) or "").strip()
	return (msg if isinstance(e, frappe.ValidationError) and msg else f"{type(e).__name__}: {msg}")[:400]


def new(doc, submit=False):
	d = frappe.get_doc(doc)
	d.flags.ignore_permissions = True
	d.insert()
	if submit:
		d.submit()
	return d


def save(doc):
	doc.flags.ignore_permissions = True
	doc.save()
	return doc


def working_days(n):
	days, d = [], getdate(nowdate())
	while len(days) < n:
		if d.weekday() != 6:  # Sunday off
			days.insert(0, d)
		d = add_days(d, -1)
	return [str(x) for x in days]


def non_group(doctype, fallback):
	return frappe.db.get_value(doctype, {"is_group": 0}, "name") or fallback


def quality_inspection(reference_type, reference_name, row, d, company=None):
	"""Incoming QC passed for one row (the accepted / rejected split is on the receipt itself)."""
	qi = frappe.new_doc("Quality Inspection")
	if company and qi.meta.has_field("company"):
		qi.company = company
	qi.update(
		{
			"inspection_type": "Incoming",
			"reference_type": reference_type,
			"reference_name": reference_name,
			"item_code": row.item_code,
			"sample_size": 5,
			"inspected_by": "Administrator",
			"report_date": d,
			"status": "Accepted",
			"remarks": "Demo: chemistry and size checked",
		}
	)
	if qi.meta.has_field("manual_inspection"):
		qi.manual_inspection = 1
	if qi.meta.has_field("child_row_reference"):
		qi.child_row_reference = row.name
	qi.flags.ignore_permissions = True
	qi.insert()
	qi.submit()
	return qi.name


def so_of(ctx, cust):
	if not ctx.so.get(cust):
		frappe.throw(f"The Sales Order for {cust} was not made (see step 2 above)")
	return ctx.so[cust]


def wo_for(ctx, cust, item, marking=""):
	key = (cust, item, marking or "")
	if key not in ctx.wo:
		so = so_of(ctx, cust)
		rows = frappe.get_all(
			"Work Order",
			filters={"sales_order": so, "production_item": item, "docstatus": 1},
			fields=["name", "foundry_marking"],
			order_by="creation",
		)
		match = [r for r in rows if (r.foundry_marking or "") == (marking or "")] or rows
		if not match:
			frappe.throw(f"No Work Order for {item} {marking} on {so} (see step 4 above)")
		ctx.wo[key] = match[0].name
	return ctx.wo[key]


# ------------------------------------------------------------------ masters
def masters(ctx):
	s = ctx.s
	kg = "Kg" if frappe.db.exists("UOM", "Kg") else "Nos"
	for code, name, group, rate, _q in RAW:
		if frappe.db.exists("Item", code):
			if code == "PIG IRON":
				# made by an earlier demo without incoming QC: ERPNext refuses a Quality Inspection then
				frappe.db.set_value("Item", code, "inspection_required_before_purchase", 1)
				frappe.clear_document_cache("Item", code)
		else:
			item = {"doctype": "Item", "item_code": code, "item_name": name, "item_group": group, "stock_uom": kg,
				"is_stock_item": 1, "valuation_rate": rate, "standard_rate": rate}
			if code == "PIG IRON":
				# incoming QC before it can be used, and ERPNext raises a Material Request when it runs low
				item["inspection_required_before_purchase"] = 1
				item["reorder_levels"] = [{"warehouse": s.rm_warehouse, "warehouse_reorder_level": 3000,
					"warehouse_reorder_qty": 6000, "material_request_type": "Purchase"}]
			new(item)
	for code, name, group, bw, lc, rate, route in CASTINGS:
		if not frappe.db.exists("Item", code):
			new({"doctype": "Item", "item_code": code, "item_name": name, "item_group": group, "stock_uom": "Nos", "is_stock_item": 1,
				"is_casting": 1, "casting_material": "DI", "metal_grade": GRADE, "load_class": lc or None, "book_weight": bw,
				"casting_marking": "EDCONS / EN 124 / " + (lc or "DI"), "finishing_route": route or None,
				"valuation_rate": round(bw * 70), "standard_rate": rate})
	cg = non_group("Customer Group", "All Customer Groups")
	terr = non_group("Territory", "All Territories")
	for code, name in CUSTOMERS:
		if not frappe.db.exists("Customer", name):
			new({"doctype": "Customer", "customer_name": name, "customer_code": code, "customer_group": cg, "territory": terr, "customer_type": "Company"})
		ctx.customers[code] = name
	sg = non_group("Supplier Group", "All Supplier Groups")
	for name in (PIG_SUPPLIER, MOULDING_CONTRACTOR, SHOP_CONTRACTOR):
		if not frappe.db.exists("Supplier", name):
			new({"doctype": "Supplier", "supplier_name": name, "supplier_group": sg})
	for code, cust, cav in PATTERNS:
		if not frappe.db.exists("Foundry Pattern", {"item_code": code}):
			new({"doctype": "Foundry Pattern", "item_code": code, "customer": ctx.customers.get(cust) if cust else None,
				"status": "Available", "pattern_material": "Aluminium", "cavities": cav, "condition": "Good",
				"location": "Pattern Shop Rack 2", "life_castings": 5000})
	# who gets paid for what: moulding contractor and a fettling contractor for the rest
	s = frappe.get_doc("Foundry Settings")
	for r in s.labour_rates:
		if not r.default_contractor:
			r.default_contractor = MOULDING_CONTRACTOR if r.operation == "Moulding" else SHOP_CONTRACTOR
	save(s)
	ctx.s = frappe.get_doc("Foundry Settings")


def opening_stock(ctx, d):
	s = ctx.s
	se = frappe.new_doc("Stock Entry")
	se.update({"stock_entry_type": "Material Receipt", "purpose": "Material Receipt", "company": ctx.company,
		"set_posting_time": 1, "posting_date": d, "remarks": "Demo opening stock"})
	rows = [(code, qty, rate, s.rm_warehouse) for code, _n, _g, rate, qty in RAW if qty]
	rows += [(s.di_return_item, 1500, 41.5, s.return_warehouse), (s.new_sand_item, 8000, 2.5, s.rm_warehouse),
		(s.bentonite_item, 500, 9, s.rm_warehouse), (s.coal_dust_item, 200, 14, s.rm_warehouse)]
	for code, qty, rate, wh in rows:
		se.append("items", {"item_code": code, "qty": qty, "t_warehouse": wh, "basic_rate": rate, "set_basic_rate_manually": 1})
	se.flags.ignore_permissions = True
	se.insert()
	se.submit()


def purchase(ctx, d):
	from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

	po = new({"doctype": "Purchase Order", "supplier": PIG_SUPPLIER, "company": ctx.company, "transaction_date": add_days(d, -3),
		"schedule_date": d, "items": [{"item_code": "PIG IRON", "qty": 6000, "rate": 48, "warehouse": ctx.s.rm_warehouse, "schedule_date": d}]},
		submit=True)
	pr = make_purchase_receipt(po.name)
	pr.posting_date = d
	pr.set_posting_time = 1
	pr.supplier_delivery_note = "TRK-WB-4471"
	row = pr.items[0]
	row.received_qty = 6000
	row.qty = 5800  # accepted by QC
	row.rejected_qty = 200  # rejected: goes to the Rejected Material Store by itself
	pr.flags.ignore_permissions = True
	pr.insert()
	quality_inspection("Purchase Receipt", pr.name, pr.items[0], d, ctx.company)
	pr.reload()
	pr.submit()
	ctx.pr = pr.name


def material_request(ctx, d):
	new({"doctype": "Material Request", "material_request_type": "Purchase", "company": ctx.company, "transaction_date": d,
		"schedule_date": add_days(d, 7), "items": [{"item_code": "FESIMG", "qty": 500, "warehouse": ctx.s.rm_warehouse, "schedule_date": add_days(d, 7)}]},
		submit=True)


ORDERS = {
	# a "set" is several lines with markings; the same casting can come twice (A and B)
	"SIP": (101, [("MHC-600-D400", 8, "A"), ("MHC-600-D400", 6, "B"), ("GRATING-750-D400", 20, "")], {}),
	"ECL": (102, [("FLANGE-DN300", 60, "")], {"customer_supplies_metal": 1, "customer_metal_rate": 40}),
	"KISWOK": (103, [("BH-286085", 12, "")], {}),
}


def free_po_no(customer, code, year, number):
	"""ERPNext refuses a second order with the same customer PO number, so when the demo runs again on
	the same site its orders take the next free number."""
	while True:
		po_no = f"PO/{code}/{year}/{number}"
		if not frappe.db.exists("Sales Order", {"customer": customer, "po_no": po_no, "docstatus": ["<", 2]}):
			return po_no
		number += 1


def sales_order(ctx, cust, d):
	fg = ctx.s.fg_warehouse
	due = add_days(nowdate(), 21)
	rate = {c[0]: c[5] for c in CASTINGS}
	number, lines, extra = ORDERS[cust]
	customer = ctx.customers[cust]
	so = new({"doctype": "Sales Order", "customer": customer, "company": ctx.company, "transaction_date": d,
		"delivery_date": due, "po_no": free_po_no(customer, cust, getdate(d).year, number),
		"items": [{"item_code": i, "qty": q, "rate": rate[i], "warehouse": fg, "delivery_date": due, "marking": m} for i, q, m in lines],
		**extra}, submit=True)
	ctx.so[cust] = so.name


def make_requested_pattern(ctx):
	"""The order for BH-286085 found no pattern and raised a request; the pattern shop makes it."""
	so = so_of(ctx, "KISWOK")
	name = frappe.db.get_value("Foundry Pattern", {"item_code": "BH-286085", "status": ["in", ["To Make", "To Buy"]]}, "name")
	if name:
		p = frappe.get_doc("Foundry Pattern", name)
		p.update({"status": "Available", "pattern_material": "Aluminium", "cavities": 2, "pattern_cost": 18000,
			"recover_from_customer": 1, "recovery_amount": 18000, "location": "Pattern Shop Rack 4"})
		save(p)  # reserved for the order that asked for it
		return
	# made in an earlier demo run (that order was not finished): give it to this run's order, so its
	# cost is still billed once, on this order's invoice
	name = frappe.db.get_value("Foundry Pattern", {"item_code": "BH-286085", "status": ["in", ["Available", "Reserved"]]}, "name")
	if not name:
		frappe.throw("No pattern request was raised for BH-286085")
	frappe.db.set_value("Foundry Pattern", name, {"status": "Reserved", "reserved_for": so, "reserved_on": nowdate()})
	frappe.db.set_value("Sales Order Item", {"parent": so, "item_code": "BH-286085"}, {"foundry_pattern": name, "pattern_status": "Reserved"}, update_modified=False)


def customer_material(ctx, d):
	from edcons_foundry.events.sales_order import receive_customer_material

	se = frappe.get_doc(receive_customer_material(so_of(ctx, "ECL")))
	se.set_posting_time = 1
	se.posting_date = d
	se.items[0].qty = 500
	se.flags.ignore_permissions = True
	se.insert()
	quality_inspection("Stock Entry", se.name, se.items[0], d, ctx.company)
	se.reload()
	se.submit()
	ctx.customer_store = se.items[0].t_warehouse


def plan(ctx, cust):
	from edcons_foundry.events.sales_order import plan_production

	so = so_of(ctx, cust)
	pp = frappe.get_doc("Production Plan", plan_production(so))
	if pp.docstatus == 0:
		pp.flags.ignore_permissions = True
		pp.submit()  # the Work Orders are made and submitted for you
	if not frappe.db.count("Work Order", {"sales_order": so, "docstatus": 1}):
		frappe.throw(f"No Work Order was made for {so}")


# ------------------------------------------------------------------ shop floor
def sand(ctx, d, bad=False):
	batches = []
	for i in range(6):
		moisture = 3.9 if (bad and i == 4) else 3.1 + (i % 3) * 0.1
		batches.append({"batch_time": f"{7 + i}:00:00", "new_sand_kg": 50, "return_sand_kg": 900, "water_litre": 28,
			"moisture": moisture, "compactability": 41, "gcs": 1250, "permeability": 170})
	new({"doctype": "Sand Preparation", "posting_date": d, "shift": "Day", "mould_type": "Machine Moulding", "batches": batches}, submit=True)


def moulding(ctx, d, lines):
	rows = []
	for cust, item, marking, made, rejected in lines:
		rows.append({"work_order": wo_for(ctx, cust, item, marking), "method": "Machine", "moulds_made": made,
			"moulds_rejected": rejected, "reject_reason": "Sand fall" if rejected else None, "worker_type": "Contractor"})
	new({"doctype": "Moulding Entry", "posting_date": d, "shift": "Day", "lines": rows}, submit=True)


def heat(ctx, key, d, charge_kg, pours, furnace="IF-1000", fail_first=False, customer_kg=0):
	from edcons_foundry.foundry_production.doctype.foundry_heat.foundry_heat import set_heat_qc

	s = ctx.s
	if customer_kg and not ctx.customer_store:
		customer_kg = 0  # the customer metal step failed (see above): this heat melts our own metal
	h = frappe.new_doc("Foundry Heat")
	h.update({"posting_date": d, "shift": "Day", "furnace": furnace, "grade": GRADE, "start_time": "06:30:00", "tap_time": "07:45:00",
		"tapping_temp": 1515, "pour_worker_type": "Contractor", "pour_contractor": SHOP_CONTRACTOR})
	for item, cat, share in RECIPE:
		qty = round(charge_kg * share, 1)
		wh = s.return_warehouse if item == s.di_return_item else s.rm_warehouse
		if item == s.di_return_item and customer_kg:
			qty = max(qty - customer_kg, 0)
			h.append("charges", {"item_code": item, "category": "Metallic", "qty_kg": customer_kg, "warehouse": ctx.customer_store})
		if qty:
			h.append("charges", {"item_code": item, "category": cat, "qty_kg": qty, "warehouse": wh})
	if fail_first:
		# first sample low in Si: add Fe-Si on that row, test again
		h.append("tests", dict(LOW_SI_TEST, test_time="07:20:00", alloy_item="FESI INOCULANT", alloy_qty=4, alloy_warehouse=s.rm_warehouse))
	h.append("tests", dict(GOOD_TEST, test_time="07:35:00"))
	total = sum(flt(r.qty_kg) for r in h.charges) + (4 if fail_first else 0)
	h.molten_weight = round(total * 0.955)
	h.power_kwh = round(h.molten_weight * 0.6)
	h.flags.ignore_permissions = True
	h.insert()
	set_heat_qc(h.name, "Approve", "Demo: spectro within grade")
	h = frappe.get_doc("Foundry Heat", h.name)
	for cust, item, marking, moulds in pours:
		h.append("pourings", {"work_order": wo_for(ctx, cust, item, marking), "moulds_poured": moulds, "pour_temp": 1395, "pour_ok": 1})
	save(h)
	h.submit()
	ctx.heats[key] = h.name


def tensile(ctx):
	for name in ctx.heats.values():
		h = frappe.get_doc("Foundry Heat", name)
		h.update(TENSILE)
		save(h)


def lot_for(ctx, key, item):
	if key not in ctx.heats:
		frappe.throw(f"Heat {key} was not poured (see that step above), so it has no lots")
	name = frappe.db.get_value("Casting Lot", {"heat": ctx.heats[key], "item_code": item}, "name")
	if not name:
		frappe.throw(f"No casting lot for {item} in heat {ctx.heats.get(key)}")
	return name


def run_lot(ctx, key, item, runner, rejects=None, load=None, final_reject=None, packages=None, steps=None):
	"""Shakeout and every finishing step (approved one by one), then final QC and packing."""
	from edcons_foundry.foundry_production.doctype.casting_lot.casting_lot import approve_step, final_approve

	rejects = rejects or {}
	lot = lot_for(ctx, key, item)
	done = 0
	while True:
		doc = frappe.get_doc("Casting Lot", lot)
		row = next((r for r in doc.operations if r.status != "Approved"), None)
		if not row or (steps is not None and done >= steps):
			break
		qty, defect, disposition = rejects.get(row.operation, (0, None, "Remelt"))
		row.rejected_qty, row.defect, row.disposition = qty, defect, disposition
		if row.operation == "Shakeout":
			doc.runner_riser_kg = runner
		save(doc)
		approve_step(lot)
		done += 1
	if steps is not None:
		return
	doc = frappe.get_doc("Casting Lot", lot)
	doc.visual_ok = doc.dimension_ok = doc.marking_ok = 1
	if load:
		doc.applied_load_kn = load
	if final_reject:
		doc.approved_qty = cint(doc.final_qty) - final_reject[0]
		doc.final_defect, doc.final_disposition = final_reject[1], final_reject[2]
	save(doc)
	if doc.status == "Blocked":
		return  # load test failed: NCR raised, nothing from this lot can go out
	final_approve(lot)
	if packages:
		doc = frappe.get_doc("Casting Lot", lot)
		doc.packed_qty = doc.approved_qty
		doc.packages = packages
		save(doc)


# ------------------------------------------------------------------ dispatch, billing, labour
def dispatch(ctx, cust):
	from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note

	so = so_of(ctx, cust)
	dn = make_delivery_note(so)
	dn.set_posting_time = 1
	dn.posting_date = nowdate()
	dn.lr_no = f"WB-23-{len(ctx.so) * 1000 + len(cust)}"
	keep = []
	for it in dn.items:
		marking = frappe.db.get_value("Sales Order Item", it.so_detail, "marking") if it.so_detail else None
		ready = frappe.get_all(
			"Casting Lot",
			filters={"sales_order": so, "item_code": it.item_code, "marking": marking or ["is", "not set"], "status": ["in", ["Approved", "Packed"]]},
			pluck="balance_qty",
		)
		qty = min(flt(it.qty), sum(cint(b) for b in ready))
		if qty > 0:
			it.qty = qty
			keep.append(it)
	if not keep:
		frappe.throw(f"No approved castings ready for {so}")
	dn.set("items", keep)
	dn.flags.ignore_permissions = True
	dn.insert()  # the lots are picked here
	dn.submit()
	ctx.dn[cust] = dn.name


def invoice(ctx, cust):
	from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_invoice

	if not ctx.dn.get(cust):
		frappe.throw("No Delivery Note to bill (see the Delivery Note step above)")
	si = make_sales_invoice(ctx.dn[cust])
	si.set_posting_time = 1
	si.posting_date = nowdate()
	si.flags.ignore_permissions = True
	si.insert()  # pattern charge and customer metal adjustment are added here
	si.submit()


def verify_all(ctx):
	from edcons_foundry.utils.foundry import verify_labour

	for name in frappe.get_all("Moulding Entry", filters={"docstatus": 1, "labour_verified": 0}, pluck="name"):
		verify_labour("Moulding Entry", name)
	for name in frappe.get_all("Casting Lot", filters={"labour_verified": 0}, pluck="name"):
		verify_labour("Casting Lot", name)


def pay_labour(ctx):
	from edcons_foundry.events.labour import create_labour_payments

	out = create_labour_payments(ctx.days[0], ctx.days[-1], ctx.company)
	if not out.get("created"):
		frappe.throw(f"No labour was waiting to be paid from {ctx.days[0]} to {ctx.days[-1]} (the moulding and lot steps above made none): {out}")


def draft_heat(ctx):
	s = ctx.s
	h = frappe.new_doc("Foundry Heat")
	h.update({"posting_date": nowdate(), "shift": "Day", "furnace": "IF-1000", "grade": GRADE, "start_time": "13:30:00"})
	for item, cat, share in RECIPE:
		h.append("charges", {"item_code": item, "category": cat, "qty_kg": round(1000 * share, 1),
			"warehouse": s.return_warehouse if item == s.di_return_item else s.rm_warehouse})
	h.append("tests", dict(GOOD_TEST, test_time="14:40:00"))
	h.flags.ignore_permissions = True
	h.insert()


@frappe.whitelist()
def enqueue_demo():
	frappe.only_for("System Manager")
	frappe.enqueue("edcons_foundry.demo.make_demo_data", queue="long", timeout=3600, notify_user=frappe.session.user)
	return "Demo data is being created in the background. Open the Command Centre in 2-3 minutes."
