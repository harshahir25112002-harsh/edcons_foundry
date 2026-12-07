# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import flt


class FoundrySettings(Document):
	def validate(self):
		if flt(self.melting_loss_pct) >= 20:
			frappe.throw("Melting loss above 20% is not realistic; check the value")

	def on_update(self):
		frappe.clear_document_cache("Foundry Settings", "Foundry Settings")
