# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

"""Pattern register. Sales Orders reserve an available pattern, or create a pattern request
(status To Make / To Buy) when none exists. The pattern cost can be recovered once in the
customer's invoice."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, nowdate


class FoundryPattern(Document):
	def validate(self):
		self.cavities = max(cint(self.cavities), 1)
		if self.recover_from_customer and not flt(self.recovery_amount):
			self.recovery_amount = self.pattern_cost
		if self.status == "Reserved" and not self.reserved_for:
			self.status = "Available"

	def on_update(self):
		before = self.get_doc_before_save()
		was = before.status if before else None
		# a requested pattern is ready: reserve it for the order that asked for it
		if self.status == "Available" and was in ("To Make", "To Buy", "Under Repair") and self.requested_by_order:
			so_status = frappe.db.get_value("Sales Order", self.requested_by_order, ["docstatus", "status"], as_dict=True)
			if so_status and so_status.docstatus == 1 and so_status.status not in ("Closed", "Completed"):
				self.db_set({"status": "Reserved", "reserved_for": self.requested_by_order, "reserved_on": nowdate()})
		frappe.db.sql(
			"""update `tabSales Order Item` set pattern_status = %s where foundry_pattern = %s and docstatus = 1""",
			(self.status, self.name),
		)
