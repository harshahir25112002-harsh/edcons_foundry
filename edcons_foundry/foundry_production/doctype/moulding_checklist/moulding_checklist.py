# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

from frappe.model.document import Document
from frappe.utils import cint


class MouldingChecklist(Document):
	def validate(self):
		self.total_top = sum(cint(r.top) for r in self.lines)
		self.total_bottom = sum(cint(r.bottom) for r in self.lines)
		# a complete mould needs one top (cope) and one bottom (drag)
		self.complete_moulds = min(self.total_top, self.total_bottom)
