# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

from frappe.model.document import Document
from frappe.utils import add_months, cint


class InstrumentCalibration(Document):
	def validate(self):
		if self.calibration_date:
			self.due_date = add_months(self.calibration_date, cint(self.frequency_months) or 12)
