# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

from frappe import _
from frappe.model.document import Document

from edcons_foundry.utils.foundry import check_sand, notify


class SandTest(Document):
	def validate(self):
		dev = check_sand(self.specification, self.as_dict())
		self.status = "Out of Spec" if dev else "OK"
		self.deviations = "\n".join(dev)

	def after_insert(self):
		if self.status == "Out of Spec":
			notify(["Quality Manager"], _("Sand test {0} out of spec: {1}").format(self.name, self.deviations.replace("\n", "; ")), self, "Sand out of spec")
