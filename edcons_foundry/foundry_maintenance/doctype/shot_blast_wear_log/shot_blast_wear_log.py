# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import flt


class ShotBlastWearLog(Document):
	def validate(self):
		prev = frappe.get_all(
			"Shot Blast Wear Log",
			filters={"machine": self.machine, "name": ["!=", self.name], "posting_date": ["<=", self.posting_date]},
			fields=["hours_meter"],
			order_by="posting_date desc, creation desc",
			limit=1,
		)
		self.hours_since_last = flt(self.hours_meter) - flt(prev[0].hours_meter) if prev and flt(self.hours_meter) else 0
