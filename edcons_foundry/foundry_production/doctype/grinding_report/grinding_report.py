# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

from frappe.model.document import Document
from frappe.utils import cint, flt

from edcons_foundry.utils.foundry import item_weight


class GrindingReport(Document):
	def validate(self):
		for r in self.lines:
			r.wt_per_pc = flt(r.wt_per_pc) or item_weight(r.item_code)
			r.kgs = cint(r.pcs) * flt(r.wt_per_pc)
		self.total_pcs = sum(cint(r.pcs) for r in self.lines)
		self.total_kgs = sum(flt(r.kgs) for r in self.lines)
