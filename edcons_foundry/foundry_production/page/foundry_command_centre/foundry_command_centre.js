// Foundry Command Centre: the whole foundry on one screen, in flow order. Each card shows how many
// jobs wait at that stage and opens the list behind it. Numbers come from edcons_foundry.api.

frappe.pages["foundry-command-centre"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Foundry Command Centre"), single_column: true });
	wrapper.fcc = new FoundryCommandCentre(page);
};

frappe.pages["foundry-command-centre"].on_page_show = function (wrapper) {
	wrapper.fcc && wrapper.fcc.refresh();
};

const FCC_E = (s) => frappe.utils.escape_html(s == null ? "" : String(s));
const FCC_N = (v, d = 0) => (Number(v) || 0).toLocaleString("en-IN", { minimumFractionDigits: d, maximumFractionDigits: d });

class FoundryCommandCentre {
	constructor(page) {
		this.page = page;
		this.date = frappe.datetime.get_today();
		this.$body = $(`<div class="fcc"></div>`).appendTo(page.main);
		this.date_field = page.add_field({
			fieldname: "date",
			label: __("Date"),
			fieldtype: "Date",
			default: this.date,
			change: () => {
				this.date = this.date_field.get_value() || frappe.datetime.get_today();
				this.refresh();
			},
		});
		page.set_primary_action(__("New Heat"), () => frappe.new_doc("Foundry Heat"), "add");
		page.add_menu_item(__("New Moulding Entry"), () => frappe.new_doc("Moulding Entry"));
		page.add_menu_item(__("New Sand Preparation"), () => frappe.new_doc("Sand Preparation"));
		page.add_menu_item(__("Foundry Settings"), () => frappe.set_route("Form", "Foundry Settings"));
		page.set_secondary_action(__("Refresh"), () => this.refresh(), "refresh");
		frappe.realtime.on("foundry_activity", () => this.schedule_refresh());
	}

	schedule_refresh() {
		clearTimeout(this._t);
		this._t = setTimeout(() => this.refresh(), 2500);
	}

	refresh() {
		frappe.call({
			method: "edcons_foundry.api.get_command_centre",
			args: { date: this.date },
			callback: (r) => r.message && this.render(r.message),
		});
	}

	render(d) {
		this.$body.html(`
			<div class="fcc-kpis">${d.kpis.map((k) => this.kpi(k)).join("")}</div>
			<h3 class="fcc-h">${__("Where the work is waiting")} <span class="note">${__("click a card to open the list")}</span></h3>
			<div class="fcc-flow">${d.flow.map((c, i) => this.card(c, i)).join("")}</div>
			<div class="fcc-grid">
				<div class="fcc-panel"><h3>${__("Heats on")} ${frappe.datetime.str_to_user(d.date)}</h3><div class="fcc-heats">${this.heats(d.heats)}</div></div>
				<div class="fcc-panel"><h3>${__("Rejections by defect (30 days)")}</h3><div class="fcc-chart-defects"></div></div>
			</div>
			<div class="fcc-panel"><h3>${__("Molten metal (kg) and yield % – last 30 days")}</h3><div class="fcc-chart-melt"></div></div>
			<div class="fcc-panel"><h3>${__("What happened")}</h3><div class="fcc-feed">${this.feed(d.activity)}</div></div>
		`);
		this.$body.find(".fcc-card").on("click", (e) => {
			const c = d.flow[$(e.currentTarget).data("i")];
			const [kind, target, filters] = c.route;
			if (kind === "query-report") frappe.set_route("query-report", target, filters || {});
			else frappe.set_route("List", target, filters || {});
		});
		this.charts(d.charts);
	}

	kpi(k) {
		let v = k.value;
		if (k.fmt === "kg") v = `${FCC_N(v)} <small>kg</small>`;
		else if (k.fmt === "pct") v = `${FCC_N(v, 1)}<small>%</small>`;
		else if (k.fmt === "money") v = format_currency(v, frappe.defaults.get_default("currency"), 0);
		else v = FCC_N(v);
		const bad = k.bad_above && k.value > k.bad_above ? " bad" : "";
		return `<div class="fcc-kpi${bad}"><small>${FCC_E(k.label)}</small><b>${v}</b></div>`;
	}

	card(c, i) {
		return `<div class="fcc-card ${c.state}" data-i="${i}" title="${FCC_E(c.label)}">
			<div class="n">${FCC_N(c.count)}</div>
			<div class="l">${FCC_E(c.label)}</div>
			<div class="s">${FCC_E(c.sub)}</div>
		</div>`;
	}

	heats(rows) {
		if (!rows.length) return `<div class="note">${__("No heat on this day yet.")} <a href="/app/foundry-heat/new">${__("Start a heat")}</a></div>`;
		const cls = { Charging: "run", "QC Pending": "wait", "QC Rejected": "alert", "QC Approved": "run", Poured: "done", Closed: "ok" };
		return rows
			.map(
				(h) => `<a class="fcc-heat ${cls[h.status] || ""}" href="/app/foundry-heat/${encodeURIComponent(h.name)}">
				<b>${FCC_E(h.name)}</b><span>${FCC_E(__(h.status))}</span>
				<small>${FCC_E(h.grade || "")} · ${FCC_E(h.furnace || "")}</small>
				<small>${FCC_N(h.molten_weight)} kg${h.lots_count ? ` · ${h.lots_count} ${__("lots")}` : ""}${h.yield_pct ? ` · ${FCC_N(h.yield_pct, 1)}%` : ""}</small>
			</a>`
			)
			.join("");
	}

	feed(rows) {
		if (!rows.length) return `<div class="note">${__("Nothing yet.")}</div>`;
		return rows
			.map((a) => {
				const link = a.reference_name ? ` <a href="/app/${frappe.router.slug(a.reference_doctype)}/${encodeURIComponent(a.reference_name)}">${FCC_E(a.reference_name)}</a>` : "";
				return `<div class="fcc-act ${FCC_E((a.activity_type || "").toLowerCase())}">
					<span class="t">${frappe.datetime.prettyDate(a.activity_time)}</span>
					<span class="k">${FCC_E(__(a.activity_type))}</span>
					<span class="m">${FCC_E(a.message)}${link}</span></div>`;
			})
			.join("");
	}

	charts(c) {
		const melt = this.$body.find(".fcc-chart-melt")[0];
		new frappe.Chart(melt, {
			type: "axis-mixed",
			height: 220,
			data: {
				labels: c.days,
				datasets: [
					{ name: __("Molten kg"), values: c.molten, chartType: "bar" },
					{ name: __("Yield %"), values: c.yield, chartType: "line" },
				],
			},
			colors: ["#e0561c", "#1d6fd1"],
			axisOptions: { xIsSeries: 1, xAxisMode: "tick" },
			barOptions: { spaceRatio: 0.4 },
		});
		const def = this.$body.find(".fcc-chart-defects")[0];
		if (c.defects.labels.length) {
			new frappe.Chart(def, {
				type: "bar",
				height: 200,
				data: { labels: c.defects.labels, datasets: [{ name: __("Rejected"), values: c.defects.values }] },
				colors: ["#d93636"],
			});
		} else {
			$(def).html(`<div class="note">${__("No rejections in the last 30 days.")}</div>`);
		}
	}
}
