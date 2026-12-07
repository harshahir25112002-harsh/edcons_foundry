# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

from frappe.model.document import Document

JOBS = (
	("mc_operator", "M/C Operator"),
	("crane", "Crane"),
	("hand_moulding", "Hand Moulding"),
	("sand_mixture", "Sand Mixture"),
	("box_closing", "Box Closing"),
	("pouring", "Pouring"),
	("knockout", "Knockout"),
	("core", "Core"),
	("helper", "Helper"),
)


class LabourDeployment(Document):
	def validate(self):
		for r in self.lines:
			r.deployed_as = ", ".join(label for f, label in JOBS if r.get(f))
		self.total_workers = len([r for r in self.lines if r.worker or r.worker_name])
