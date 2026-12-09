# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

"""Moulding Entry: moulds made in a shift, one line per Work Order, with the mould inspection
(rejected moulds are blocked) and the moulder for labour pay. Approved moulds can be poured."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from edcons_foundry.foundry_production.doctype.casting_lot.casting_lot import check_verify_rights
from edcons_foundry.utils.foundry import bump, casting_weight, check_paid_rows_unchanged, log_activity, set_labour


class MouldingEntry(Document):
	def validate(self):
		made = rej = ok = labour = 0
		for row in self.lines:
			wo = frappe.db.get_value("Work Order", row.work_order, ["production_item", "foundry_pattern", "docstatus", "status"], as_dict=True)
			if not wo or wo.docstatus != 1 or wo.status in ("Stopped", "Closed", "Cancelled"):
				frappe.throw(_("Row {0}: Work Order {1} is not open").format(row.idx, row.work_order))
			row.item_code = wo.production_item
			row.pattern = wo.foundry_pattern
			if row.pattern and frappe.db.get_value("Foundry Pattern", row.pattern, "status") in ("To Make", "To Buy", "Under Repair", "Scrapped"):
				frappe.throw(_("Row {0}: pattern {1} is not ready").format(row.idx, row.pattern))
			row.cavities = (cint(frappe.db.get_value("Foundry Pattern", row.pattern, "cavities")) if row.pattern else 0) or 1
			row.moulds_rejected = max(cint(row.moulds_rejected), 0)
			if row.moulds_rejected > cint(row.moulds_made):
				frappe.throw(_("Row {0}: rejected moulds are more than moulds made").format(row.idx))
			row.moulds_ok = cint(row.moulds_made) - cint(row.moulds_rejected)
			if self.docstatus == 0 and (row.labour_basis or "Piece") in ("Piece", "Kg"):
				row.labour_qty = 0
			set_labour(row, "Moulding", row.moulds_ok, row.moulds_ok * row.cavities * casting_weight(row.item_code))
			made += cint(row.moulds_made)
			rej += cint(row.moulds_rejected)
			ok += cint(row.moulds_ok)
			labour += flt(row.labour_amount)
		self.total_made, self.total_rejected, self.total_ok, self.total_labour = made, rej, ok, labour
		check_paid_rows_unchanged(self, "lines")
		check_verify_rights(self, "lines")

	def on_submit(self):
		for row in self.lines:
			bump("Work Order", row.work_order, "moulds_approved", cint(row.moulds_ok))
		log_activity(
			"Production",
			_("{0}: {1} moulds approved, {2} rejected (blocked)").format(self.name, self.total_ok, self.total_rejected),
			self,
			"Moulds approved for pouring",
		)

	def on_cancel(self):
		for row in self.lines:
			left = cint(frappe.db.get_value("Work Order", row.work_order, "moulds_approved")) - cint(
				frappe.db.get_value("Work Order", row.work_order, "moulds_poured")
			)
			if left < cint(row.moulds_ok):
				frappe.throw(_("Row {0}: these moulds are already poured. Cancel the heat first.").format(row.idx))
			if row.paid:
				frappe.throw(_("Row {0}: labour already paid through {1}").format(row.idx, row.payment_ref))
			bump("Work Order", row.work_order, "moulds_approved", -cint(row.moulds_ok))
