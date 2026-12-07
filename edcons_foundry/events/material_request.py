"""Material Request → activity feed. ERPNext's own auto re-order (Stock Settings) raises these
when stock falls below the Item re-order level; this makes them visible to the foundry."""

from frappe import _

from edcons_foundry.utils.foundry import log_activity


def after_insert(doc, method=None):
	auto = (doc.owner == "Administrator") or bool(doc.get("is_auto_reorder"))
	items = ", ".join(sorted({d.item_code for d in doc.items})[:5])
	log_activity(
		"Purchase",
		_("{0} {1} raised for {2}").format(_("Auto re-order") if auto else _("Material Request"), doc.name, items),
		doc,
		"Auto re-order" if auto else "Material Request raised",
	)
