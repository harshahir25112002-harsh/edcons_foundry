"""Demo data for EDCONS Foundry.

Creates a small but complete foundry history (about 9 working days) by entering documents
the way a user would and SUBMITTING them, so every automation runs for real: stock entries,
heat results, rejections and re-melt, stages, alerts, activity feed.

Run on a TEST / DEMO site (not the live company site):

    bench --site demo.local execute edcons_foundry.demo.make_demo_data

or Foundry Settings → Load Demo Data. Every step is independent: if one step fails it is
reported and the rest still run. It refuses to run twice unless force=1.
"""

import random
import traceback

import frappe
from frappe.utils import add_days, cint, flt, getdate, nowdate

from edcons_foundry.install import run_setup
from edcons_foundry.utils.foundry import get_settings, stock_qty

RNG = random.Random(20261207)

RAW = [
	# code, name, group, uom, rate, opening qty (kg / nos)
	("PIG IRON", "Pig Iron", "Primary RM", "Kg", 48, 0),  # comes in through Purchase Order → Receipt
	("MS SCRAP", "M.S. Scrap", "Primary RM", "Kg", 38, 6000),
	("CI SCRAP", "C.I. Scrap", "Primary RM", "Kg", 34, 9000),
	("CARBURISER", "Carburiser (CPC)", "Secondary RM", "Kg", 60, 400),
	("FESIMG", "Fe-Si-Mg (Nodulariser)", "Ferro Alloys", "Kg", 155, 300),
	("FESI INOCULANT", "Fe-Si Inoculant", "Ferro Alloys", "Kg", 140, 250),
	("FERRO MANGANESE", "Ferro Manganese HC", "Ferro Alloys", "Kg", 95, 150),
	("HARD COKE", "Hard Coke", "Secondary RM", "Kg", 32, 2500),
	("LIME STONE", "Lime Stone", "Secondary RM", "Kg", 4, 800),
	("BENTONITE", "Bentonite", "Secondary RM", "Kg", 9, 1500),
	("COAL DUST", "Coal Dust", "Secondary RM", "Kg", 18, 600),
	("NEW SAND", "New Silica Sand", "Secondary RM", "Kg", 1.5, 12000),
	("BEARING 6205", "Bearing 6205 ZZ", "Repair and Maintenance Spares", "Nos", 260, 20),
	("V BELT B-52", "V Belt B-52", "Repair and Maintenance Spares", "Nos", 180, 15),
]

CASTINGS = [
	# code, name, group, book weight kg, load class, selling rate, customer
	("MHC-600-D400", "600x600 DI D-400 Manhole Cover and Frame", "Manhole Covers and Frames", 85, "D400", 9800, "SIP"),
	("MHC-450-D400", "450x450 DI D-400 Manhole Cover and Frame", "Manhole Covers and Frames", 45, "D400", 5400, "SIP"),
	("GRATING-750-D400", "750x300 DI D-400 Channel Grating", "Gratings", 38, "D400", 4300, "SIP"),
	("FLANGE-DN300", "DN 300 Flange PN-10", "Pipe Fittings", 12, "", 1350, "ECL"),
	("BH-286085", "Bearing Housing 286085", "Engineering Castings", 34, "", 3900, "KISWOK"),
]

CUSTOMERS = [("SIP", "Demo SIP Infra Projects"), ("ECL", "Demo ECL Water Works"), ("KISWOK", "Demo Kiswok Industries")]
MOULDERS = [("Group A", "Moulder", "Per Kg", 6.5), ("Group B", "Moulder", "Per Kg", 6.5), ("Ramesh Contractor", "Contractor", "Per Piece", 120)]
MACHINES = [
	("VME Mixer", "MC-01", 1),
	("FM Moulding Machine", "MC-02", 1),
	("Shot Blasting Machine", "MC-09", 1),
	("Induction Furnace Set", "MC-12", 1),
	("EOT Crane", "MC-08", 0),
	("Spectrometer", "LAB-01", 0),
]
# which castings are poured on a given day: (item, share of the heat's good weight)
MIXES = [
	[("MHC-600-D400", 0.55), ("MHC-450-D400", 0.45)],
	[("GRATING-750-D400", 0.5), ("FLANGE-DN300", 0.5)],
	[("MHC-600-D400", 0.4), ("BH-286085", 0.6)],
	[("MHC-450-D400", 0.5), ("GRATING-750-D400", 0.5)],
]

LOG = []


def make_demo_data(force=0, notify_user=None):
	LOG.clear()
	# a finished demo has production reports; a half-finished run (only heats) may be run again
	if frappe.db.count("Foundry Production Report", {"docstatus": 1}) and not cint(force):
		msg = "Demo data (or real production) already exists on this site; demo data not loaded. Use force=1 to add more anyway."
		print(msg)
		if notify_user:
			frappe.publish_realtime("msgprint", msg, user=notify_user)
		return
	frappe.flags.in_demo = True
	# frappe._dict returns None for a missing key, so every shared dict starts empty here
	ctx = frappe._dict(heats={}, so={}, assets={}, customers={})
	step("Masters from install", run_setup)
	ctx.s = frappe.get_doc("Foundry Settings")
	if not ctx.s.company:
		print("No Company found. Finish the ERPNext setup wizard first.")
		return
	ctx.company = ctx.s.company
	step("Items, customers, supplier, moulders, patterns", lambda: masters(ctx))
	step("Machines (Assets)", lambda: machines(ctx))
	days = working_days(9)
	ctx.d0 = days[0]
	step("Opening stock", lambda: opening_stock(ctx, add_days(days[0], -1)))
	step("Purchase Order → Purchase Receipt (pig iron)", lambda: purchase(ctx, days[0]))
	step("Sales Orders", lambda: sales_orders(ctx, days[0]))
	ctx.reading = 152000.0
	step("Meter opening reading", lambda: meter(ctx, add_days(days[0], -1), 0))
	for i, d in enumerate(days):
		last = i == len(days) - 1
		step(f"{d}: heats", lambda d=d, i=i, last=last: day_heats(ctx, d, i, last))
		step(f"{d}: sand plant", lambda d=d, i=i: sand(ctx, d, i))
		step(f"{d}: production report", lambda d=d, i=i: production(ctx, d, i))
		step(f"{d}: shot blast", lambda d=d: shot_blast(ctx, d))
		if not last:
			step(f"{d}: first line inspection", lambda d=d, i=i: fli(ctx, d, i))
			step(f"{d}: finishing", lambda d=d, i=i: finishing(ctx, d, i))
			step(f"{d}: spectro", lambda d=d, i=i: spectro(ctx, d, i))
			step(f"{d}: meter reading", lambda d=d: meter(ctx, d, 1))
		if i in (3, 6):
			step(f"{d}: load test + delivery", lambda d=d: dispatch(ctx, d))
	mid = days[len(days) // 2]
	step("Cupola heat", lambda: cupola(ctx, mid))
	step("Shop-floor records", lambda: shop_floor(ctx, mid))
	step("Lab and QC records", lambda: lab(ctx, mid))
	step("Maintenance", lambda: maintenance(ctx, mid))
	step("Draft heat being charged now", lambda: draft_heat(ctx))
	report = "\n".join(LOG)
	print(report)
	print("\nDemo data ready. Open /app/foundry")
	fails = sum(1 for line in LOG if line.startswith("FAIL"))
	if fails:
		frappe.log_error(title=f"EDCONS demo data: {fails} step(s) failed", message=report)
	if notify_user:
		summary = "\n".join(line.split("\n")[0] for line in LOG)
		frappe.publish_realtime(
			"msgprint",
			{
				"title": "EDCONS demo data",
				"indicator": "orange" if fails else "green",
				"message": (f"{fails} step(s) failed; full details are in Error Log.<br>" if fails else "All steps OK.<br>")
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
	try:
		fn()
		frappe.db.commit()
		LOG.append(f"OK    {title}")
	except Exception:
		frappe.db.rollback(save_point=sp)
		LOG.append(f"FAIL  {title}\n{traceback.format_exc(limit=3)}")


def new(doc, submit=False):
	d = frappe.get_doc(doc)
	d.flags.ignore_permissions = True
	d.insert()
	if submit:
		d.submit()
	return d


def working_days(n):
	days, d = [], getdate(nowdate())
	while len(days) < n:
		if d.weekday() != 6:  # Sunday off
			days.insert(0, d)
		d = add_days(d, -1)
	return [str(x) for x in days]


def non_group(doctype, fallback):
	return frappe.db.get_value(doctype, {"is_group": 0}, "name") or fallback


def latest_heat(item_code, upto, stages=None):
	"""Most recent submitted heat that produced this item on or before `upto`."""
	cond = " and h.stage in %(stages)s" if stages else ""
	r = frappe.db.sql(
		f"""select l.heat from `tabFoundry Production Line` l
		join `tabFoundry Production Report` p on p.name = l.parent
		join `tabFoundry Heat` h on h.name = l.heat
		where p.docstatus = 1 and l.heat_type = 'Foundry Heat' and l.item_code = %(item)s and p.posting_date <= %(upto)s{cond}
		order by p.posting_date desc, p.creation desc limit 1""",
		{"item": item_code, "upto": upto, "stages": tuple(stages or ())},
	)
	return r[0][0] if r else None


# ------------------------------------------------------------------ masters
def masters(ctx):
	s = ctx.s
	uom_kg = "Kg" if frappe.db.exists("UOM", "Kg") else "Nos"
	for code, name, group, uom, rate, _q in RAW:
		if not frappe.db.exists("Item", code):
			new({"doctype": "Item", "item_code": code, "item_name": name, "item_group": group, "stock_uom": uom_kg if uom == "Kg" else "Nos",
				"is_stock_item": 1, "valuation_rate": rate, "standard_rate": rate,
				"spare_area": "Moulding" if group.startswith("Repair") else None})
	for code, name, group, bw, lc, rate, _c in CASTINGS:
		if not frappe.db.exists("Item", code):
			new({"doctype": "Item", "item_code": code, "item_name": name, "item_group": group, "stock_uom": "Nos", "is_stock_item": 1,
				"is_casting": 1, "casting_material": "DI", "metal_grade": "GJS-500-7", "load_class": lc or None, "book_weight": bw,
				"casting_marking": "EDCONS / EN 124 / " + (lc or "DI"), "valuation_rate": round(bw * 68), "standard_rate": rate})
	cg = non_group("Customer Group", "All Customer Groups")
	terr = non_group("Territory", "All Territories")
	ctx.customers = {}
	for code, name in CUSTOMERS:
		if not frappe.db.exists("Customer", name):
			new({"doctype": "Customer", "customer_name": name, "customer_code": code, "customer_group": cg, "territory": terr, "customer_type": "Company"})
		ctx.customers[code] = name
	if not frappe.db.exists("Supplier", "Demo Kolkata Pig Iron Co"):
		new({"doctype": "Supplier", "supplier_name": "Demo Kolkata Pig Iron Co", "supplier_group": non_group("Supplier Group", "All Supplier Groups")})
	if not frappe.db.exists("Supplier", "Demo Maintenance Contractor"):
		new({"doctype": "Supplier", "supplier_name": "Demo Maintenance Contractor", "supplier_group": non_group("Supplier Group", "All Supplier Groups")})
	for name, mtype, basis, rate in MOULDERS:
		if not frappe.db.exists("Foundry Moulder", name):
			new({"doctype": "Foundry Moulder", "moulder_name": name, "moulder_type": mtype, "rate_basis": basis, "default_rate": rate, "enabled": 1})
	for code, name, _g, bw, _lc, _r, cust in CASTINGS:
		if not frappe.db.exists("Foundry Pattern", {"item_code": code}):
			new({"doctype": "Foundry Pattern", "pattern_details": f"Pattern for {name}", "item_code": code, "customer": ctx.customers[cust],
				"pattern_material": "Aluminium", "pattern_weight": round(bw * 0.6, 1), "condition": "Good", "receiving_date": add_days(nowdate(), -60),
				"receiving_qty": 1, "casting_required": 500, "challan_no": f"CH-{RNG.randint(1000, 9999)}"})
	# point the settings at the demo items (only where empty)
	for field, item in (("pig_iron_item", "PIG IRON"), ("ci_scrap_item", "CI SCRAP"), ("new_scrap_item", "MS SCRAP"), ("burnt_scrap_item", "CI SCRAP"),
		("coke_item", "HARD COKE"), ("limestone_item", "LIME STONE"), ("bentonite_item", "BENTONITE"), ("coal_dust_item", "COAL DUST"), ("new_sand_item", "NEW SAND")):
		if not s.get(field):
			s.set(field, item)
	s.flags.ignore_permissions = True
	s.save()
	ctx.s = frappe.get_doc("Foundry Settings")


def machines(ctx):
	ctx.assets = {}
	for name, code, critical in MACHINES:
		ex = frappe.db.get_value("Asset", {"asset_name": name}, "name")
		if not ex:
			a = frappe.new_doc("Asset")
			a.update({"asset_name": name, "company": ctx.company, "machine_code": code, "critical_machine": critical, "is_existing_asset": 1})
			# demo machines are records only (no fixed-asset accounting), so skip the asset validations
			a.flags.update({"ignore_validate": True, "ignore_mandatory": True, "ignore_links": True, "ignore_permissions": True})
			a.insert()
			ex = a.name
		ctx.assets[name] = ex


def opening_stock(ctx, d):
	s = ctx.s
	se = frappe.new_doc("Stock Entry")
	se.update({"stock_entry_type": "Material Receipt", "purpose": "Material Receipt", "company": ctx.company, "set_posting_time": 1, "posting_date": d,
		"remarks": "Demo opening stock"})
	for code, _n, group, _u, rate, qty in RAW:
		if qty:
			wh = s.consumable_warehouse if group.startswith("Repair") else s.rm_warehouse
			se.append("items", {"item_code": code, "qty": qty, "t_warehouse": wh, "basic_rate": rate, "set_basic_rate_manually": 1})
	se.flags.ignore_permissions = True
	se.insert()
	se.submit()


def purchase(ctx, d):
	from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

	po = new({"doctype": "Purchase Order", "supplier": "Demo Kolkata Pig Iron Co", "company": ctx.company, "transaction_date": add_days(d, -3),
		"schedule_date": add_days(d, -1),
		"items": [{"item_code": "PIG IRON", "qty": 12000, "rate": 48, "warehouse": ctx.s.rm_warehouse, "schedule_date": add_days(d, -1)}]}, submit=True)
	pr = make_purchase_receipt(po.name)
	pr.posting_date = add_days(d, -1)
	pr.set_posting_time = 1
	pr.supplier_delivery_note = "TRK-WB-4471"
	pr.flags.ignore_permissions = True
	pr.insert()
	pr.submit()
	new({"doctype": "Material Request", "material_request_type": "Purchase", "company": ctx.company, "transaction_date": d, "schedule_date": add_days(d, 7),
		"items": [{"item_code": "FESIMG", "qty": 500, "warehouse": ctx.s.rm_warehouse, "schedule_date": add_days(d, 7)}]})


def sales_orders(ctx, d):
	lines = {}
	for code, _n, _g, _bw, _lc, rate, cust in CASTINGS:
		qty = {"MHC-600-D400": 120, "MHC-450-D400": 150, "GRATING-750-D400": 120, "FLANGE-DN300": 300, "BH-286085": 80}[code]
		lines.setdefault(cust, []).append({"item_code": code, "qty": qty, "rate": rate, "warehouse": ctx.s.fg_warehouse, "delivery_date": add_days(nowdate(), 21)})
	ctx.so = {}
	for cust, items in lines.items():
		so = new({"doctype": "Sales Order", "customer": ctx.customers[cust], "company": ctx.company, "transaction_date": add_days(d, -2),
			"delivery_date": add_days(nowdate(), 21), "po_no": f"PO/{cust}/2026/{RNG.randint(100, 999)}", "items": items}, submit=True)
		ctx.so[cust] = so.name


# ------------------------------------------------------------------ daily flow
def day_heats(ctx, d, i, last):
	s = ctx.s
	if ctx.heats is None:
		ctx.heats = {}
	ctx.heats[d] = []
	for n, (furnace, cap) in enumerate((("IF-1000", 1000), ("IF-400", 400))):
		f = cap / 1000.0
		ret = min(350 * f, max(stock_qty(s.di_return_item, s.return_warehouse, d) - 20, 0))
		ret = int(ret // 10 * 10)
		pig, ms = 320 * f, 180 * f
		ci = cap - pig - ms - ret
		charges = [("PIG IRON", "Metallic", pig), ("MS SCRAP", "Metallic", ms), ("CI SCRAP", "Metallic", ci)]
		if ret:
			charges.append((s.di_return_item, "Metallic", ret))
		charges += [("CARBURISER", "Addition", 10 * f), ("FESIMG", "Addition", 14 * f), ("FESI INOCULANT", "Addition", 8 * f), ("FERRO MANGANESE", "Addition", 3 * f)]
		off_grade = i == 4 and n == 0  # one heat comes out off grade, to show the alert
		start_h = 7 + n * 3
		h = new({
			"doctype": "Foundry Heat", "posting_date": d, "shift": "Day", "furnace": furnace, "grade": "GJS-500-7", "material": "DI",
			"charges": [{"item_code": c, "category": cat, "qty_kg": round(q, 1), "warehouse": s.return_warehouse if c == s.di_return_item else s.rm_warehouse} for c, cat, q in charges],
			"start_time": f"{start_h:02d}:10:00", "tapping_time": f"{start_h + 1:02d}:{RNG.randint(0, 40):02d}:00",
			"tapping_temp": 1560 if off_grade else RNG.randint(1495, 1530), "pouring_temp_first": RNG.randint(1430, 1450), "pouring_temp_last": RNG.randint(1375, 1395),
			"pouring_time": f"{start_h + 1:02d}:45",
			"c_pct": round(RNG.uniform(3.55, 3.7), 2), "si_pct": round(RNG.uniform(2.35, 2.6), 2), "mn_pct": round(RNG.uniform(0.18, 0.3), 2),
			"p_pct": 0.03, "s_pct": 0.012, "mg_pct": 0.025 if off_grade else round(RNG.uniform(0.038, 0.05), 3),
			"units_consumed": round(cap / 1000 * RNG.uniform(585, 650)), "remarks": "Demo heat",
		}, submit=True)
		ctx.heats[d].append(h.name)


def draft_heat(ctx):
	s = ctx.s
	new({"doctype": "Foundry Heat", "posting_date": nowdate(), "shift": "Day", "furnace": "IF-1000", "grade": "GJS-500-7", "material": "DI",
		"charges": [{"item_code": "PIG IRON", "category": "Metallic", "qty_kg": 320, "warehouse": s.rm_warehouse},
			{"item_code": "MS SCRAP", "category": "Metallic", "qty_kg": 180, "warehouse": s.rm_warehouse},
			{"item_code": "CI SCRAP", "category": "Metallic", "qty_kg": 500, "warehouse": s.rm_warehouse}],
		"start_time": "15:05:00", "remarks": "Being charged now (not yet submitted)"})


def production(ctx, d, i):
	heats = ctx.heats.get(d) or []
	if not heats:
		return
	last = d == str(getdate(nowdate()))
	if last:
		heats = heats[:1]  # today: only the first heat has been knocked out so far
	lines, ret = [], 0
	for n, heat in enumerate(heats):
		metallic = flt(frappe.db.get_value("Foundry Heat", heat, "total_metallic"))
		far = metallic * RNG.uniform(0.70, 0.76)
		for k, (item, share) in enumerate(MIXES[(i + n) % len(MIXES)]):
			bw = [c[3] for c in CASTINGS if c[0] == item][0]
			cust = [c[6] for c in CASTINGS if c[0] == item][0]
			nos = max(int(far * share / bw), 1)
			rej = 1 if (k == 0 and (i + n) % 2 == 0 and nos > 3) else 0
			lines.append({"heat_type": "Foundry Heat", "heat": heat, "customer": ctx.customers[cust], "item_code": item, "book_weight": bw,
				"moulder": MOULDERS[(i + n + k) % len(MOULDERS)][0], "nos": nos, "rejected_nos": rej, "defect": "Blow Hole" if rej else None,
				"sales_order": ctx.so.get(cust)})
		ret += metallic * 0.20
	new({"doctype": "Foundry Production Report", "posting_date": d, "shift": "Day", "material": "DI", "lines": lines,
		"return_metal_kg": round(ret), "remarks": "Demo production"}, submit=True)


def shot_blast(ctx, d):
	from edcons_foundry.foundry_production.doctype.shot_blast_log.shot_blast_log import get_pending

	rows = get_pending()
	if not rows:
		return
	new({"doctype": "Shot Blast Log", "posting_date": d, "shift": "Day", "machine": (getattr(ctx, "assets", {}) or {}).get("Shot Blasting Machine"),
		"manpower": 3, "time_from": "10:00:00", "time_to": "16:30:00",
		"lines": [dict(r, cycle_no=k + 1) for k, r in enumerate(rows)], "remarks": "Demo"}, submit=True)


def fli(ctx, d, i):
	from edcons_foundry.foundry_quality.doctype.first_line_inspection.first_line_inspection import get_pending

	rows = [r for r in get_pending(d) if cint(r.get("received_qty")) > 0]
	if not rows:
		return
	for k, r in enumerate(rows):
		if k % 3 == 0 and r["received_qty"] >= 8:
			r["rej_pouring"], r["defect"] = 1, "Cold Shut"
		elif k % 4 == 1 and r["received_qty"] >= 8:
			r["rej_shot_blast"], r["defect"] = 1, "Sand Inclusion"
		r["weight_found"] = round(flt(r.get("weight_required")) * RNG.uniform(0.98, 1.03), 1)
	new({"doctype": "First Line Inspection", "posting_date": d, "shift": "Day", "items": rows, "remarks": "Demo"}, submit=True)


def finishing(ctx, d, i):
	from edcons_foundry.foundry_quality.doctype.finishing_inspection.finishing_inspection import get_stock

	rows = get_stock(d)
	if not rows:
		return
	for k, r in enumerate(rows):
		total = cint(r["old_uf_stock"]) + cint(r["casting_recd_uf"])
		rej = 1 if (k == 0 and total > 6 and i % 2) else 0
		r["rejection"] = rej
		r["defect"] = "Grinding Damage" if rej else None
		r["finish_done"] = int((total - rej) * 0.85)
		r["heat"] = latest_heat(r["item_code"], d)
		r["setting"] = "OK"
	new({"doctype": "Finishing Inspection", "posting_date": d, "shift": "Day", "items": rows, "remarks": "Demo"}, submit=True)


def spectro(ctx, d, i):
	for heat in ctx.heats.get(d) or []:
		h = frappe.db.get_value("Foundry Heat", heat, ["c_pct", "si_pct", "mn_pct", "mg_pct"], as_dict=True)
		new({"doctype": "Spectro Analysis", "heat_type": "Foundry Heat", "heat": heat, "posting_date": d, "sample_type": "Final", "grade": "GJS-500-7",
			"c": h.c_pct, "si": h.si_pct, "mn": h.mn_pct, "p": 0.03, "s": 0.012, "cr": 0.04, "cu": 0.05, "mg": h.mg_pct, "ni": 0.02, "mo": 0.01}, submit=True)


def sand(ctx, d, i):
	batches = []
	for b in range(6):
		bad = i == 2 and b == 3
		batches.append({"batch_no": str(b + 1), "time": f"{8 + b}:15:00", "mould_type": "FM" if b < 4 else "Hand", "new_sand": 50, "used_sand": 950,
			"dry_mixing_sec": 15, "wet_mixing_sec": 130, "water_addition_sec": 40, "sample_sand_gm": 110,
			"moisture": 4.2 if bad else round(RNG.uniform(3.25, 3.55) if b < 4 else RNG.uniform(3.6, 4.3), 2),
			"compactability": RNG.randint(39, 44) if b < 4 else RNG.randint(42, 52), "gcs": RNG.randint(1100, 1400) if b < 4 else RNG.randint(700, 900),
			"permeability": RNG.randint(160, 190), "mould_hardness": RNG.randint(85, 92) if b < 4 else RNG.randint(65, 75)})
	new({"doctype": "Sand Mix Batch Log", "posting_date": d, "shift": "Day", "batches": batches}, submit=True)


def meter(ctx, d, add):
	if add:
		melted = flt(frappe.db.sql("select sum(total_metallic) from `tabFoundry Heat` where docstatus=1 and posting_date=%s", d)[0][0])
		ctx.reading += melted / 1000 * RNG.uniform(590, 660)
	new({"doctype": "Meter Reading", "meter": "Furnace VCB", "reading_date": d, "reading_time": "22:00:00", "reading": round(ctx.reading, 1), "multiplier": 1})


def dispatch(ctx, d):
	from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note

	so = ctx.so["SIP"]
	fg = ctx.s.fg_warehouse
	lines = frappe.get_all("Sales Order Item", filters={"parent": so}, fields=["item_code"])
	lt = new({"doctype": "Load Test Report", "ref_no": f"ECPL/TC/2026/{RNG.randint(60, 99):03d}", "posting_date": d, "customer": ctx.customers["SIP"],
		"sales_order": so, "lines": [{"item_code": l.item_code, "material": "DI", "standard": "EN 124",
			"load_class": frappe.db.get_value("Item", l.item_code, "load_class"), "applied_load_kn": 410, "block_dia_mm": 250, "duration_sec": 30,
			"observation": "No crack, no permanent set"} for l in lines]}, submit=True)
	dn = make_delivery_note(so)
	dn.posting_date = d
	dn.set_posting_time = 1
	dn.lr_no = f"WB-23-{RNG.randint(1000, 9999)}"
	keep = []
	for it in dn.items:
		avail = stock_qty(it.item_code, fg, d)
		qty = min(flt(it.qty), int(avail * 0.8))
		if qty > 0:
			it.qty = qty
			it.warehouse = fg
			it.foundry_heat = latest_heat(it.item_code, d, stages=("In Finished Goods", "Inspected"))
			keep.append(it)
	if not keep:
		return
	dn.set("items", keep)
	dn.flags.ignore_permissions = True
	dn.insert()
	dn.submit()
	try:
		from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_invoice

		si = make_sales_invoice(dn.name)
		si.posting_date = d
		si.set_posting_time = 1
		si.flags.ignore_permissions = True
		si.insert()
		si.submit()
	except Exception:
		LOG.append("NOTE  Sales Invoice from the delivery note was skipped (check income/debtor accounts)")


# ------------------------------------------------------------------ one-off records
def cupola(ctx, d):
	new({"doctype": "Cupola Heat", "posting_date": d, "furnace": "Cupola", "heat_no": "C-118", "grade": "FG 260", "fire_on": "06:30:00", "first_blow": "07:10:00",
		"final_blow": "11:40:00", "first_metal_out": "07:35:00", "furnace_drop": "12:00:00", "hard_coke_bed_kg": 350,
		"charges": [{"charge_no": k + 1, "pig": 100, "ci_scrap": 150, "new_scrap": 50, "burnt": 0, "hard_coke": 40, "lime_stone": 12} for k in range(6)],
		"remarks": "Demo cupola heat for grey iron"}, submit=True)


def shop_floor(ctx, d):
	heat = (ctx.heats.get(d) or [None])[0]
	new({"doctype": "Moulding Checklist", "posting_date": d, "shift": "Day", "contractor": "Group A", "machine": ctx.assets.get("FM Moulding Machine"),
		"item_code": "MHC-600-D400", "lines": [{"time": f"{8 + k}:00:00", "top": 6 + k % 2, "bottom": 6, "remarks": ""} for k in range(8)]})
	pat = frappe.db.get_value("Foundry Pattern", {"item_code": "MHC-600-D400"})
	new({"doctype": "Hand Moulding Checklist", "posting_date": d, "lines": [{"pattern": pat, "marking_india": 1, "marking_kiswok": 0, "marking_en124": 1,
		"marking_size": 1, "marking_grade": "DI", "load_class": "D400", "badges_ok": 1, "heat_date_code": f"{heat or 'HT'} / {d}", "pattern_condition": "OK",
		"pattern_checkers": "OK", "in_gates": "OK", "core_print": "OK", "key_hole": "OK", "core_box": "OK"}], "remarks": "Demo"})
	new({"doctype": "Labour Deployment", "posting_date": d, "shift": "Day", "group_name": "Group A", "lines": [
		{"worker_name": "Raju Das", "profile": "Moulder", "mc_operator": 1}, {"worker_name": "Sanjay Mondal", "profile": "Crane", "crane": 1},
		{"worker_name": "Bapi Ghosh", "profile": "Helper", "pouring": 1, "knockout": 1}, {"worker_name": "Abdul Karim", "profile": "Sand", "sand_mixture": 1},
		{"worker_name": "Tapas Roy", "profile": "Core", "core": 1, "box_closing": 1}]})
	if heat:
		new({"doctype": "Pouring Log", "posting_date": d, "shift": "Day", "lines": [
			{"heat": heat, "item_code": "MHC-600-D400", "pouring_time_sec": 22, "good_casting_weight": 85.4, "pouring_by": "Crane", "pouring_type": "SP"},
			{"heat": heat, "item_code": "MHC-450-D400", "pouring_time_sec": 14, "good_casting_weight": 45.2, "pouring_by": "Hand", "pouring_type": "SP"}]})
	new({"doctype": "Casting Weight Log", "posting_date": d, "lines": [
		{"item_code": "MHC-600-D400", **{f"weight_{k}": round(85 * RNG.uniform(0.99, 1.03), 1) for k in range(1, 7)}},
		{"item_code": "GRATING-750-D400", **{f"weight_{k}": round(38 * RNG.uniform(0.98, 1.02), 1) for k in range(1, 7)}}]})
	new({"doctype": "Grinding Report", "posting_date": d, "shift": "Day", "lines": [
		{"worker_name": "Mintu Sheikh", "item_code": "MHC-600-D400", "job": "W", "pcs": 14},
		{"worker_name": "Gopal Pal", "item_code": "FLANGE-DN300", "job": "W", "pcs": 40}]})
	new({"doctype": "Visual Inspection", "posting_date": d, "lines": [
		{"item_code": "MHC-600-D400", "qty_checked": 20, "heat_code": heat or "", "marking": "OK", "shrinkage": "OK", "cold_shut": "OK", "sandfall": "OK",
			"mismatch": "OK", "core": "OK", "keyhole_sand_free": "OK", "fitment_rocking": "OK", "setting_height_mm": 100, "weight_kg": 85.6},
		{"item_code": "GRATING-750-D400", "qty_checked": 15, "heat_code": heat or "", "marking": "OK", "shrinkage": "OK", "cold_shut": "Not OK", "sandfall": "OK",
			"mismatch": "OK", "core": "OK", "keyhole_sand_free": "OK", "fitment_rocking": "OK", "remarks": "1 pc cold shut on rib"}]})


def lab(ctx, d):
	heat = (ctx.heats.get(d) or [None])[0]
	if heat:
		new({"doctype": "Tensile Test", "heat": heat, "posting_date": d, "bar_type": "Y-Block", "uts": 548, "proof_stress": 341, "elongation_pct": 9.5,
			"hardness_bhn": 192}, submit=True)
		new({"doctype": "Microstructure Test", "heat": heat, "posting_date": d, "sample": "Y-block", "nodularity_pct": 86, "nodule_count": 180,
			"nodule_size": "6-7", "graphite_form": "VI", "ferrite_pct": 45, "pearlite_pct": 55, "carbides_pct": 0}, submit=True)
	new({"doctype": "Sand Test", "posting_date": d, "sample_from": "Mixer", "specification": "FM Mould - PR 46", "moisture": 3.4, "gcs": 1250,
		"compactability": 41, "permeability": 172, "loi": 5.9, "vm": 3.1, "active_clay": 9.1, "total_clay": 12.2, "mould_hardness": 88, "afs_no": 58})
	pat = frappe.db.get_value("Foundry Pattern", {"item_code": "GRATING-750-D400"})
	new({"doctype": "Pattern Inspection", "pattern": pat, "posting_date": d, "dimensions_ok": "OK", "marking_ok": "OK", "damage": "Minor",
		"shrinkage_allowance": "1 %", "result": "Repair", "remarks": "Rib corner chipped, send to pattern shop"})
	if ctx.assets.get("Spectrometer"):
		new({"doctype": "Instrument Calibration", "instrument": ctx.assets["Spectrometer"], "instrument_id": "SPECTRO-01", "measuring_range": "C 0-4.5 %",
			"least_count": "0.001 %", "calibration_date": add_days(nowdate(), -360), "frequency_months": 12, "agency": "Demo NABL Lab",
			"certificate_no": "NABL/CAL/2025/4411", "result": "Pass"})


def maintenance(ctx, d):
	from edcons_foundry.tasks import create_pm_jobs

	a = ctx.assets
	if a.get("VME Mixer"):
		new({"doctype": "PM Plan", "machine": a["VME Mixer"], "template": "PM - VME Mixer", "doc_no": "MAINT/8.5.1-1", "active": 1})
	if a.get("Shot Blasting Machine"):
		new({"doctype": "PM Plan", "machine": a["Shot Blasting Machine"], "template": "PM - Shot Blasting Machine", "doc_no": "MAINT/8.5.1-1", "active": 1})
	create_pm_jobs()
	job = frappe.get_all("PM Job", filters={"docstatus": 0, "frequency": "Weekly"}, pluck="name", limit=1)
	if job:
		j = frappe.get_doc("PM Job", job[0])
		for t in j.tasks:
			t.done = 1
			t.observation = "OK"
		j.completed_on = nowdate()
		j.flags.ignore_permissions = True
		j.save()
		j.submit()
	if a.get("Shot Blasting Machine"):
		bd = new({"doctype": "Breakdown Log", "equipment": a["Shot Blasting Machine"], "breakdown_time": f"{d} 11:20:00",
			"details": "Bucket elevator belt slipping, castings not lifting", "reason": "Worn V belt",
			"repair_procedure": "Replaced V belt and re-tensioned, bearing changed", "completion_time": f"{d} 13:05:00", "repaired_by": None,
			"spares": [{"item_code": "V BELT B-52", "qty": 2}, {"item_code": "BEARING 6205", "qty": 1}]})
		bd.submit()
		new({"doctype": "Shot Blast Wear Log", "posting_date": d, "machine": a["Shot Blasting Machine"], "hours_meter": 4120, "reason": "Routine blade change",
			"impeller_1_blades": 4, "impeller_2_blades": 2, "side_liner": 1})
	m = new({"doctype": "Machine Daily Checklist", "posting_date": d, "template": "FM Line Daily (PR 31)", "machine": a.get("FM Moulding Machine")})
	if m.tasks:
		for k, t in enumerate(m.tasks):
			for n in range(1, (cint(t.times_required) or 1) + 1):
				if k != 2 or n == 1:  # one task only done once out of twice → shows < 100 %
					t.set(f"time_{n}", f"{6 + n * 4}:00:00")
		m.flags.ignore_permissions = True
		m.save()
	new({"doctype": "Weekly Maintenance Book", "posting_date": d, "in_time": "09:00:00", "out_time": "18:00:00", "contractor": "Demo Maintenance Contractor",
		"workers": [{"worker_name": "Prakash Singh", "designation": "Fitter"}, {"worker_name": "Ajay Kumar", "designation": "Welder"}],
		"jobs": [{"job_description": "Knockout grid welding", "machine": a.get("FM Moulding Machine"), "remarks": "Done"},
			{"job_description": "EOT crane rail alignment", "machine": a.get("EOT Crane"), "remarks": "Done"}],
		"signed_by": "Prakash Singh"})


@frappe.whitelist()
def enqueue_demo():
	frappe.only_for("System Manager")
	frappe.enqueue("edcons_foundry.demo.make_demo_data", queue="long", timeout=3600, notify_user=frappe.session.user)
	return "Demo data is being created in the background. Refresh the Command Centre in 2-3 minutes."
