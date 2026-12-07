const FOUNDRY_STAGE_COLOUR = {
	Charging: "orange",
	Tapped: "yellow",
	Poured: "blue",
	"Shot Blasted": "gray",
	Inspected: "purple",
	"In Finished Goods": "green",
	Dispatched: "darkgrey",
};

frappe.listview_settings["Foundry Heat"] = {
	add_fields: ["stage", "chemistry_status", "yield_pct"],
	get_indicator(doc) {
		if (doc.docstatus === 2) return [__("Cancelled"), "red", "docstatus,=,2"];
		if (doc.chemistry_status === "Out of Range" && doc.docstatus === 1) return [__("Off grade"), "red", "chemistry_status,=,Out of Range"];
		const s = doc.stage || "Charging";
		return [__(s), FOUNDRY_STAGE_COLOUR[s] || "gray", "stage,=," + s];
	},
	formatters: {
		yield_pct(value) {
			if (!value) return "";
			const bad = value > 100 || value < 60;
			return `<span style="font-weight:600;color:${bad ? "var(--red-600)" : "inherit"}">${format_number(value, null, 1)} %</span>`;
		},
	},
	onload(listview) {
		listview.page.add_inner_button(__("Command Centre"), () => frappe.set_route("foundry-command-centre"));
	},
};
