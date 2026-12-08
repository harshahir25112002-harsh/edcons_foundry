# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint

from edcons_foundry.foundry_production.doctype.foundry_production_report.foundry_production_report import make_rejection
from edcons_foundry.utils.foundry import (
	advance_stage,
	cancel_linked_docs,
	cancel_linked_stock_entries,
	default_company,
	get_settings,
	log_activity,
	make_stock_entry,
	require,
	restore_heats,
	stock_qty,
)


class FinishingInspection(Document):
	def validate(self):
		if not self.company:
			self.company = default_company()
		tf = tr = th = ti = 0
		for r in self.items:
			r.total_uf = cint(r.old_uf_stock) + cint(r.casting_recd_uf)  # C = A+B
			r.net_good = r.total_uf - cint(r.rejection)  # E = C-D
			if r.net_good < 0:
				frappe.throw(_("Row {0} {1}: rejection (D={2}) is more than unfinished stock (C={3})").format(r.idx, r.item_code, r.rejection, r.total_uf))
			if cint(r.finish_done) > r.net_good:
				frappe.throw(_("Row {0} {1}: finish done (F={2}) is more than net good castings (E={3})").format(r.idx, r.item_code, r.finish_done, r.net_good))
			if cint(r.rejection) and not r.defect:
				frappe.throw(_("Row {0} {1}: select the defect for the finishing rejection").format(r.idx, r.item_code))
			r.unfinished_stock = r.net_good - cint(r.finish_done)  # G = E-F
			r.finish_stock_in_hand = cint(r.old_finish_stock) + cint(r.finish_done) - cint(r.despatch)  # I = Z+F-H
			r.total_stock = r.unfinished_stock + r.finish_stock_in_hand  # J = G+I
			tf += cint(r.finish_done)
			tr += cint(r.rejection)
			th += cint(r.despatch)
			ti += r.finish_stock_in_hand
		self.total_finished = tf
		self.total_rejected = tr
		self.total_despatch = th
		self.total_fg_stock = ti

	def on_submit(self):
		s = get_settings()
		if s.auto_stock_entries:
			require(s.wip_uf_warehouse, "WIP - Unfinished")
			require(s.fg_warehouse, "Finished Goods")
			self.db_set(
				"stock_entry",
				make_stock_entry(
					self,
					"Material Transfer",
					[
						{
							"item_code": r.item_code,
							"qty": r.finish_done,
							"s_warehouse": s.wip_uf_warehouse,
							"t_warehouse": s.fg_warehouse,
							"foundry_heat": r.heat,
						}
						for r in self.items
					],
					remarks=_("Finished castings moved to Finished Goods"),
				),
			)
		for r in self.items:
			if cint(r.rejection):
				make_rejection(self, r, "Finishing", s.wip_uf_warehouse if s.auto_stock_entries else None, qty=r.rejection, heat=r.heat)
			if r.heat and cint(r.finish_done):
				advance_stage(r.heat, "In Finished Goods")
		log_activity(
			"Stock",
			_("{0}: {1} castings finished and moved to Finished Goods, {2} rejected at finishing").format(
				self.name, self.total_finished, self.total_rejected
			),
			self,
			"Finishing Inspection submitted",
		)

	def on_cancel(self):
		self.ignore_linked_doctypes = ("Stock Entry", "Casting Rejection")
		cancel_linked_docs(self, "Casting Rejection")
		cancel_linked_stock_entries(self)
		restore_heats(self, "items")


@frappe.whitelist()
def get_stock(posting_date):
	"""Z (old finished stock), A (old unfinished), B (received into unfinished today), H (despatched today)."""
	frappe.has_permission("Finishing Inspection", "create", throw=True)
	s = get_settings()
	prev = add_days(posting_date, -1)
	items = set(
		frappe.get_all("Bin", filters={"warehouse": s.wip_uf_warehouse, "actual_qty": [">", 0]}, pluck="item_code")
	)
	recd = {
		d.item_code: cint(d.qty)
		for d in frappe.db.sql(
			"""select i.item_code, sum(i.good_transferred) qty from `tabFirst Line Inspection Item` i
			join `tabFirst Line Inspection` f on f.name = i.parent
			where f.docstatus = 1 and f.posting_date = %s group by i.item_code""",
			posting_date,
			as_dict=True,
		)
	}
	desp = {
		d.item_code: cint(d.qty)
		for d in frappe.db.sql(
			"""select i.item_code, sum(i.stock_qty) qty from `tabDelivery Note Item` i
			join `tabDelivery Note` d on d.name = i.parent
			where d.docstatus = 1 and d.posting_date = %s and i.warehouse = %s group by i.item_code""",
			(posting_date, s.fg_warehouse),
			as_dict=True,
		)
	}
	items |= set(recd)
	out = []
	for item in sorted(items):
		row = {
			"item_code": item,
			"old_finish_stock": cint(stock_qty(item, s.fg_warehouse, prev)),
			"old_uf_stock": cint(stock_qty(item, s.wip_uf_warehouse, prev)),
			"casting_recd_uf": recd.get(item, 0),
			"despatch": desp.get(item, 0),
		}
		if row["old_uf_stock"] or row["casting_recd_uf"]:
			out.append(row)
	return out
