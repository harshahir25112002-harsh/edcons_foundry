# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, get_datetime, time_diff_in_seconds

from edcons_foundry.utils.foundry import (
	cancel_linked_stock_entries,
	default_company,
	get_settings,
	log_activity,
	make_stock_entry,
	month_start,
	notify,
	refresh_heat_results,
	require,
	valuation_rate,
)


class FoundryHeat(Document):
	def before_insert(self):
		self.set_heat_numbers()

	def validate(self):
		if not self.company:
			self.company = default_company()
		if self.grade and not self.material:
			self.material = frappe.db.get_value("Metal Grade", self.grade, "material")
		self.set_charge_values()
		self.set_melting_time()
		self.set_chemistry()
		self.set_power()

	# -------------------------------------------------------------- numbering
	def set_heat_numbers(self):
		start = month_start(self.posting_date)
		self.monthly_heat_no = (
			frappe.db.count("Foundry Heat", {"posting_date": [">=", start], "docstatus": ["<", 2]})
			+ 1
		)
		if not self.lining_heat_no and self.furnace:
			self.lining_heat_no = (frappe.db.get_value("Foundry Furnace", self.furnace, "last_lining_heat") or 0) + 1

	# -------------------------------------------------------------- charge
	def set_charge_values(self):
		s = get_settings()
		metallic = additions = cost = 0
		for row in self.charges:
			if not row.warehouse:
				row.warehouse = s.rm_warehouse
			if not flt(row.rate):
				row.rate = valuation_rate(row.item_code, row.warehouse)
			row.amount = flt(row.qty_kg) * flt(row.rate)
			cost += row.amount
			if row.category == "Addition":
				additions += flt(row.qty_kg)
			else:
				metallic += flt(row.qty_kg)
		self.total_metallic = metallic
		self.total_additions = additions
		self.total_charge_cost = cost
		self.cost_per_kg = cost / metallic if metallic else 0

	def set_melting_time(self):
		if self.start_time and self.tapping_time:
			secs = time_diff_in_seconds(str(self.tapping_time), str(self.start_time))
			if secs < 0:
				secs += 24 * 3600
			self.melting_minutes = int(secs / 60)

	def set_chemistry(self):
		if flt(self.c_pct) and flt(self.si_pct):
			self.ce_pct = flt(self.c_pct) + (flt(self.si_pct) + flt(self.p_pct)) / 3
		issues = check_against_grade(
			self.grade,
			{
				"c": self.c_pct,
				"si": self.si_pct,
				"mn": self.mn_pct,
				"p": self.p_pct,
				"s": self.s_pct,
				"mg": self.mg_pct,
				"ce": self.ce_pct,
			},
			tapping_temp=self.tapping_temp,
			pouring_temp=self.pouring_temp_last,
		)
		if self.grade and (flt(self.c_pct) or flt(self.tapping_temp)):
			self.chemistry_status = "Out of Range" if issues else "OK"
			self.chemistry_notes = "\n".join(issues)

	def set_power(self):
		self.kwh_per_mt = flt(self.units_consumed) / (flt(self.total_metallic) / 1000) if flt(self.total_metallic) else 0

	# -------------------------------------------------------------- submit
	def on_submit(self):
		s = get_settings()
		if not self.charges:
			frappe.throw(_("Add the charge items before submitting the heat"))
		if s.auto_stock_entries:
			require(s.rm_warehouse, "Raw Material Store")
			self.db_set(
				"stock_entry",
				make_stock_entry(
					self,
					"Material Issue",
					[
						{"item_code": r.item_code, "qty": r.qty_kg, "s_warehouse": r.warehouse or s.rm_warehouse, "foundry_heat": self.name}
						for r in self.charges
					],
					remarks=_("Furnace charge for heat {0}").format(self.name),
				),
			)
		self.db_set("stage", "Tapped")
		if self.furnace and self.lining_heat_no:
			frappe.db.set_value("Foundry Furnace", self.furnace, "last_lining_heat", self.lining_heat_no)
		log_activity(
			"Stock",
			_("{0} tapped at {1} °C: {2} kg charge issued from Raw Material Store, metal cost ₹{3}/kg").format(
				self.name, flt(self.tapping_temp, 0), flt(self.total_metallic + self.total_additions, 1), flt(self.cost_per_kg, 2)
			),
			self,
			"Foundry Heat submitted",
		)
		if self.chemistry_status == "Out of Range":
			notify(
				["Quality Manager", "Manufacturing Manager"],
				_("Heat {0} out of grade {1}: {2}").format(self.name, self.grade, (self.chemistry_notes or "").replace("\n", "; ")),
				self,
				"Tapping temperature or CE outside grade",
			)

	def on_cancel(self):
		cancel_linked_stock_entries(self)
		self.db_set("stage", "Charging")

	def on_update_after_submit(self):
		refresh_heat_results(self.name)


def check_against_grade(grade, chem, tapping_temp=None, pouring_temp=None):
	"""Return a list of human-readable deviations against the Metal Grade limits."""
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
	rng("Tapping temp", tapping_temp, g.tapping_temp_min, g.tapping_temp_max)
	rng("Pouring temp", pouring_temp, g.pouring_temp_min, 0)
	return issues


@frappe.whitelist()
def get_heat_journey(heat):
	"""Everything that happened to a heat, in order, for the 'Journey' dialog and Command Centre."""
	frappe.has_permission("Foundry Heat", "read", throw=True)
	events = []

	def add(time, title, doctype, name, detail=""):
		events.append({"time": str(time), "title": title, "doctype": doctype, "name": name, "detail": detail})

	h = frappe.get_doc("Foundry Heat", heat)
	add(h.creation, _("Charged"), "Foundry Heat", h.name, _("{0} kg metallic, {1} kg additions").format(flt(h.total_metallic, 1), flt(h.total_additions, 1)))
	if h.stock_entry:
		add(frappe.db.get_value("Stock Entry", h.stock_entry, "creation"), _("Charge issued from store"), "Stock Entry", h.stock_entry)
	for p in frappe.db.sql(
		"""select p.name, p.creation, sum(l.nos) nos, sum(l.weight) wt from `tabFoundry Production Report` p
		join `tabFoundry Production Line` l on l.parent = p.name
		where p.docstatus = 1 and l.heat = %s group by p.name, p.creation""",
		heat,
		as_dict=True,
	):
		add(p.creation, _("Poured and knocked out"), "Foundry Production Report", p.name, _("{0} castings, {1} kg").format(int(p.nos), flt(p.wt, 1)))
	for dt, title in (
		("Shot Blast Log", _("Shot blasted")),
		("First Line Inspection", _("First line inspection")),
		("Finishing Inspection", _("Finishing inspection")),
	):
		child = {
			"Shot Blast Log": "Shot Blast Line",
			"First Line Inspection": "First Line Inspection Item",
			"Finishing Inspection": "Finishing Inspection Item",
		}[dt]
		for r in frappe.db.sql(
			f"""select distinct p.name, p.creation from `tab{dt}` p join `tab{child}` c on c.parent = p.name
			where p.docstatus = 1 and c.heat = %s""",
			heat,
			as_dict=True,
		):
			add(r.creation, title, dt, r.name)
	for r in frappe.get_all(
		"Casting Rejection",
		filters={"heat": heat, "docstatus": 1},
		fields=["name", "creation", "qty", "defect", "stage"],
	):
		add(r.creation, _("Rejected"), "Casting Rejection", r.name, _("{0} pcs, {1} at {2}").format(r.qty, r.defect, r.stage))
	for dt in ("Spectro Analysis", "Microstructure Test", "Tensile Test"):
		for r in frappe.get_all(dt, filters={"heat": heat, "docstatus": 1}, fields=["name", "creation", "result"]):
			add(r.creation, dt, dt, r.name, r.result or "")
	for r in frappe.db.sql(
		"""select distinct d.name, d.creation, d.customer from `tabDelivery Note` d
		join `tabDelivery Note Item` i on i.parent = d.name where d.docstatus = 1 and i.foundry_heat = %s""",
		heat,
		as_dict=True,
	):
		add(r.creation, _("Dispatched"), "Delivery Note", r.name, r.customer)
	events.sort(key=lambda e: get_datetime(e["time"]))
	return {"heat": h.as_dict(), "events": events}
