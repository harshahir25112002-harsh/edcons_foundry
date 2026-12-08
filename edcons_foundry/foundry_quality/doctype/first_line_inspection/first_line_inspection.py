# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, flt

from edcons_foundry.foundry_production.doctype.foundry_production_report.foundry_production_report import make_rejection
from edcons_foundry.utils.foundry import (
	advance_stage,
	cancel_linked_docs,
	cancel_linked_stock_entries,
	default_company,
	get_settings,
	log_activity,
	make_stock_entry,
	notify,
	require,
	restore_heats,
	stock_qty,
)


class FirstLineInspection(Document):
	def validate(self):
		if not self.company:
			self.company = default_company()
		t = {"cast": 0, "recd": 0, "rej": 0, "good": 0}
		for r in self.items:
			r.total_cast = cint(r.pending_old) + cint(r.day_cast) + cint(r.night_cast)  # D = A+B+C
			r.pending_cf = r.total_cast - cint(r.received_qty)  # F = D-E
			r.total_rejected = cint(r.rej_pouring) + cint(r.rej_shot_blast)  # I = G+H
			r.good_transferred = cint(r.received_qty) - r.total_rejected  # J = E-I
			if r.total_cast and cint(r.received_qty) > r.total_cast:
				frappe.throw(_("Row {0} {1}: received (E={2}) is more than cast (D={3})").format(r.idx, r.item_code, r.received_qty, r.total_cast))
			if r.good_transferred < 0:
				frappe.throw(_("Row {0} {1}: rejected (I={2}) is more than received (E={3})").format(r.idx, r.item_code, r.total_rejected, r.received_qty))
			if r.total_rejected and not r.defect:
				frappe.throw(_("Row {0} {1}: select the main defect for the rejection").format(r.idx, r.item_code))
			t["cast"] += r.total_cast
			t["recd"] += cint(r.received_qty)
			t["rej"] += r.total_rejected
			t["good"] += r.good_transferred
		self.total_cast = t["cast"]
		self.total_received = t["recd"]
		self.total_rejected = t["rej"]
		self.total_good = t["good"]
		self.rejection_pct = (t["rej"] / t["recd"] * 100) if t["recd"] else 0

	def on_submit(self):
		s = get_settings()
		if s.auto_stock_entries:
			require(s.wip_cast_warehouse, "WIP - Cast (Rough)")
			require(s.wip_uf_warehouse, "WIP - Unfinished")
			self.db_set(
				"stock_entry",
				make_stock_entry(
					self,
					"Material Transfer",
					[
						{
							"item_code": r.item_code,
							"qty": r.good_transferred,
							"s_warehouse": s.wip_cast_warehouse,
							"t_warehouse": s.wip_uf_warehouse,
							"foundry_heat": r.heat,
						}
						for r in self.items
					],
					remarks=_("Good castings after first line inspection"),
				),
			)
		for r in self.items:
			if r.total_rejected:
				make_rejection(self, r, "First Line Inspection", s.wip_cast_warehouse if s.auto_stock_entries else None, qty=r.total_rejected, heat=r.heat)
			if r.heat:
				advance_stage(r.heat, "Inspected")
		log_activity(
			"Quality",
			_("{0}: {1} good castings moved WIP-Cast → WIP-Unfinished, {2} rejected ({3}%)").format(
				self.name, self.total_good, self.total_rejected, flt(self.rejection_pct, 1)
			),
			self,
			"First Line Inspection submitted",
		)
		limit = flt(s.rejection_alert_pct) or 8
		if flt(self.rejection_pct) > limit:
			notify(
				["Quality Manager", "Manufacturing Manager"],
				_("First line rejection {0}% on {1} is above the {2}% limit").format(flt(self.rejection_pct, 1), self.posting_date, limit),
				self,
				"Rejection above limit",
			)

	def on_cancel(self):
		self.ignore_linked_doctypes = ("Stock Entry", "Casting Rejection")
		cancel_linked_docs(self, "Casting Rejection")
		cancel_linked_stock_entries(self)
		restore_heats(self, "items")


@frappe.whitelist()
def get_pending(posting_date):
	"""Rows for every casting lying in WIP-Cast: A = old pending, B/C = cast in day/night shift on the date."""
	frappe.has_permission("First Line Inspection", "create", throw=True)
	s = get_settings()
	prev = add_days(posting_date, -1)
	cast = frappe.db.sql(
		"""select l.item_code, l.customer, l.moulder, l.heat, l.heat_type, p.shift,
			sum(l.nos - ifnull(l.rejected_nos, 0)) qty
		from `tabFoundry Production Line` l join `tabFoundry Production Report` p on p.name = l.parent
		where p.docstatus = 1 and p.posting_date = %s
		group by l.item_code, l.customer, l.moulder, l.heat, l.heat_type, p.shift""",
		posting_date,
		as_dict=True,
	)
	rows = {}
	for c in cast:
		key = (c.item_code, c.moulder, c.heat)
		r = rows.setdefault(
			key,
			{
				"item_code": c.item_code,
				"customer": c.customer,
				"moulder": c.moulder,
				"heat": c.heat if c.heat_type == "Foundry Heat" else None,
				"pending_old": 0,
				"day_cast": 0,
				"night_cast": 0,
			},
		)
		r["day_cast" if c.shift == "Day" else "night_cast"] += cint(c.qty)
	# old pending = what was lying in WIP-Cast at the end of the previous day
	items = {k[0] for k in rows} | set(
		frappe.get_all("Bin", filters={"warehouse": s.wip_cast_warehouse, "actual_qty": [">", 0]}, pluck="item_code")
	)
	for item in items:
		old = cint(stock_qty(item, s.wip_cast_warehouse, prev))
		if not old:
			continue
		match = next((r for k, r in rows.items() if k[0] == item), None)
		if match:
			match["pending_old"] += old
		else:
			rows[(item, None, None)] = {"item_code": item, "pending_old": old, "day_cast": 0, "night_cast": 0}
	out = []
	for r in rows.values():
		r["received_qty"] = r["pending_old"] + r["day_cast"] + r["night_cast"]
		r["weight_required"] = flt(frappe.db.get_value("Item", r["item_code"], "book_weight"))
		out.append(r)
	return sorted(out, key=lambda r: (r.get("customer") or "", r["item_code"]))
