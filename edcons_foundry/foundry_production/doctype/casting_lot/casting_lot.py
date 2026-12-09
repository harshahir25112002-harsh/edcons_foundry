# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

"""Casting Lot = Heat × Work Order. Made for you when a heat is poured. Carries the castings through
shakeout, every finishing step, final testing, packing and dispatch – one screen, one step at a time."""

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, now_datetime, nowdate

from edcons_foundry.utils.foundry import (
	SUPERVISOR_ROLES,
	bump,
	cancel_stock_entries,
	check_paid_rows_unchanged,
	get_settings,
	liquid_item_for,
	log_activity,
	make_stock_entry,
	make_work_order_manufacture,
	notify,
	rejects_stock_rows,
	return_item_for,
	set_labour,
)

EN124_LOAD_KN = {"A15": 15, "B125": 125, "C250": 250, "D400": 400, "E600": 600, "F900": 900}
LOCKED_STEP_FIELDS = ("operation", "rejected_qty", "rework_qty", "defect", "disposition", "qty_in", "qty_out", "status")
LOCKED_FINAL_FIELDS = ("approved_qty", "final_defect", "final_disposition", "applied_load_kn")
QUALITY_ROLES = ("Quality Manager", "Foundry Supervisor", "Manufacturing Manager", "System Manager")


class CastingLot(Document):
	def autoname(self):
		digits = re.sub(r"\D", "", (self.work_order or "").split("-")[-1]) or frappe.generate_hash(length=5)
		base = f"{self.heat}-{digits}"
		name, n = base, 2
		while frappe.db.exists("Casting Lot", name):
			name, n = f"{base}-{n}", n + 1
		self.name = name

	def validate(self):
		self.check_locked()
		self.check_step_order()
		self.set_quantities()
		self.set_labour_rows()
		check_paid_rows_unchanged(self, "operations")
		check_verify_rights(self, "operations")
		self.set_final_testing()
		self.set_packing()
		self.set_costs()
		self.set_status()

	def on_update(self):
		if self.load_test_result == "Fail" and not self.ncr:
			self.db_set("ncr", make_ncr(self))
			notify(
				["Quality Manager", "Manufacturing Manager"],
				_("Load test failed for lot {0} ({1}): lot blocked, NCR {2} raised").format(self.name, self.item_code, self.ncr),
				self,
				"Load test fail blocks lot + NCR",
			)

	# -------------------------------------------------------------- guards
	def check_locked(self):
		if self.is_new() or self.flags.allow_step_change:
			return
		before = self.get_doc_before_save()
		if not before:
			return
		old = {r.name: r for r in before.operations}
		now = {r.name for r in self.operations}
		for r in before.operations:
			if r.status == "Approved" and r.name not in now:
				frappe.throw(_("The approved step {0} cannot be removed. Use Undo Last Step.").format(r.operation))
		for r in self.operations:
			o = old.get(r.name)
			if not o:
				r.status = "Pending"
				continue
			if o.status == "Approved":
				for f in LOCKED_STEP_FIELDS:
					if str(o.get(f) or "") != str(r.get(f) or ""):
						frappe.throw(_("Step {0} ({1}) is approved and cannot change. Use Undo Last Step.").format(r.idx, r.operation))
			else:
				r.status = "Pending"
		if before.final_approved_on:
			for f in LOCKED_FINAL_FIELDS:
				if str(before.get(f) or "") != str(self.get(f) or ""):
					frappe.throw(_("The lot is final approved; {0} cannot change. Use Undo Last Step.").format(self.meta.get_label(f)))
		self.final_approved_by, self.final_approved_on = before.final_approved_by, before.final_approved_on

	def check_step_order(self):
		ops = self.operations
		if not ops or ops[0].operation != "Pouring" or len(ops) < 2 or ops[1].operation != "Shakeout":
			frappe.throw(_("The first two steps must be Pouring and Shakeout"))
		if any(r.operation in ("Pouring", "Shakeout") for r in ops[2:]):
			frappe.throw(_("Pouring and Shakeout can only be the first two steps"))
		pending_seen = False
		for r in ops:
			if r.status == "Pending":
				pending_seen = True
			elif pending_seen:
				frappe.throw(_("Steps are approved from the top. Row {0} ({1}) cannot be below a step that is still pending.").format(r.idx, r.operation))

	# -------------------------------------------------------------- quantities and labour
	def set_quantities(self):
		prev = None
		for r in self.operations:
			if r.operation == "Pouring":
				r.qty_in = r.qty_out = cint(self.castings_expected)
			else:
				if r.status != "Approved":
					r.qty_in = cint(prev)
				r.rejected_qty = max(cint(r.rejected_qty), 0)
				r.rework_qty = max(cint(r.rework_qty), 0)
				if r.rejected_qty > cint(r.qty_in):
					frappe.throw(_("Step {0} ({1}): rejected {2} is more than the {3} castings that came in").format(r.idx, r.operation, r.rejected_qty, r.qty_in))
				r.qty_out = cint(r.qty_in) - cint(r.rejected_qty)
			prev = r.qty_out
		all_done = all(r.status == "Approved" for r in self.operations)
		self.final_qty = cint(self.operations[-1].qty_out) if all_done else 0

	def set_labour_rows(self):
		bw = flt(self.book_weight)
		for r in self.operations:
			if r.status != "Approved" and (r.labour_basis or "Piece") in ("Piece", "Kg"):
				r.labour_qty = 0
			pieces = cint(r.qty_in) if r.operation == "Pouring" else cint(r.qty_out)
			kg = flt(self.pour_weight) if r.operation == "Pouring" else pieces * bw
			set_labour(r, r.operation, pieces, kg)

	# -------------------------------------------------------------- final testing
	def set_final_testing(self):
		self.load_class = self.load_class or frappe.db.get_value("Item", self.item_code, "load_class")
		self.load_test_required = 1 if self.load_class else 0
		self.required_load_kn = EN124_LOAD_KN.get(self.load_class or "", 0)
		if self.load_test_required and flt(self.applied_load_kn):
			self.load_test_result = "Pass" if flt(self.applied_load_kn) >= flt(self.required_load_kn) else "Fail"
		else:
			self.load_test_result = None
		if self.heat:
			self.tensile_result = frappe.db.get_value("Foundry Heat", self.heat, "tensile_result") or "Pending"
		if cint(self.approved_qty) < 0:
			self.approved_qty = 0
		if self.final_qty and cint(self.approved_qty) > cint(self.final_qty):
			frappe.throw(_("Approved qty {0} is more than the {1} castings at final QC").format(self.approved_qty, self.final_qty))
		self.final_rejected = max(cint(self.final_qty) - cint(self.approved_qty), 0) if cint(self.approved_qty) else 0

	def set_packing(self):
		if cint(self.packed_qty) and not self.final_approved_on:
			frappe.throw(_("Pack only after the final approval"))
		if cint(self.packed_qty) > cint(self.approved_qty):
			frappe.throw(_("Packed qty {0} is more than the approved qty {1}").format(self.packed_qty, self.approved_qty))
		self.balance_qty = max(cint(self.approved_qty) - cint(self.dispatched_qty), 0) if self.final_approved_on else 0

	def set_costs(self):
		s = get_settings()
		liquid_rate = flt(frappe.db.get_value("Foundry Heat", self.heat, "cost_per_kg")) if self.heat else 0
		returned = flt(self.runner_riser_kg) + sum(
			cint(r.rejected_qty) * flt(self.book_weight) for r in self.operations if r.status == "Approved" and r.disposition == "Remelt"
		)
		self.metal_cost = max(flt(self.pour_weight) * liquid_rate - returned * flt(s.return_metal_rate), 0)
		self.labour_cost = sum(flt(r.labour_amount) for r in self.operations)
		self.total_cost = flt(self.metal_cost) + flt(self.labour_cost)
		good = cint(self.approved_qty) or (cint(self.operations[-1].qty_out) if self.operations else 0)
		self.cost_per_piece = self.total_cost / good if good else 0

	def set_status(self):
		pending = next((r for r in self.operations if r.status != "Approved"), None)
		if self.final_approved_on:
			if cint(self.approved_qty) and cint(self.dispatched_qty) >= cint(self.approved_qty):
				self.status, self.next_step = "Dispatched", _("Done: all approved castings dispatched")
			elif cint(self.packed_qty):
				self.status = "Packed"
				self.next_step = _("Make the Delivery Note from the Sales Order: this lot is picked for you")
			else:
				self.status = "Approved"
				self.next_step = _("Pack: enter Packed Qty and No. of Packages, save, then Print → Casting Lot Label")
		elif self.load_test_result == "Fail":
			self.status = "Blocked"
			self.next_step = _("Blocked: load test failed. Close NCR {0}, then click Re-test").format(self.ncr or "")
		elif not pending:
			self.status = "Final QC"
			hint = []
			if self.load_test_required and not self.load_test_result:
				hint.append(_("load test ({0} kN)").format(self.required_load_kn))
			if self.tensile_result != "Pass" and get_settings().require_tensile:
				hint.append(_("tensile of heat {0} is {1}").format(self.heat, self.tensile_result))
			self.next_step = _("Final QC: tick the checks, enter Approved Qty, then Final Approve") + (" – " + ", ".join(hint) if hint else "")
		elif pending.operation == "Shakeout":
			self.status = "Poured"
			self.next_step = _("Shakeout: enter rejected castings and Runner / Riser Weight, then Approve Step")
		else:
			self.status = "Shaken Out" if pending.idx == 3 else "In Finishing"
			self.next_step = _("{0}: enter rejects and the worker, then Approve Step").format(pending.operation)


# ------------------------------------------------------------------ helpers
def step_key(row):
	return f"{row.operation}#{row.idx}"


def check_verify_rights(doc, table):
	if doc.is_new():
		return
	before = {r.name: r for r in (doc.get_doc_before_save() or frappe._dict()).get(table) or []}
	if set(SUPERVISOR_ROLES) & set(frappe.get_roles()):
		return
	for row in doc.get(table):
		old = before.get(row.name)
		if cint(row.verified) != cint(old.verified if old else 0):
			frappe.throw(_("Only a Foundry Supervisor can verify labour"))


def make_ncr(lot):
	proc = "Casting Load Test Failure"
	if not frappe.db.exists("Quality Procedure", proc):
		frappe.get_doc({"doctype": "Quality Procedure", "quality_procedure_name": proc}).insert(ignore_permissions=True)
	ncr = frappe.get_doc(
		{
			"doctype": "Non Conformance",
			"subject": _("Load test failed – lot {0}").format(lot.name),
			"procedure": proc,
			"status": "Open",
			"details": _(
				"<p>Lot <b>{0}</b>, heat {1}, item {2} ({3}), customer {4}.</p><p>Required load {5} kN, applied {6} kN: failed. The lot is blocked; nothing from it can be approved or dispatched.</p>"
			).format(lot.name, lot.heat, lot.item_code, lot.load_class, lot.customer or "-", lot.required_load_kn, lot.applied_load_kn),
		}
	)
	ncr.flags.ignore_permissions = True
	ncr.flags.ignore_mandatory = True
	ncr.insert()
	return ncr.name


def _load(lot):
	doc = frappe.get_doc("Casting Lot", lot)
	doc.check_permission("write")
	return doc


def _save(doc):
	doc.flags.allow_step_change = True
	doc.flags.ignore_permissions = True
	doc.save()


# ------------------------------------------------------------------ buttons
@frappe.whitelist()
def approve_step(lot):
	"""Approve the next pending step (shakeout or a finishing step) and move the stock."""
	doc = _load(lot)
	doc.validate()  # recompute with what is on screen (already saved by the form)
	if doc.status == "Blocked":
		frappe.throw(_("The lot is blocked"))
	row = next((r for r in doc.operations if r.status != "Approved"), None)
	if not row:
		frappe.throw(_("All steps are approved. Do the Final QC."))
	if cint(row.rejected_qty) and not row.defect:
		frappe.throw(_("Choose the defect for the {0} rejected castings").format(row.rejected_qty))
	s = get_settings()
	material = frappe.db.get_value("Metal Grade", doc.grade, "material") or "DI"
	bw = flt(doc.book_weight)
	if row.operation == "Shakeout":
		shakeout(doc, row, s, material, bw)
	elif cint(row.rejected_qty):
		purpose, rows = rejects_stock_rows(row.rejected_qty, doc.item_code, bw, row.disposition, material, s.wip_warehouse, doc.heat)
		make_stock_entry(doc, purpose, rows, posting_date=nowdate(), remarks=_("{0} rejects of lot {1} ({2})").format(row.operation, doc.name, row.disposition), step=step_key(row))
	row.status = "Approved"
	row.approved_by = frappe.session.user
	row.approved_on = now_datetime()
	row.work_date = nowdate()
	_save(doc)
	rate = cint(row.rejected_qty) / cint(row.qty_in) * 100 if cint(row.qty_in) else 0
	if rate > flt(s.rejection_alert_pct or 8):
		notify(
			["Quality Manager", "Manufacturing Manager"],
			_("{0} rejection {1}% in lot {2} ({3}, defect {4})").format(row.operation, round(rate, 1), doc.name, doc.item_code, row.defect or "-"),
			doc,
			"Rejection above limit",
		)
	log_activity("Production", _("Lot {0}: {1} approved – {2} good, {3} rejected").format(doc.name, row.operation, row.qty_out, row.rejected_qty or 0), doc, "Lot step approved")
	return doc.status


def shakeout(doc, row, s, material, bw):
	if not doc.work_order:
		frappe.throw(_("The lot has no Work Order"))
	runner = flt(doc.runner_riser_kg)
	if runner <= 0:
		frappe.throw(_("Weigh the runners and risers and enter the Runner / Riser Weight (kg)"))
	good = cint(row.qty_in) - cint(row.rejected_qty)
	rej_kg = cint(row.rejected_qty) * bw
	good_liquid = flt(doc.pour_weight) - runner - rej_kg
	if good_liquid < -0.5:
		frappe.throw(_("Runners ({0} kg) and rejected castings ({1} kg) weigh more than the metal poured ({2} kg)").format(runner, rej_kg, doc.pour_weight))
	if good <= 0:
		runner += max(good_liquid, 0)  # nothing good: all the metal comes back
		good_liquid = 0
	liquid = liquid_item_for(material)
	key = step_key(row)
	back = runner + (rej_kg if row.disposition == "Remelt" else 0)
	if back > 0:
		make_stock_entry(
			doc,
			"Repack",
			[
				{"item_code": liquid, "qty": back, "s_warehouse": s.melting_warehouse, "foundry_heat": doc.heat},
				{"item_code": return_item_for(material), "qty": back, "t_warehouse": s.return_warehouse, "is_finished_item": 1, "foundry_heat": doc.heat},
			],
			posting_date=nowdate(),
			remarks=_("Shakeout of lot {0}: runners, risers and rejects back to the Return Yard").format(doc.name),
			step=key,
		)
	if rej_kg and row.disposition in ("Scrap", "Dispose"):
		if row.disposition == "Scrap" and s.scrap_item:
			rows = [
				{"item_code": liquid, "qty": rej_kg, "s_warehouse": s.melting_warehouse, "foundry_heat": doc.heat},
				{"item_code": s.scrap_item, "qty": rej_kg, "t_warehouse": s.return_warehouse, "is_finished_item": 1, "foundry_heat": doc.heat},
			]
			make_stock_entry(doc, "Repack", rows, posting_date=nowdate(), step=key)
		else:
			make_stock_entry(doc, "Material Issue", [{"item_code": liquid, "qty": rej_kg, "s_warehouse": s.melting_warehouse, "foundry_heat": doc.heat}], posting_date=nowdate(), step=key)
	if good > 0:
		make_work_order_manufacture(doc, doc.work_order, good, liquid, max(good_liquid, 0.001), s.wip_warehouse, posting_date=nowdate(), step=key, heat=doc.heat)
		bump("Work Order", doc.work_order, "castings_good", good)
		if doc.pattern:
			bump("Foundry Pattern", doc.pattern, "castings_made", good)
			frappe.db.set_value("Foundry Pattern", doc.pattern, "last_used", nowdate(), update_modified=False)


@frappe.whitelist()
def final_approve(lot):
	"""Final QC passed: approved castings move to the Finished Goods Store; final rejects per disposition."""
	doc = _load(lot)
	if not set(QUALITY_ROLES) & set(frappe.get_roles()):
		frappe.throw(_("Only Quality or a Foundry Supervisor can give the final approval"))
	doc.validate()
	if doc.final_approved_on:
		frappe.throw(_("Already approved"))
	if any(r.status != "Approved" for r in doc.operations):
		frappe.throw(_("Approve every step first"))
	if doc.status == "Blocked":
		frappe.throw(_("The lot is blocked by a failed load test"))
	missing = [doc.meta.get_label(f) for f in ("visual_ok", "dimension_ok", "marking_ok") if not doc.get(f)]
	if missing:
		frappe.throw(_("Tick the final checks: {0}").format(", ".join(missing)))
	s = get_settings()
	if s.require_tensile and doc.tensile_result != "Pass":
		frappe.throw(_("The tensile test of heat {0} is {1}. Enter the test bar results on the heat first.").format(doc.heat, doc.tensile_result))
	if doc.load_test_required and doc.load_test_result != "Pass":
		frappe.throw(_("Enter the Applied Load of the load test ({0} kN needed)").format(doc.required_load_kn))
	if not cint(doc.approved_qty):
		doc.approved_qty = doc.final_qty
		doc.set_final_testing()
	if doc.final_rejected and not doc.final_defect:
		frappe.throw(_("Choose the defect for the {0} castings rejected at final QC").format(doc.final_rejected))
	material = frappe.db.get_value("Metal Grade", doc.grade, "material") or "DI"
	make_stock_entry(
		doc,
		"Material Transfer",
		[{"item_code": doc.item_code, "qty": doc.approved_qty, "s_warehouse": s.wip_warehouse, "t_warehouse": s.fg_warehouse, "foundry_heat": doc.heat}],
		posting_date=nowdate(),
		remarks=_("Lot {0} approved by final QC").format(doc.name),
		step="Final",
	)
	if doc.final_rejected:
		purpose, rows = rejects_stock_rows(doc.final_rejected, doc.item_code, doc.book_weight, doc.final_disposition, material, s.wip_warehouse, doc.heat)
		make_stock_entry(doc, purpose, rows, posting_date=nowdate(), remarks=_("Final QC rejects of lot {0}").format(doc.name), step="Final")
	bump("Work Order", doc.work_order, "castings_approved", cint(doc.approved_qty))
	doc.final_approved_by = frappe.session.user
	doc.final_approved_on = now_datetime()
	_save(doc)
	log_activity("Quality", _("Lot {0}: {1} castings approved into finished goods").format(doc.name, doc.approved_qty), doc, "Final QC approved")
	return doc.status


@frappe.whitelist()
def undo_last_step(lot):
	doc = _load(lot)
	if cint(doc.dispatched_qty):
		frappe.throw(_("Castings of this lot are already dispatched. Cancel the Delivery Note first."))
	if doc.final_approved_on:
		if cint(doc.packed_qty):
			frappe.throw(_("Clear the Packed Qty first"))
		cancel_stock_entries(doc, "Final")
		bump("Work Order", doc.work_order, "castings_approved", -cint(doc.approved_qty))
		doc.final_approved_on = doc.final_approved_by = None
		_save(doc)
		return doc.status
	row = next((r for r in reversed(doc.operations) if r.status == "Approved" and r.operation != "Pouring"), None)
	if not row:
		frappe.throw(_("Nothing to undo here. To undo the pouring, cancel the heat."))
	if row.remelt_heat:
		frappe.throw(_("The rejects of this step were already remelted in heat {0}").format(row.remelt_heat))
	cancel_stock_entries(doc, step_key(row))
	if row.operation == "Shakeout":
		bump("Work Order", doc.work_order, "castings_good", -cint(row.qty_out))
		if doc.pattern:
			bump("Foundry Pattern", doc.pattern, "castings_made", -cint(row.qty_out))
	row.status = "Pending"
	row.approved_by = row.approved_on = None
	_save(doc)
	return doc.status


@frappe.whitelist()
def retest_load(lot):
	doc = _load(lot)
	if doc.ncr and frappe.db.get_value("Non Conformance", doc.ncr, "status") == "Open":
		frappe.throw(_("Resolve NCR {0} first").format(doc.ncr))
	doc.applied_load_kn = 0
	doc.load_test_result = None
	doc.ncr = None
	_save(doc)
	return doc.status


@frappe.whitelist()
def lots_for_dispatch(customer=None, item_code=None, sales_order=None):
	filters = {"status": ["in", ["Approved", "Packed"]], "balance_qty": [">", 0]}
	for k, v in (("customer", customer), ("item_code", item_code), ("sales_order", sales_order)):
		if v:
			filters[k] = v
	return frappe.get_all(
		"Casting Lot",
		filters=filters,
		fields=["name", "item_code", "balance_qty", "heat", "sales_order", "customer", "marking"],
		order_by="final_approved_on asc",
	)
