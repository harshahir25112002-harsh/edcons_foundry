# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, get_datetime, time_diff_in_hours

from edcons_foundry.utils.foundry import (
	cancel_linked_stock_entries,
	default_company,
	get_settings,
	log_activity,
	make_stock_entry,
	notify,
)


class BreakdownLog(Document):
	def validate(self):
		if not self.company:
			self.company = default_company()
		if self.completion_time:
			if get_datetime(self.completion_time) < get_datetime(self.breakdown_time):
				frappe.throw(_("Completion time cannot be before the breakdown time"))
			self.downtime_hours = flt(time_diff_in_hours(self.completion_time, self.breakdown_time), 2)
			self.status = "Closed"
		else:
			self.status = "Open"
		s = get_settings()
		for sp in self.spares:
			sp.warehouse = sp.warehouse or s.consumable_warehouse

	def after_insert(self):
		critical = frappe.db.get_value("Asset", self.equipment, "critical_machine")
		notify(
			["Maintenance Manager", "Manufacturing Manager"] if critical else ["Maintenance Manager"],
			_("Breakdown on {0}{1}: {2}").format(self.equipment, _(" (critical machine)") if critical else "", self.details),
			self,
			"Breakdown reported",
		)

	def before_submit(self):
		if not self.completion_time:
			frappe.throw(_("Enter the time of completion before closing the breakdown"))

	def on_submit(self):
		s = get_settings()
		if self.spares and s.auto_stock_entries:
			self.db_set(
				"stock_entry",
				make_stock_entry(
					self,
					"Material Issue",
					[{"item_code": sp.item_code, "qty": sp.qty, "s_warehouse": sp.warehouse or s.consumable_warehouse} for sp in self.spares],
					posting_date=str(self.completion_time)[:10],
					remarks=_("Spares used on breakdown of {0}").format(self.equipment),
				),
			)
		log_activity(
			"Maintenance",
			_("Breakdown {0} on {1} closed after {2} h, {3} spare line(s) issued").format(self.name, self.equipment, self.downtime_hours, len(self.spares)),
			self,
			"Breakdown closed",
		)

	def on_cancel(self):
		cancel_linked_stock_entries(self)
