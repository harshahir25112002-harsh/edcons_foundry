# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

from frappe.model.document import Document

CHECKS = ("pattern_condition", "pattern_checkers", "in_gates", "core_print", "key_hole", "core_box")


class HandMouldingChecklist(Document):
	def validate(self):
		for r in self.lines:
			bad = any(r.get(f) == "Not OK" for f in CHECKS)
			r.result = "Not OK" if bad or not r.badges_ok else "OK"
