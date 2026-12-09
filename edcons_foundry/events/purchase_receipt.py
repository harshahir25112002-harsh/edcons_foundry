"""Purchase Receipt: raw material comes in, QC splits it into accepted and rejected.

ERPNext already does the QC split (Quality Inspection + Accepted / Rejected qty on each row).
This hook only fills the Rejected Material Store from Foundry Settings, so rejected stock never
lands in the store that production draws from, and writes the activity feed.
"""

from frappe import _
from frappe.utils import flt

from edcons_foundry.utils.foundry import get_settings, log_activity


def before_validate(doc, method=None):
	if doc.docstatus != 0 or doc.get("is_return"):
		return
	rejected = get_settings().rejected_warehouse
	if not rejected:
		return
	for d in doc.items:
		if flt(d.rejected_qty) and not d.rejected_warehouse:
			d.rejected_warehouse = rejected
	if any(flt(d.rejected_qty) for d in doc.items) and not doc.get("rejected_warehouse"):
		doc.rejected_warehouse = rejected


def on_submit(doc, method=None):
	kg = sum(flt(d.stock_qty) for d in doc.items if (d.stock_uom or "").lower() in ("kg", "kgs"))
	rejected = sum(flt(d.rejected_qty) for d in doc.items)
	log_activity(
		"Purchase",
		_("{0} received from {1}: {2} line(s){3}{4}, value ₹{5}").format(
			doc.name,
			doc.supplier_name or doc.supplier,
			len(doc.items),
			_(", {0} kg accepted").format(flt(kg, 0)) if kg else "",
			_(", {0} rejected by QC").format(flt(rejected, 0)) if rejected else "",
			flt(doc.base_grand_total, 0),
		),
		doc,
		"Purchase Receipt submitted",
	)
