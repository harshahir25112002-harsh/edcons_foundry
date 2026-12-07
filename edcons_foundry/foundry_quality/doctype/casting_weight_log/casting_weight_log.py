# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

from frappe.model.document import Document
from frappe.utils import flt

from edcons_foundry.utils.foundry import item_weight


class CastingWeightLog(Document):
	def validate(self):
		for r in self.lines:
			r.book_weight = flt(r.book_weight) or item_weight(r.item_code)
			weights = [flt(r.get(f"weight_{i}")) for i in range(1, 7) if flt(r.get(f"weight_{i}"))]
			r.average_weight = sum(weights) / len(weights) if weights else 0
			r.variance_pct = ((r.average_weight - r.book_weight) / r.book_weight * 100) if r.book_weight and weights else 0
