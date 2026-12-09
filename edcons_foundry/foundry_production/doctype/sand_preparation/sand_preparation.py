# Copyright (c) 2026, EDCONS (MKS) Castings and contributors
# For license information, please see license.txt

"""Sand Preparation: every batch mixed in a shift (new sand, recovered sand, additives, water) with
its test results. Runs alongside melting. On submit the new sand and additives leave the store."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from edcons_foundry.utils.foundry import cancel_stock_entries, get_settings, make_stock_entry, notify


class SandPreparation(Document):
	def validate(self):
		s = get_settings()
		limits = [
			("moisture", _("Moisture %"), s.moisture_min, s.moisture_max),
			("compactability", _("Compactability %"), s.compact_min, s.compact_max),
			("gcs", _("GCS"), s.gcs_min, s.gcs_max),
			("permeability", _("Permeability"), s.perm_min, s.perm_max),
		]
		totals = dict.fromkeys(("new", "ret", "bent", "coal", "water"), 0)
		bad = 0
		notes = []
		for i, b in enumerate(self.batches, 1):
			if not flt(b.bentonite_kg):
				b.bentonite_kg = flt(s.bentonite_per_batch)
			if not flt(b.coal_dust_kg):
				b.coal_dust_kg = flt(s.coal_dust_per_batch)
			dev = []
			tested = False
			for field, label, lo, hi in limits:
				v = flt(b.get(field))
				if not v:
					continue
				tested = True
				if flt(lo) and v < flt(lo):
					dev.append(f"{label} {v} < {lo}")
				if flt(hi) and v > flt(hi):
					dev.append(f"{label} {v} > {hi}")
			b.result = ("Not OK" if dev else "OK") if tested else ""
			b.deviation = "; ".join(dev)
			if dev:
				bad += 1
				notes.append(_("Batch {0}: {1}").format(i, b.deviation))
			totals["new"] += flt(b.new_sand_kg)
			totals["ret"] += flt(b.return_sand_kg)
			totals["bent"] += flt(b.bentonite_kg)
			totals["coal"] += flt(b.coal_dust_kg)
			totals["water"] += flt(b.water_litre)
		self.total_batches = len(self.batches)
		self.total_new_sand = totals["new"]
		self.total_return_sand = totals["ret"]
		self.total_bentonite = totals["bent"]
		self.total_coal_dust = totals["coal"]
		self.total_water = totals["water"]
		self.batches_not_ok = bad
		self.qc_notes = "\n".join(notes)
		tested = any(b.result for b in self.batches)
		self.qc_status = ("Not OK" if bad else "OK") if tested else "Pending"

	def on_submit(self):
		s = get_settings()
		rows = []
		for item, qty in ((s.new_sand_item, self.total_new_sand), (s.bentonite_item, self.total_bentonite), (s.coal_dust_item, self.total_coal_dust)):
			if item and flt(qty) > 0:
				rows.append({"item_code": item, "qty": qty, "s_warehouse": s.rm_warehouse})
		if rows:
			self.db_set("stock_entry", make_stock_entry(self, "Material Issue", rows, remarks=_("Sand plant use, {0} shift").format(self.shift)))
		if self.batches_not_ok:
			notify(
				["Quality Manager", "Foundry Supervisor"],
				_("{0}: {1} sand batch(es) out of limits – {2}").format(self.name, self.batches_not_ok, (self.qc_notes or "").replace("\n", "; ")),
				self,
				"Sand out of limits",
			)

	def on_cancel(self):
		cancel_stock_entries(self)
