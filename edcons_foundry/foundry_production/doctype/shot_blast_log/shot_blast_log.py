# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, time_diff_in_hours

from edcons_foundry.utils.foundry import advance_stage, item_weight, log_activity, restore_heats


class ShotBlastLog(Document):
	def validate(self):
		for r in self.lines:
			r.std_weight = flt(r.std_weight) or item_weight(r.item_code)
			r.weight = cint(r.nos) * flt(r.std_weight)
			if cint(r.rejected) > cint(r.nos):
				frappe.throw(_("Row {0}: rejected cannot be more than blasted").format(r.idx))
		self.total_cycles = len({r.cycle_no for r in self.lines if r.cycle_no}) or len(self.lines)
		self.total_pcs = sum(cint(r.nos) for r in self.lines)
		self.total_kgs = sum(flt(r.weight) for r in self.lines)
		self.total_rejected = sum(cint(r.rejected) for r in self.lines)
		if self.time_from and self.time_to and not flt(self.working_hours):
			h = time_diff_in_hours(str(self.time_to), str(self.time_from))
			self.working_hours = h + 24 if h < 0 else h

	def on_cancel(self):
		restore_heats(self, "lines")

	def on_submit(self):
		for heat in {r.heat for r in self.lines if r.heat}:
			advance_stage(heat, "Shot Blasted")
		log_activity(
			"Production",
			_("{0}: {1} castings ({2} kg) shot blasted in {3} cycles").format(self.name, self.total_pcs, flt(self.total_kgs, 1), self.total_cycles),
			self,
			"Shot Blast Log submitted",
		)


@frappe.whitelist()
def get_pending():
	"""Castings poured but not yet shot blasted: heats in stage Poured with their knocked-out items."""
	frappe.has_permission("Shot Blast Log", "create", throw=True)
	return frappe.db.sql(
		"""select l.heat, l.item_code, l.book_weight std_weight, sum(l.nos - ifnull(l.rejected_nos, 0)) nos
		from `tabFoundry Production Line` l
		join `tabFoundry Production Report` p on p.name = l.parent
		join `tabFoundry Heat` h on h.name = l.heat
		where p.docstatus = 1 and l.heat_type = 'Foundry Heat' and h.stage = 'Poured'
		group by l.heat, l.item_code, l.book_weight
		having nos > 0
		order by l.heat""",
		as_dict=True,
	)
