# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from edcons_foundry.utils.foundry import log_activity, notify

# EN 124 test loads (kN) by load class
EN124_LOAD = {"A15": 15, "B125": 125, "C250": 250, "D400": 400, "E600": 600, "F900": 900}


class LoadTestReport(Document):
	def validate(self):
		if self.sales_order and not self.customer:
			self.customer = frappe.db.get_value("Sales Order", self.sales_order, "customer")
		if self.sales_order and not self.po_no:
			self.po_no = frappe.db.get_value("Sales Order", self.sales_order, "po_no")
		for r in self.lines:
			if r.load_class and not flt(r.required_load_kn):
				r.required_load_kn = EN124_LOAD.get(r.load_class, 0)
			if flt(r.applied_load_kn) and flt(r.required_load_kn) and not r.result:
				r.result = "Pass" if flt(r.applied_load_kn) >= flt(r.required_load_kn) else "Fail"

	def on_submit(self):
		failed = [r.item_code for r in self.lines if r.result == "Fail"]
		if self.delivery_note:
			frappe.db.set_value("Delivery Note", self.delivery_note, "load_test_report", self.name)
		log_activity("Quality", _("Load test {0} for {1}: {2}").format(self.name, self.customer, _("FAILED ") + ", ".join(failed) if failed else _("all passed")), self, "Load test certificate")
		if failed:
			notify(["Quality Manager", "Sales Manager"], _("Load test {0} failed for {1}").format(self.name, ", ".join(failed)), self, "Load test fail")

	def on_update_after_submit(self):
		if self.delivery_note:
			frappe.db.set_value("Delivery Note", self.delivery_note, "load_test_report", self.name)
