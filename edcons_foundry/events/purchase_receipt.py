"""Purchase Receipt → activity feed so the Command Centre shows raw material arriving."""

from frappe import _
from frappe.utils import flt

from edcons_foundry.utils.foundry import log_activity


def on_submit(doc, method=None):
	kg = sum(flt(d.stock_qty) for d in doc.items if (d.stock_uom or "").lower() in ("kg", "kgs"))
	log_activity(
		"Purchase",
		_("{0} received from {1}: {2} item line(s){3}, value ₹{4}").format(
			doc.name,
			doc.supplier_name or doc.supplier,
			len(doc.items),
			_(", {0} kg").format(flt(kg, 0)) if kg else "",
			flt(doc.base_grand_total, 0),
		),
		doc,
		"Purchase Receipt submitted",
	)
