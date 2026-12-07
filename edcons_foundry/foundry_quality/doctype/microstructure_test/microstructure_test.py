# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from edcons_foundry.utils.foundry import log_activity, notify


class MicrostructureTest(Document):
	def validate(self):
		if not self.grade and self.heat:
			self.grade = frappe.db.get_value("Foundry Heat", self.heat, "grade")
		if not self.grade or not flt(self.nodularity_pct):
			return
		g = frappe.get_cached_doc("Metal Grade", self.grade)
		fail = flt(g.nodularity_min) and flt(self.nodularity_pct) < flt(g.nodularity_min)
		self.result = "Fail" if fail else "Pass"

	def on_submit(self):
		log_activity("Quality", _("Microstructure {0} for heat {1}: nodularity {2}% – {3}").format(self.name, self.heat, flt(self.nodularity_pct, 1), self.result or ""), self)
		if self.result == "Fail":
			notify(["Quality Manager"], _("Heat {0}: nodularity {1}% below grade minimum").format(self.heat, flt(self.nodularity_pct, 1)), self, "Microstructure fail")
