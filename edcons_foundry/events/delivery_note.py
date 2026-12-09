"""Delivery Note → castings are taken only from QC-approved lots (picked for you, oldest first), the
lots are marked dispatched, and the pattern is freed when the order is fully delivered."""

import frappe
from frappe import _
from frappe.utils import cint, flt

from edcons_foundry.events.sales_order import is_casting, release_patterns
from edcons_foundry.utils.foundry import log_activity


def before_validate(doc, method=None):
	if doc.get("is_return"):
		return
	if doc.docstatus == 0:
		allocate_lots(doc)
	check_lots(doc)


def allocate_lots(doc):
	used = {}
	for row in doc.items:
		if row.get("casting_lot"):
			used[row.casting_lot] = used.get(row.casting_lot, 0) + flt(row.stock_qty or row.qty)
	for row in list(doc.items):
		if row.get("casting_lot") or not is_casting(row.item_code) or flt(row.qty) <= 0:
			continue
		need = flt(row.stock_qty or (flt(row.qty) * flt(row.conversion_factor or 1)))
		marking = frappe.db.get_value("Sales Order Item", row.so_detail, "marking") if row.get("so_detail") else None
		lots = available_lots(row.item_code, row.get("against_sales_order"), doc.customer, used, marking)
		if sum(l.free for l in lots) < need:
			frappe.throw(
				_("Row {0}: only {1} QC-approved castings of {2} are ready in lots, {3} needed. Finish the Final QC of the lots first.").format(
					row.idx, int(sum(l.free for l in lots)), row.item_code, int(need)
				),
				title=_("Not enough approved castings"),
			)
		first = True
		for lot in lots:
			if need <= 0:
				break
			take = min(need, lot.free)
			target = row
			if not first:
				data = {k: v for k, v in row.as_dict().items() if k not in ("name", "idx", "creation", "modified", "owner", "modified_by", "docstatus")}
				target = doc.append("items", data)
			target.casting_lot = lot.name
			target.foundry_heat = lot.heat
			target.qty = take / flt(row.conversion_factor or 1)
			target.stock_qty = take
			used[lot.name] = used.get(lot.name, 0) + take
			need -= take
			first = False


def available_lots(item_code, sales_order, customer, used, marking=None):
	lots = frappe.get_all(
		"Casting Lot",
		filters={"item_code": item_code, "status": ["in", ["Approved", "Packed"]], "balance_qty": [">", 0]},
		fields=["name", "heat", "balance_qty", "sales_order", "customer", "marking", "final_approved_on"],
		order_by="final_approved_on asc",
	)
	for l in lots:
		l.free = flt(l.balance_qty) - used.get(l.name, 0)
	lots = [l for l in lots if l.free > 0]

	# this order's lots first (same marking first), then this customer's, then free stock; oldest first in each
	def rank(l):
		same_order = sales_order and l.sales_order == sales_order
		return (0 if same_order else (1 if l.customer == customer else 2), 0 if (l.marking or "") == (marking or "") else 1)

	return sorted(lots, key=rank)


def check_lots(doc):
	need = {}
	for row in doc.items:
		if not row.get("casting_lot"):
			continue
		lot = frappe.db.get_value("Casting Lot", row.casting_lot, ["item_code", "status", "balance_qty"], as_dict=True)
		if not lot:
			frappe.throw(_("Row {0}: Casting Lot {1} not found").format(row.idx, row.casting_lot))
		if lot.item_code != row.item_code:
			frappe.throw(_("Row {0}: lot {1} is for {2}").format(row.idx, row.casting_lot, lot.item_code))
		if lot.status not in ("Approved", "Packed"):
			frappe.throw(_("Row {0}: lot {1} is {2}; only QC-approved lots can be dispatched").format(row.idx, row.casting_lot, _(lot.status)))
		need[row.casting_lot] = need.get(row.casting_lot, 0) + flt(row.stock_qty or row.qty)
		if need[row.casting_lot] > flt(lot.balance_qty) + 0.001:
			frappe.throw(_("Lot {0} has only {1} castings ready").format(row.casting_lot, lot.balance_qty))


def refresh_lot(lot):
	dispatched = flt(
		frappe.db.sql(
			"""select sum(i.stock_qty) from `tabDelivery Note Item` i join `tabDelivery Note` d on d.name = i.parent
			where d.docstatus = 1 and i.casting_lot = %s""",
			lot,
		)[0][0]
	)
	l = frappe.db.get_value("Casting Lot", lot, ["approved_qty", "packed_qty", "final_approved_on"], as_dict=True)
	balance = max(cint(l.approved_qty) - cint(dispatched), 0)
	if not l.final_approved_on:
		status = None
	elif cint(l.approved_qty) and cint(dispatched) >= cint(l.approved_qty):
		status = "Dispatched"
	else:
		status = "Packed" if cint(l.packed_qty) else "Approved"
	values = {"dispatched_qty": cint(dispatched), "balance_qty": balance}
	if status:
		values["status"] = status
		values["next_step"] = _("Done: all approved castings dispatched") if status == "Dispatched" else _("Make the Delivery Note from the Sales Order: this lot is picked for you")
	frappe.db.set_value("Casting Lot", lot, values, update_modified=False)


def on_submit(doc, method=None):
	for lot in {r.casting_lot for r in doc.items if r.get("casting_lot")}:
		refresh_lot(lot)
	for so in {r.against_sales_order for r in doc.items if r.get("against_sales_order")}:
		if flt(frappe.db.get_value("Sales Order", so, "per_delivered")) >= 100:
			release_patterns(so)
	pcs = sum(flt(r.stock_qty) for r in doc.items if r.get("casting_lot"))
	if pcs:
		log_activity(
			"Sales",
			_("{0} dispatched to {1}: {2} castings from lot(s) {3}").format(
				doc.name, doc.customer_name or doc.customer, int(pcs), ", ".join(sorted({r.casting_lot for r in doc.items if r.get("casting_lot")}))
			),
			doc,
			"Dispatch from approved lots",
		)


def on_cancel(doc, method=None):
	for lot in {r.casting_lot for r in doc.items if r.get("casting_lot")}:
		refresh_lot(lot)
