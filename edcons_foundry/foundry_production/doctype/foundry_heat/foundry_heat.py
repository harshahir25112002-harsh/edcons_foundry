# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

"""Foundry Heat: one melting batch (about 1 ton). Charge → melt → Heat QC (spectro, alloy, retest)
→ pour into approved moulds → Casting Lots are made for you → heat closing (yield, variance)."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, now_datetime, nowdate, time_diff_in_seconds

from edcons_foundry.utils.foundry import (
	bump,
	cancel_stock_entries,
	check_against_grade,
	default_company,
	get_settings,
	item_route,
	liquid_item_for,
	log_activity,
	make_stock_entry,
	notify,
	pour_weight_per_piece,
	require,
	return_item_for,
	valuation_rate,
)

QC_ROLES = ("Quality Manager", "Foundry Supervisor", "Manufacturing Manager", "System Manager")


class FoundryHeat(Document):
	def validate(self):
		if not self.company:
			self.company = default_company()
		if self.grade:
			self.material = frappe.db.get_value("Metal Grade", self.grade, "material") or self.material or "DI"
		self.add_alloy_corrections()
		self.set_charge_values()
		self.set_melting()
		self.check_tests()
		self.validate_pourings()
		self.set_status()

	# -------------------------------------------------------------- charge
	def add_alloy_corrections(self):
		"""Alloy added after a failed test becomes a charge line by itself (stock is issued once, at submit)."""
		s = get_settings()
		by_test = {cint(r.from_test): r for r in self.charges if cint(r.from_test)}
		for t in self.tests:
			row = by_test.get(t.idx)
			if t.alloy_item and flt(t.alloy_qty) > 0:
				if not row:
					row = self.append("charges", {"category": "Correction", "from_test": t.idx})
				row.item_code = t.alloy_item
				row.qty_kg = t.alloy_qty
				row.warehouse = t.alloy_warehouse or row.warehouse or s.rm_warehouse
			elif row:
				self.remove(row)

	def set_charge_values(self):
		s = get_settings()
		return_items = {s.di_return_item, s.ci_return_item}
		metallic = additions = cost = customer_kg = remelt = 0
		for row in self.charges:
			if not row.warehouse:
				row.warehouse = s.rm_warehouse
			row.customer = frappe.db.get_value("Warehouse", row.warehouse, "foundry_customer") if row.warehouse else None
			if self.docstatus == 0 or not flt(row.rate):
				row.rate = valuation_rate(row.item_code, row.warehouse)
			row.amount = flt(row.qty_kg) * flt(row.rate)
			cost += row.amount
			if row.category == "Metallic":
				metallic += flt(row.qty_kg)
			else:
				additions += flt(row.qty_kg)
			if row.customer:
				customer_kg += flt(row.qty_kg)
			if row.item_code in return_items:
				remelt += flt(row.qty_kg)
		self.total_metallic = metallic
		self.total_additions = additions
		self.total_charge = metallic + additions
		self.total_cost = cost
		self.customer_metal_kg = customer_kg
		self.remelt_kg = remelt

	def set_melting(self):
		if self.start_time and self.tap_time:
			secs = time_diff_in_seconds(str(self.tap_time), str(self.start_time))
			if secs < 0:
				secs += 24 * 3600
			self.melting_minutes = int(secs / 60)
		if flt(self.molten_weight) > flt(self.total_charge) and flt(self.total_charge):
			frappe.throw(_("Molten metal ({0} kg) cannot be more than the charge ({1} kg)").format(self.molten_weight, self.total_charge))
		base = flt(self.molten_weight) or flt(self.total_metallic)
		self.kwh_per_mt = flt(self.power_kwh) / (base / 1000) if base and flt(self.power_kwh) else 0
		if flt(self.molten_weight):
			self.melting_loss_kg = flt(self.total_charge) - flt(self.molten_weight)
			self.melting_loss_pct = self.melting_loss_kg / flt(self.total_charge) * 100 if flt(self.total_charge) else 0
			self.cost_per_kg = flt(self.total_cost) / flt(self.molten_weight)
		else:
			self.melting_loss_kg = self.melting_loss_pct = 0
			self.cost_per_kg = flt(self.total_cost) / flt(self.total_charge) if flt(self.total_charge) else 0

	# -------------------------------------------------------------- heat QC
	def check_tests(self):
		notes = []
		for t in self.tests:
			if flt(t.c) and flt(t.si):
				t.ce = flt(t.c) + (flt(t.si) + flt(t.p)) / 3
			if not (flt(t.c) or flt(t.si) or flt(t.mg)):
				t.result, t.deviation = "", ""
				continue
			issues = check_against_grade(self.grade, t.as_dict())
			t.result = "Fail" if issues else "Pass"
			t.deviation = "; ".join(issues)
			notes.append(_("Test {0}: {1}").format(t.idx, t.deviation or _("within grade")))
		if self.tapping_temp and self.grade:
			g = frappe.get_cached_doc("Metal Grade", self.grade)
			if flt(g.tapping_temp_min) and flt(self.tapping_temp) < flt(g.tapping_temp_min):
				notes.append(_("Tapping temperature {0} below {1}").format(self.tapping_temp, g.tapping_temp_min))
		self.qc_notes = "\n".join(notes)
		last = self.last_test()
		if self.qc_status == "Approved" and last and last.result == "Fail":
			# a failed retest after approval takes the approval away
			self.qc_status = "Rejected"

	def last_test(self):
		tested = [t for t in self.tests if t.result]
		return tested[-1] if tested else None

	# -------------------------------------------------------------- pouring
	def validate_pourings(self):
		if not self.pourings:
			self.total_poured = self.leftover_kg = 0
			return
		if self.qc_status != "Approved":
			frappe.throw(_("No pouring until the Heat QC is approved. Approve the heat first (button Heat QC → Approve)."), title=_("Heat QC not approved"))
		need = {}
		for row in self.pourings:
			wo = frappe.db.get_value(
				"Work Order",
				row.work_order,
				["production_item", "docstatus", "status", "moulds_approved", "moulds_poured", "foundry_customer", "foundry_pattern"],
				as_dict=True,
			)
			if not wo or wo.docstatus != 1 or wo.status in ("Stopped", "Closed", "Cancelled"):
				frappe.throw(_("Row {0}: Work Order {1} is not open").format(row.idx, row.work_order))
			if frappe.db.get_value("Item", wo.production_item, "casting_material") not in (None, "", self.material):
				frappe.throw(_("Row {0}: {1} is not a {2} casting").format(row.idx, wo.production_item, self.material))
			row.item_code = wo.production_item
			row.customer = wo.foundry_customer
			row.moulds_available = cint(wo.moulds_approved) - cint(wo.moulds_poured)
			need[row.work_order] = need.get(row.work_order, 0) + cint(row.moulds_poured)
			if cint(row.moulds_poured) <= 0:
				frappe.throw(_("Row {0}: enter the moulds poured").format(row.idx))
			if not flt(row.pour_weight):
				cav = (cint(frappe.db.get_value("Foundry Pattern", wo.foundry_pattern, "cavities")) if wo.foundry_pattern else 0) or 1
				row.pour_weight = flt(cint(row.moulds_poured) * cav * pour_weight_per_piece(row.item_code), 1)
		for wo_name, qty in need.items():
			available = next(r.moulds_available for r in self.pourings if r.work_order == wo_name)
			if qty > available:
				frappe.throw(
					_("Work Order {0}: only {1} approved moulds are waiting, but {2} are poured. Record the moulds in a Moulding Entry first (rejected moulds are blocked).").format(
						wo_name, available, qty
					),
					title=_("Not enough approved moulds"),
				)
		self.total_poured = sum(flt(r.pour_weight) for r in self.pourings)
		if flt(self.molten_weight) and self.total_poured > flt(self.molten_weight) + 0.001:
			frappe.throw(_("Metal poured ({0} kg) is more than the molten metal tapped ({1} kg)").format(self.total_poured, self.molten_weight))
		self.leftover_kg = max(flt(self.molten_weight) - flt(self.total_poured), 0)

	def set_status(self):
		if self.docstatus != 0:
			return
		if self.qc_status == "Approved":
			self.status = "QC Approved"
		elif self.qc_status == "Rejected":
			self.status = "QC Rejected"
		elif self.tests:
			self.status = "QC Pending"
		else:
			self.status = "Charging"

	# -------------------------------------------------------------- submit = poured
	def before_submit(self):
		if self.qc_status != "Approved":
			frappe.throw(_("The Heat QC must be approved before pouring"))
		if not flt(self.molten_weight):
			frappe.throw(_("Enter the Molten Metal Tapped (kg)"))
		if not self.pourings:
			frappe.throw(_("Add the pouring rows (which Work Orders were poured)"))

	def on_submit(self):
		s = get_settings()
		require(s.melting_warehouse, "Melting Shop warehouse")
		liquid = liquid_item_for(self.material)
		# 1. the whole charge out of the stores, liquid metal into the melting shop (stock deducted once)
		rows = [
			{"item_code": r.item_code, "qty": r.qty_kg, "s_warehouse": r.warehouse, "foundry_heat": self.name}
			for r in self.charges
		]
		rows.append({"item_code": liquid, "qty": self.molten_weight, "t_warehouse": s.melting_warehouse, "is_finished_item": 1, "foundry_heat": self.name})
		se = make_stock_entry(self, "Repack", rows, remarks=_("Melt of heat {0}: charge → liquid metal").format(self.name), step="Melt")
		self.db_set("stock_entry", se)
		# 2. metal left in the ladle goes back as return metal
		if flt(self.leftover_kg) > 0.5:
			make_stock_entry(
				self,
				"Repack",
				[
					{"item_code": liquid, "qty": self.leftover_kg, "s_warehouse": s.melting_warehouse, "foundry_heat": self.name},
					{"item_code": return_item_for(self.material), "qty": self.leftover_kg, "t_warehouse": s.return_warehouse, "is_finished_item": 1, "foundry_heat": self.name},
				],
				remarks=_("Heat {0}: metal left after pouring → return metal").format(self.name),
				step="Leftover",
			)
		# 3. a Casting Lot per pouring row
		for row in self.pourings:
			lot = make_lot(self, row)
			frappe.db.set_value("Heat Pouring", row.name, "casting_lot", lot, update_modified=False)
			bump("Work Order", row.work_order, "moulds_poured", cint(row.moulds_poured))
		if self.furnace:
			bump("Workstation", self.furnace, "lining_heat_count", 1)
		link_remelt(self)
		self.db_set({"status": "Poured", "lots_count": len(self.pourings)})
		log_activity(
			"Production",
			_("{0} poured: {1} kg liquid metal into {2} work order(s), cost ₹{3}/kg").format(
				self.name, flt(self.total_poured, 1), len(self.pourings), flt(self.cost_per_kg, 2)
			),
			self,
			"Heat poured: lots created",
		)

	def on_cancel(self):
		lots = frappe.get_all("Casting Lot", filters={"heat": self.name}, fields=["name", "status"])
		moved = [l.name for l in lots if l.status != "Poured"]
		if moved:
			frappe.throw(_("Undo the shakeout of these lots first: {0}").format(", ".join(moved)))
		for row in self.pourings:
			bump("Work Order", row.work_order, "moulds_poured", -cint(row.moulds_poured))
		for l in lots:
			frappe.delete_doc("Casting Lot", l.name, ignore_permissions=True, force=True)
		cancel_stock_entries(self)
		if self.furnace:
			bump("Workstation", self.furnace, "lining_heat_count", -1)
		frappe.db.sql("update `tabLot Operation` set remelt_heat = null where remelt_heat = %s", self.name)
		self.db_set("status", "Cancelled")

	def on_update_after_submit(self):
		self.set_tensile()

	def set_tensile(self):
		if not (flt(self.uts) or flt(self.elongation) or flt(self.hardness)):
			result, notes = "Pending", ""
		else:
			g = frappe.get_cached_doc("Metal Grade", self.grade)
			issues = []
			if flt(g.uts_min) and flt(self.uts) < flt(g.uts_min):
				issues.append(_("UTS {0} below {1}").format(self.uts, g.uts_min))
			if flt(g.proof_min) and flt(self.proof_stress) and flt(self.proof_stress) < flt(g.proof_min):
				issues.append(_("Proof {0} below {1}").format(self.proof_stress, g.proof_min))
			if flt(g.elongation_min) and flt(self.elongation) < flt(g.elongation_min):
				issues.append(_("Elongation {0} below {1}").format(self.elongation, g.elongation_min))
			if flt(self.hardness) and flt(g.hardness_min) and flt(self.hardness) < flt(g.hardness_min):
				issues.append(_("Hardness {0} below {1}").format(self.hardness, g.hardness_min))
			if flt(self.hardness) and flt(g.hardness_max) and flt(self.hardness) > flt(g.hardness_max):
				issues.append(_("Hardness {0} above {1}").format(self.hardness, g.hardness_max))
			if flt(self.nodularity) and flt(g.nodularity_min) and flt(self.nodularity) < flt(g.nodularity_min):
				issues.append(_("Nodularity {0} below {1}").format(self.nodularity, g.nodularity_min))
			result, notes = ("Fail" if issues else "Pass"), "; ".join(issues)
		changed = result != frappe.db.get_value("Foundry Heat", self.name, "tensile_result")
		self.db_set({"tensile_result": result, "tensile_notes": notes}, update_modified=False)
		frappe.db.sql("update `tabCasting Lot` set tensile_result = %s where heat = %s", (result, self.name))
		if changed and result == "Fail":
			notify(["Quality Manager", "Manufacturing Manager"], _("Tensile test failed for heat {0}: {1}. Its lots cannot be approved.").format(self.name, notes), self, "Tensile fail blocks lots")


# ------------------------------------------------------------------ casting lots
def make_lot(heat, row):
	wo = frappe.get_doc("Work Order", row.work_order)
	item = frappe.db.get_value("Item", wo.production_item, ["item_name", "book_weight", "load_class"], as_dict=True)
	cav = cint(frappe.db.get_value("Foundry Pattern", wo.foundry_pattern, "cavities")) if wo.foundry_pattern else 0
	expected = cint(row.moulds_poured) * (cav or 1)
	lot = frappe.new_doc("Casting Lot")
	lot.update(
		{
			"heat": heat.name,
			"posting_date": heat.posting_date,
			"work_order": wo.name,
			"sales_order": wo.sales_order,
			"customer": wo.foundry_customer,
			"item_code": wo.production_item,
			"item_name": item.item_name,
			"marking": wo.foundry_marking,
			"pattern": wo.foundry_pattern,
			"grade": heat.grade,
			"book_weight": item.book_weight,
			"load_class": item.load_class,
			"moulds_poured": row.moulds_poured,
			"castings_expected": expected,
			"pour_weight": row.pour_weight,
			"pour_temp": row.pour_temp,
			"pour_ok": row.pour_ok,
			"tensile_result": heat.tensile_result or "Pending",
		}
	)
	lot.append(
		"operations",
		{
			"operation": "Pouring",
			"status": "Approved",
			"qty_in": expected,
			"qty_out": expected,
			"worker_type": heat.pour_worker_type or "Contractor",
			"contractor": heat.pour_contractor,
			"employee": heat.pour_employee,
			"approved_by": frappe.session.user,
			"approved_on": now_datetime(),
			"work_date": heat.posting_date,
		},
	)
	lot.append("operations", {"operation": "Shakeout", "status": "Pending"})
	for op in item_route(wo.production_item):
		lot.append("operations", {"operation": op, "status": "Pending"})
	lot.flags.ignore_permissions = True
	lot.insert()
	return lot.name


def link_remelt(heat):
	"""Return metal charged into this heat is matched (oldest first) to rejected castings waiting to be
	remelted, so each rejection shows the heat it went back into."""
	s = get_settings()
	kg = sum(flt(r.qty_kg) for r in heat.charges if r.item_code == return_item_for(heat.material) and r.warehouse == s.return_warehouse)
	if kg <= 0:
		return
	rows = frappe.db.sql(
		"""select o.name, o.rejected_qty * l.book_weight kg from `tabLot Operation` o
		join `tabCasting Lot` l on l.name = o.parent
		join `tabMetal Grade` g on g.name = l.grade
		where o.status = 'Approved' and o.rejected_qty > 0 and o.disposition = 'Remelt'
			and ifnull(o.remelt_heat, '') = '' and g.material = %s
		order by o.approved_on""",
		heat.material,
		as_dict=True,
	)
	for r in rows:
		if kg <= 0:
			break
		frappe.db.set_value("Lot Operation", r.name, "remelt_heat", heat.name, update_modified=False)
		kg -= flt(r.kg)


# ------------------------------------------------------------------ buttons
@frappe.whitelist()
def set_heat_qc(heat, decision, remarks=None):
	"""Heat QC decision: Approve (pouring allowed) or Reject (add alloy on the failed test row, then retest)."""
	if not set(QC_ROLES) & set(frappe.get_roles()):
		frappe.throw(_("Only Quality or a Foundry Supervisor can approve or reject a heat"))
	doc = frappe.get_doc("Foundry Heat", heat)
	if doc.docstatus != 0:
		frappe.throw(_("The heat is already poured"))
	doc.check_tests()
	last = doc.last_test()
	if decision == "Approve":
		if not last:
			frappe.throw(_("Add a spectro test before approving"))
		if last.result == "Fail":
			frappe.throw(_("The last test failed ({0}). Add alloy on that row, test again, then approve.").format(last.deviation))
		doc.qc_status = "Approved"
	else:
		doc.qc_status = "Rejected"
	doc.qc_approved_by = frappe.session.user
	doc.qc_time = now_datetime()
	doc.flags.ignore_permissions = True
	doc.save()
	if remarks:
		doc.add_comment("Comment", remarks)
	if decision != "Approve":
		notify(["Manufacturing Manager", "Foundry Supervisor"], _("Heat {0} rejected by QC: {1}. Add alloy and retest; no pouring until approved.").format(heat, (last.deviation if last else "")), doc, "Heat QC rejected")
	else:
		log_activity("Quality", _("Heat {0} approved by QC – ready to pour").format(heat), doc, "Heat QC approved")
	return doc.qc_status


@frappe.whitelist()
def open_work_orders(material=None):
	"""Work Orders with approved moulds waiting to be poured (for the pouring table)."""
	return frappe.db.sql(
		"""select wo.name, wo.production_item, wo.foundry_customer, wo.moulds_approved - wo.moulds_poured waiting
		from `tabWork Order` wo join `tabItem` i on i.name = wo.production_item
		where wo.docstatus = 1 and wo.status not in ('Stopped', 'Closed', 'Completed', 'Cancelled')
			and wo.moulds_approved > wo.moulds_poured and (%(m)s is null or i.casting_material = %(m)s)
		order by wo.creation""",
		{"m": material},
		as_dict=True,
	)


@frappe.whitelist()
def close_heat(heat):
	"""Heat closing: yield and variance from its lots. Done for you every night as well."""
	return refresh_heat_closing(heat, close=True)


def refresh_heat_closing(heat, close=False):
	h = frappe.db.get_value("Foundry Heat", heat, ["docstatus", "total_charge", "status", "leftover_kg"], as_dict=True)
	if not h or h.docstatus != 1:
		return None
	lots = frappe.get_all(
		"Casting Lot",
		filters={"heat": heat},
		fields=["name", "status", "book_weight", "runner_riser_kg", "castings_expected"],
	)
	good = good_kg = rejected_kg = runner = 0
	open_lots = 0
	for l in lots:
		ops = frappe.get_all("Lot Operation", filters={"parent": l.name, "parenttype": "Casting Lot"}, fields=["operation", "status", "rejected_qty", "qty_out"], order_by="idx")
		shake = next((o for o in ops if o.operation == "Shakeout"), None)
		if not shake or shake.status != "Approved":
			open_lots += 1
			continue
		finishing_rej = sum(cint(o.rejected_qty) for o in ops if o.status == "Approved" and o.operation not in ("Pouring", "Shakeout"))
		final_rej = cint(frappe.db.get_value("Casting Lot", l.name, "final_rejected")) if l.status in ("Approved", "Packed", "Dispatched") else 0
		lot_good = max(cint(shake.qty_out) - finishing_rej - final_rej, 0)
		good += lot_good
		good_kg += lot_good * flt(l.book_weight)
		rejected_kg += (cint(shake.rejected_qty) + finishing_rej + final_rej) * flt(l.book_weight)
		runner += flt(l.runner_riser_kg)
	charge = flt(h.total_charge)
	yld = good_kg / charge * 100 if charge else 0
	target = flt(get_settings().target_yield_pct)
	values = {
		"good_castings": good,
		"good_weight": good_kg,
		"rejected_weight": rejected_kg,
		"return_kg": runner + rejected_kg + flt(h.leftover_kg),
		"yield_pct": yld,
		"variance_pct": yld - target if target else 0,
	}
	if close:
		if open_lots:
			frappe.throw(_("{0} lot(s) of this heat are not shaken out yet").format(open_lots))
		values.update({"status": "Closed", "closed_on": nowdate()})
	frappe.db.set_value("Foundry Heat", heat, values, update_modified=False)
	return values
