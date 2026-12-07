# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from edcons_foundry.utils.foundry import (
	cancel_linked_stock_entries,
	check_sand,
	get_settings,
	log_activity,
	make_stock_entry,
	notify,
)


class SandMixBatchLog(Document):
	def validate(self):
		s = get_settings()
		self.spec_fm = self.spec_fm or s.default_spec_fm
		self.spec_hand = self.spec_hand or s.default_spec_hand
		bad = 0
		for i, b in enumerate(self.batches, 1):
			if not b.batch_no:
				b.batch_no = str(i)
			if not flt(b.bentonite):
				b.bentonite = flt(s.bentonite_per_batch)
			if not flt(b.coal_dust):
				b.coal_dust = flt(s.coal_dust_per_batch)
			spec = self.spec_hand if b.mould_type == "Hand" else self.spec_fm
			dev = check_sand(spec, b.as_dict())
			has_result = any(flt(b.get(f)) for f in ("moisture", "compactability", "gcs", "permeability", "mould_hardness"))
			b.status = ("Out of Spec" if dev else "OK") if has_result else ""
			b.deviations = "; ".join(dev)[:140]
			bad += 1 if dev else 0
		self.total_batches = len(self.batches)
		self.out_of_spec = bad
		self.total_bentonite = sum(flt(b.bentonite) for b in self.batches)
		self.total_coal_dust = sum(flt(b.coal_dust) for b in self.batches)
		self.total_new_sand = sum(flt(b.new_sand) for b in self.batches)

	def on_submit(self):
		s = get_settings()
		if s.auto_stock_entries and s.rm_warehouse:
			items = []
			for field, qty in (("bentonite_item", self.total_bentonite), ("coal_dust_item", self.total_coal_dust), ("new_sand_item", self.total_new_sand)):
				if s.get(field) and flt(qty):
					items.append({"item_code": s.get(field), "qty": qty, "s_warehouse": s.rm_warehouse})
			self.db_set("stock_entry", make_stock_entry(self, "Material Issue", items, remarks=_("Sand plant consumption")))
		log_activity(
			"Production",
			_("{0}: {1} sand batches, {2} kg bentonite and {3} kg coal dust consumed").format(
				self.name, self.total_batches, flt(self.total_bentonite, 1), flt(self.total_coal_dust, 1)
			),
			self,
			"Sand consumption posted",
		)
		if self.out_of_spec:
			notify(
				["Quality Manager", "Manufacturing Manager"],
				_("{0} of {1} sand batches out of specification on {2}").format(self.out_of_spec, self.total_batches, self.posting_date),
				self,
				"Sand out of spec",
			)

	def on_cancel(self):
		cancel_linked_stock_entries(self)
