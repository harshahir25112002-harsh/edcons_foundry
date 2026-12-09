const CASTING_LOT_COLOUR = {
	Poured: "orange",
	"Shaken Out": "orange",
	"In Finishing": "blue",
	"Final QC": "purple",
	Approved: "green",
	Packed: "green",
	Dispatched: "gray",
	Blocked: "red",
};

frappe.listview_settings["Casting Lot"] = {
	add_fields: ["status", "next_step", "balance_qty"],
	get_indicator(doc) {
		const s = doc.status || "Poured";
		return [__(s), CASTING_LOT_COLOUR[s] || "gray", "status,=," + s];
	},
};
