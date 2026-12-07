# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import nowdate

from edcons_foundry.utils.foundry import log_activity, next_due


class PMJob(Document):
	def before_submit(self):
		not_done = [t.task for t in self.tasks if not t.done]
		if not_done and self.status != "Skipped":
			frappe.throw(_("Tick every task as done before submitting, or set the status to Skipped. Pending: {0}").format(", ".join(not_done)))
		if self.status != "Skipped":
			self.status = "Done"
		self.completed_on = self.completed_on or nowdate()

	def on_submit(self):
		if self.pm_plan and self.status == "Done":
			plan = frappe.get_doc("PM Plan", self.pm_plan)
			done = {t.task for t in self.tasks if t.done}
			for t in plan.tasks:
				if t.task in done and t.frequency == self.frequency:
					t.last_done = self.completed_on
					t.next_due = next_due(self.completed_on, t.frequency)
			plan.flags.ignore_permissions = True
			plan.save()
		log_activity(
			"Maintenance",
			_("PM {0} on {1} ({2}) {3}").format(self.name, self.machine, self.frequency, self.status.lower()),
			self,
			"PM job closed",
		)

	def on_cancel(self):
		self.db_set("status", "Open")
