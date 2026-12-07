# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from edcons_foundry.utils.foundry import (
	cancel_linked_stock_entries,
	default_company,
	get_settings,
	item_weight,
	log_activity,
	make_stock_entry,
	refresh_heat_results,
	require,
	return_item_for,
)


class CastingRejection(Document):
	def validate(self):
		if not self.company:
			self.company = default_company()
		if cint(self.qty) <= 0:
			frappe.throw(_("Rejected quantity must be more than zero"))
		self.weight = cint(self.qty) * item_weight(self.item_code)

	def on_submit(self):
		s = get_settings()
		material = frappe.db.get_value("Item", self.item_code, "casting_material") or (
			frappe.db.get_value("Foundry Heat", self.heat, "material") if self.heat else None
		)
		if self.source_warehouse and s.auto_stock_entries and s.auto_rejection_remelt:
			require(s.return_warehouse, "Foundry Return Yard")
			ret_item = require(return_item_for(material), "Return Metal Item")
			self.db_set(
				"remelt_entry",
				make_stock_entry(
					self,
					"Repack",
					[
						{"item_code": self.item_code, "qty": self.qty, "s_warehouse": self.source_warehouse, "foundry_heat": self.heat},
						{
							"item_code": ret_item,
							"qty": self.weight or self.qty,
							"t_warehouse": s.return_warehouse,
							"is_finished_item": 1,
							"foundry_heat": self.heat,
						},
					],
					remarks=_("Rejected castings converted to return metal for re-melting"),
				),
			)
			msg = _("{0} pcs {1} rejected at {2} ({3}): {4} kg sent back to Foundry Return for re-melt").format(
				self.qty, self.item_code, self.stage, self.defect, flt(self.weight, 1)
			)
		else:
			msg = _("{0} pcs {1} rejected at {2} ({3})").format(self.qty, self.item_code, self.stage, self.defect)
		if self.heat:
			refresh_heat_results(self.heat)
		log_activity("Quality", msg, self, "Rejection re-melt loop")

	def on_cancel(self):
		cancel_linked_stock_entries(self)
		if self.heat:
			refresh_heat_results(self.heat)
