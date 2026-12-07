# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

from frappe.model.document import Document
from frappe.utils import cint

CHECKS = ("marking", "shrinkage", "cold_shut", "sandfall", "mismatch", "core", "keyhole_sand_free", "fitment_rocking")


class VisualInspection(Document):
	def validate(self):
		for r in self.lines:
			r.result = "Not OK" if any(r.get(f) == "Not OK" for f in CHECKS) else "OK"
		self.total_checked = sum(cint(r.qty_checked) for r in self.lines)
		self.not_ok_lines = len([r for r in self.lines if r.result == "Not OK"])
