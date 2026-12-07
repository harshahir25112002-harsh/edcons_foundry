# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import getdate, nowdate

from edcons_foundry.utils.foundry import next_due

PM_FREQUENCIES = ("Daily", "Weekly", "Bi-Weekly", "Monthly", "In Two Months", "Quarterly", "Half Yearly", "Yearly")


class PMPlan(Document):
	def validate(self):
		if self.template and not self.tasks:
			self.load_template()
		if not self.year:
			y = getdate(nowdate()).year
			self.year = f"{y}-{str(y + 1)[2:]}"
		for t in self.tasks:
			# a task never done is due today, so the first job is created at once
			t.next_due = next_due(t.last_done, t.frequency) if t.last_done else nowdate()

	@frappe.whitelist()
	def load_template(self):
		self.set("tasks", [])
		for t in frappe.get_doc("Foundry Checklist Template", self.template).tasks:
			freq = t.frequency if t.frequency in PM_FREQUENCIES else "Daily"
			self.append("tasks", {"task": t.task, "frequency": freq})
