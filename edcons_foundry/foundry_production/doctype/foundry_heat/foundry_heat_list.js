const FOUNDRY_HEAT_COLOUR = {
	Charging: "orange",
	"QC Pending": "yellow",
	"QC Rejected": "red",
	"QC Approved": "blue",
	Poured: "purple",
	Closed: "green",
	Cancelled: "red",
};

frappe.listview_settings["Foundry Heat"] = {
	add_fields: ["status", "qc_status", "yield_pct", "tensile_result"],
	get_indicator(doc) {
		if (doc.docstatus === 2) return [__("Cancelled"), "red", "docstatus,=,2"];
		if (doc.tensile_result === "Fail") return [__("Tensile failed"), "red", "tensile_result,=,Fail"];
		const s = doc.status || "Charging";
		return [__(s), FOUNDRY_HEAT_COLOUR[s] || "gray", "status,=," + s];
	},
	formatters: {
		yield_pct(value) {
			if (!value) return "";
			return `<span style="font-weight:600">${format_number(value, null, 1)} %</span>`;
		},
	},
	onload(listview) {
		listview.page.add_inner_button(__("Command Centre"), () => frappe.set_route("foundry-command-centre"));
	},
};
