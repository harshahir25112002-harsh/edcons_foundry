# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class FoundrySettings(Document):
	def validate(self):
		if flt(self.melting_loss_pct) >= 20:
			frappe.throw(_("Melting loss above 20% is not realistic; check the value"))
		if flt(self.pour_factor) and flt(self.pour_factor) < 1:
			frappe.throw(_("Liquid metal per kg of casting must be 1 or more"))

	def on_update(self):
		frappe.clear_document_cache("Foundry Settings", "Foundry Settings")
