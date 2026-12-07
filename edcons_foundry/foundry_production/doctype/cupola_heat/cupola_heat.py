# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from edcons_foundry.utils.foundry import (
	cancel_linked_stock_entries,
	default_company,
	get_settings,
	log_activity,
	make_stock_entry,
	refresh_heat_results,
	require,
	valuation_rate,
)

# charge column -> (settings item field, uses return yard)
COLUMNS = {
	"pig": ("pig_iron_item", False),
	"ci_return": ("ci_return_item", True),
	"ci_scrap": ("ci_scrap_item", False),
	"new_scrap": ("new_scrap_item", False),
	"burnt": ("burnt_scrap_item", False),
	"hard_coke": ("coke_item", False),
	"lime_stone": ("limestone_item", False),
}
METALLIC = ("pig", "ci_return", "ci_scrap", "new_scrap", "burnt")


class CupolaHeat(Document):
	def validate(self):
		if not self.company:
			self.company = default_company()
		for i, row in enumerate(self.charges, 1):
			if not row.charge_no:
				row.charge_no = i
		tot = {c: sum(flt(r.get(c)) for r in self.charges) for c in COLUMNS}
		self.total_pig = tot["pig"]
		self.total_ci_return = tot["ci_return"]
		self.total_ci_scrap = tot["ci_scrap"]
		self.total_new = tot["new_scrap"]
		self.total_burnt = tot["burnt"]
		self.total_coke = tot["hard_coke"] + flt(self.hard_coke_bed_kg)
		self.total_limestone = tot["lime_stone"]
		self.total_metallic = sum(tot[c] for c in METALLIC)
		s = get_settings()
		cost = 0
		for col, (field, from_return) in COLUMNS.items():
			qty = self.total_coke if col == "hard_coke" else tot[col]
			item = s.get(field)
			if item and qty:
				cost += qty * valuation_rate(item, s.return_warehouse if from_return else s.rm_warehouse)
		self.total_charge_cost = cost
		self.cost_per_kg = cost / self.total_metallic if self.total_metallic else 0

	def on_submit(self):
		s = get_settings()
		if s.auto_stock_entries:
			items = []
			for col, (field, from_return) in COLUMNS.items():
				qty = self.total_coke if col == "hard_coke" else sum(flt(r.get(col)) for r in self.charges)
				if not qty:
					continue
				item = require(s.get(field), frappe.unscrub(field))
				items.append({"item_code": item, "qty": qty, "s_warehouse": s.return_warehouse if from_return else s.rm_warehouse, "foundry_heat": self.name})
			self.db_set("stock_entry", make_stock_entry(self, "Material Issue", items, remarks=_("Cupola charge {0}").format(self.name)))
		self.db_set("stage", "Tapped")
		log_activity(
			"Stock",
			_("Cupola {0}: {1} kg metallic and {2} kg coke issued, metal cost ₹{3}/kg").format(
				self.name, flt(self.total_metallic, 1), flt(self.total_coke, 1), flt(self.cost_per_kg, 2)
			),
			self,
			"Cupola Heat submitted",
		)

	def on_cancel(self):
		cancel_linked_stock_entries(self)
		self.db_set("stage", "Charging")

	def on_update_after_submit(self):
		refresh_heat_results(self.name)
