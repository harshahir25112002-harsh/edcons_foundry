# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from edcons_foundry.utils.foundry import get_settings, notify


class MeterReading(Document):
	def validate(self):
		if self.meter == "Furnace VCB" and self.furnace and not flt(self.multiplier):
			self.multiplier = frappe.db.get_value("Foundry Furnace", self.furnace, "meter_multiplier") or 1
		filters = {"meter": self.meter, "name": ["!=", self.name], "reading_date": ["<=", self.reading_date]}
		if self.furnace:
			filters["furnace"] = self.furnace
		prev = frappe.get_all("Meter Reading", filters=filters, fields=["reading"], order_by="reading_date desc, reading_time desc, creation desc", limit=1)
		self.previous_reading = flt(prev[0].reading) if prev else 0
		if prev and flt(self.reading) < self.previous_reading:
			frappe.throw(_("Reading {0} is lower than the previous reading {1}").format(self.reading, self.previous_reading))
		self.consumed_kwh = (flt(self.reading) - self.previous_reading) * (flt(self.multiplier) or 1) if prev else 0
		self.set_melting()

	def set_melting(self):
		heats = frappe.db.sql(
			"""select f.capacity_kg, count(h.name) n, sum(h.total_metallic) kg
			from `tabFoundry Heat` h join `tabFoundry Furnace` f on f.name = h.furnace
			where h.docstatus = 1 and h.posting_date = %s {0}
			group by f.capacity_kg""".format("and h.furnace = %s" if self.furnace else ""),
			(self.reading_date, self.furnace) if self.furnace else (self.reading_date,),
			as_dict=True,
		)
		self.heats_400 = sum(h.n for h in heats if flt(h.capacity_kg) <= 500)
		self.heats_1000 = sum(h.n for h in heats if flt(h.capacity_kg) > 500)
		self.heats_total = self.heats_400 + self.heats_1000
		self.melted_mt = sum(flt(h.kg) for h in heats) / 1000
		self.kwh_per_mt = flt(self.consumed_kwh) / self.melted_mt if self.melted_mt else 0

	def on_update(self):
		target = flt(get_settings().kwh_per_mt_target)
		if target and self.has_value_changed("kwh_per_mt") and flt(self.kwh_per_mt) > target * 1.05:
			notify(
				["Manufacturing Manager", "Maintenance Manager"],
				_("Power {0} kWh/MT on {1} is above the {2} target").format(flt(self.kwh_per_mt, 0), self.reading_date, target),
				self,
				"Power above target",
			)
