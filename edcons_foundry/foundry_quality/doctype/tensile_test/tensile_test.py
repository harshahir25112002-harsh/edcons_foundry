# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from edcons_foundry.utils.foundry import log_activity, notify


class TensileTest(Document):
	def validate(self):
		if not self.grade and self.heat:
			self.grade = frappe.db.get_value("Foundry Heat", self.heat, "grade")
		if not self.grade:
			return
		g = frappe.get_cached_doc("Metal Grade", self.grade)
		dev = []
		for label, val, lo in (
			("UTS", self.uts, g.uts_min),
			("0.2% proof", self.proof_stress, g.proof_min),
			("Elongation", self.elongation_pct, g.elongation_min),
			("Hardness", self.hardness_bhn, g.hardness_min),
		):
			if flt(val) and flt(lo) and flt(val) < flt(lo):
				dev.append(f"{label} {val} < {lo}")
		if flt(self.hardness_bhn) and flt(g.hardness_max) and flt(self.hardness_bhn) > flt(g.hardness_max):
			dev.append(f"Hardness {self.hardness_bhn} > {g.hardness_max}")
		if any(flt(v) for v in (self.uts, self.proof_stress, self.elongation_pct, self.hardness_bhn)):
			self.result = "Fail" if dev else "Pass"
		self.deviations = "\n".join(dev)

	def on_submit(self):
		log_activity("Quality", _("Tensile {0} for heat {1}: UTS {2}, elongation {3}% – {4}").format(self.name, self.heat, self.uts, self.elongation_pct, self.result or ""), self)
		if self.result == "Fail":
			notify(["Quality Manager"], _("Heat {0} failed tensile test: {1}").format(self.heat, self.deviations.replace("\n", "; ")), self, "Tensile fail")
