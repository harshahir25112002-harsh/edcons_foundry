# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from edcons_foundry.utils.foundry import (
	advance_stage,
	cancel_linked_docs,
	cancel_linked_stock_entries,
	default_company,
	get_settings,
	item_weight,
	log_activity,
	make_stock_entry,
	refresh_heat_results,
	require,
	reset_stage,
	return_item_for,
)


class FoundryProductionReport(Document):
	def validate(self):
		if not self.company:
			self.company = default_company()
		pcs = wt = rej_pcs = rej_wt = uncast = 0
		for row in self.lines:
			if not row.heat_type:
				row.heat_type = "Foundry Heat"
			bw = flt(row.book_weight) or item_weight(row.item_code)
			row.book_weight = bw
			if not flt(row.weight):
				row.weight = cint(row.nos) * bw
			if cint(row.rejected_nos) and not flt(row.rejected_weight):
				row.rejected_weight = cint(row.rejected_nos) * bw
			if cint(row.uncast_nos) and not flt(row.uncast_weight):
				row.uncast_weight = cint(row.uncast_nos) * bw
			if cint(row.rejected_nos) > cint(row.nos):
				frappe.throw(_("Row {0}: rejected ({1}) cannot be more than cast ({2})").format(row.idx, row.rejected_nos, row.nos))
			if cint(row.rejected_nos) and not row.defect:
				frappe.throw(_("Row {0}: select the rejection defect").format(row.idx))
			if row.heat and frappe.db.get_value(row.heat_type, row.heat, "docstatus") != 1:
				frappe.throw(_("Row {0}: heat {1} must be submitted (tapped) first").format(row.idx, row.heat))
			if not row.customer and row.sales_order:
				row.customer = frappe.db.get_value("Sales Order", row.sales_order, "customer")
			pcs += cint(row.nos)
			wt += flt(row.weight)
			rej_pcs += cint(row.rejected_nos)
			rej_wt += flt(row.rejected_weight)
			uncast += cint(row.uncast_nos)
		self.total_pcs = pcs
		self.total_weight = wt
		self.total_rejected_pcs = rej_pcs
		self.total_rejected_weight = rej_wt
		self.uncast_pcs = uncast

	def on_submit(self):
		s = get_settings()
		if s.auto_stock_entries:
			require(s.wip_cast_warehouse, "WIP - Cast (Rough)")
			items = []
			for row in self.lines:
				good = cint(row.nos) - cint(row.rejected_nos)
				cost_kg = flt(frappe.db.get_value(row.heat_type, row.heat, "cost_per_kg")) if row.heat else 0
				items.append(
					{
						"item_code": row.item_code,
						"qty": good,
						"t_warehouse": s.wip_cast_warehouse,
						"basic_rate": cost_kg * flt(row.book_weight),
						"foundry_heat": row.heat,
					}
				)
			if flt(self.return_metal_kg):
				require(s.return_warehouse, "Foundry Return Yard")
				items.append(
					{
						"item_code": require(return_item_for(self.material), "Return Metal Item"),
						"qty": flt(self.return_metal_kg),
						"t_warehouse": s.return_warehouse,
						"basic_rate": flt(s.return_metal_rate),
					}
				)
			self.db_set("stock_entry", make_stock_entry(self, "Material Receipt", items, remarks=_("Castings knocked out, report {0}").format(self.name)))

		# knockout rejections are recorded for analysis; their metal is inside the weighed return metal
		for row in self.lines:
			if cint(row.rejected_nos):
				make_rejection(self, row, "Knockout", None)

		for heat in self.heats():
			advance_stage(heat, "Poured")
			refresh_heat_results(heat)
		self.update_patterns()
		log_activity(
			"Production",
			_("{0}: {1} castings ({2} kg) received into WIP-Cast from {3} heat(s); {4} rejected at knockout").format(
				self.name, self.total_pcs - self.total_rejected_pcs, flt(self.total_weight - self.total_rejected_weight, 1),
				len(self.heats()), self.total_rejected_pcs,
			),
			self,
			"Production Report submitted",
		)

	def on_cancel(self):
		self.ignore_linked_doctypes = ("Stock Entry", "Casting Rejection")
		cancel_linked_docs(self, "Casting Rejection")
		cancel_linked_stock_entries(self)
		for heat in self.heats():
			refresh_heat_results(heat)
			if not frappe.db.sql(
				"""select 1 from `tabFoundry Production Line` l join `tabFoundry Production Report` p on p.name = l.parent
				where p.docstatus = 1 and l.heat = %s and p.name != %s limit 1""",
				(heat, self.name),
			):
				reset_stage(heat, "Tapped")
		self.update_patterns()

	def heats(self):
		return sorted({r.heat for r in self.lines if r.heat})

	def update_patterns(self):
		for pattern in {r.pattern for r in self.lines if r.pattern}:
			made = frappe.db.sql(
				"""select sum(l.nos) from `tabFoundry Production Line` l join `tabFoundry Production Report` p
				on p.name = l.parent where p.docstatus = 1 and l.pattern = %s""",
				pattern,
			)[0][0]
			frappe.db.set_value("Foundry Pattern", pattern, "castings_made", flt(made), update_modified=False)


def make_rejection(src, row, stage, source_warehouse, qty=None, heat=None):
	"""Create and submit a Casting Rejection linked to the source document."""
	qty = cint(qty if qty is not None else row.get("rejected_nos"))
	if qty <= 0:
		return None
	rej = frappe.get_doc(
		{
			"doctype": "Casting Rejection",
			"posting_date": src.posting_date,
			"stage": stage,
			"item_code": row.item_code,
			"heat": heat if heat is not None else (row.get("heat") if row.get("heat_type", "Foundry Heat") == "Foundry Heat" else None),
			"moulder": row.get("moulder"),
			"defect": row.get("defect") or "Other",
			"qty": qty,
			"source_warehouse": source_warehouse,
			"company": src.get("company") or default_company(),
			"reference_doctype": src.doctype,
			"reference_name": src.name,
		}
	)
	if not frappe.db.exists("Casting Defect", rej.defect):
		frappe.get_doc({"doctype": "Casting Defect", "defect_name": rej.defect, "category": "Other"}).insert(ignore_permissions=True)
	rej.flags.ignore_permissions = True
	rej.insert()
	rej.submit()
	return rej.name
