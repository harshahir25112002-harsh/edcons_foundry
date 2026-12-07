# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import flt


class FoundryPattern(Document):
	def validate(self):
		self.balance_qty = flt(self.receiving_qty) - flt(self.return_qty)
		if self.return_date and flt(self.return_qty) >= flt(self.receiving_qty):
			self.condition = "Returned"

	def on_update(self):
		# link the pattern on the item so production lines pick it up automatically
		if self.item_code and not frappe.db.get_value("Item", self.item_code, "foundry_pattern"):
			frappe.db.set_value("Item", self.item_code, "foundry_pattern", self.name)
