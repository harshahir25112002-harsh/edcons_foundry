# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import cint


class MachineDailyChecklist(Document):
	def validate(self):
		if self.template and not self.tasks:
			t = frappe.get_doc("Foundry Checklist Template", self.template)
			self.machine = self.machine or t.asset
			self.department = self.department or t.department
			for task in t.tasks:
				self.append("tasks", {"task": task.task, "frequency": task.frequency, "times_required": cint(task.times_per_day) or 1})
		done = 0
		for t in self.tasks:
			signed = sum(1 for f in ("time_1", "time_2", "time_3") if t.get(f))
			t.done = 1 if signed >= (cint(t.times_required) or 1) else 0
			done += t.done
		self.completion_pct = (done / len(self.tasks) * 100) if self.tasks else 0
