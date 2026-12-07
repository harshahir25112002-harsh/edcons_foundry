# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from edcons_foundry.utils.foundry import log_activity

CONDITION = {"Accepted": "Good", "Repair": "Needs Repair", "Rejected": "Damaged"}


class PatternInspection(Document):
	def validate(self):
		if self.result == "Repair":
			self.repair_required = 1

	def on_update(self):
		condition = CONDITION.get(self.result)
		if condition and frappe.db.get_value("Foundry Pattern", self.pattern, "condition") != condition:
			frappe.db.set_value("Foundry Pattern", self.pattern, "condition", condition)
			log_activity("Quality", _("Pattern {0} marked {1} after inspection {2}").format(self.pattern, condition, self.name), self)
