# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

from frappe.model.document import Document
from frappe.utils import flt

from edcons_foundry.utils.foundry import item_weight


class PouringLog(Document):
	def validate(self):
		for r in self.lines:
			r.book_weight = flt(r.book_weight) or (item_weight(r.item_code) if r.item_code else 0)
			poured = flt(r.good_casting_weight) or flt(r.book_weight)
			r.pouring_rate = poured / flt(r.pouring_time_sec) if flt(r.pouring_time_sec) else 0
