# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from edcons_foundry.foundry_production.doctype.foundry_heat.foundry_heat import check_against_grade
from edcons_foundry.utils.foundry import log_activity, notify


class SpectroAnalysis(Document):
	def validate(self):
		if not self.grade and self.heat:
			self.grade = frappe.db.get_value(self.heat_type, self.heat, "grade")
		if flt(self.c) and flt(self.si):
			self.ce = flt(self.c) + (flt(self.si) + flt(self.p)) / 3
		dev = check_against_grade(
			self.grade, {"c": self.c, "si": self.si, "mn": self.mn, "p": self.p, "s": self.s, "mg": self.mg, "ce": self.ce}
		)
		self.result = ("Fail" if dev else "Pass") if self.grade else ""
		self.deviations = "\n".join(dev)

	def on_submit(self):
		# the final sample becomes the heat's official chemistry
		if self.heat_type == "Foundry Heat" and self.sample_type in ("Final", "Test Bar"):
			values = {"c_pct": self.c, "si_pct": self.si, "mn_pct": self.mn, "p_pct": self.p, "s_pct": self.s, "mg_pct": self.mg, "ce_pct": self.ce}
			values = {k: v for k, v in values.items() if flt(v)}
			if self.grade:
				values["chemistry_status"] = "Out of Range" if self.result == "Fail" else "OK"
				values["chemistry_notes"] = self.deviations
			frappe.db.set_value("Foundry Heat", self.heat, values, update_modified=False)
		log_activity("Quality", _("Spectro {0} for heat {1}: {2}").format(self.name, self.heat, self.result or _("recorded")), self, "Spectro result copied to heat")
		if self.result == "Fail":
			notify(["Quality Manager"], _("Heat {0} chemistry failed {1}: {2}").format(self.heat, self.grade, self.deviations.replace("\n", "; ")), self, "Chemistry fail")
