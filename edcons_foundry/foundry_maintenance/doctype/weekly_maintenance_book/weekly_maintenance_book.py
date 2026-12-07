# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class WeeklyMaintenanceBook(Document):
	def validate(self):
		self.no_of_workers = len(self.workers)
