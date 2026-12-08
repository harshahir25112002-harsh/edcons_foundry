// Foundry Command Centre: live plant flow, KPIs, charts, reports and the automation feed.
// All numbers come from edcons_foundry.api.get_command_centre; nothing here is simulated.

frappe.pages["foundry-command-centre"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Foundry Command Centre"),
		single_column: true,
	});
	wrapper.fcc = new FoundryCommandCentre(page);
};

frappe.pages["foundry-command-centre"].on_page_show = function (wrapper) {
	wrapper.fcc && wrapper.fcc.refresh();
};

frappe.pages["foundry-command-centre"].on_page_hide = function (wrapper) {
	wrapper.fcc && wrapper.fcc.close_drawer();
};

const FCC_E = (s) => frappe.utils.escape_html(s == null ? "" : String(s));
const FCC_N = (v, d = 0) =>
	(Number(v) || 0).toLocaleString("en-IN", { minimumFractionDigits: d, maximumFractionDigits: d });

// heat stage -> station index on the drawing, and chip state
const FCC_STAGE = {
	Charging: [2, "run"],
	Tapped: [5, "run"],
	Poured: [7, "wait"],
	"Shot Blasted": [8, "wait"],
	Inspected: [9, "run"],
	"In Finished Goods": [10, "done"],
	Dispatched: [11, "done"],
};
const FCC_STAGES = Object.keys(FCC_STAGE);
// Colours follow the desk theme (Light, Dark, or Automatic = the computer's setting).
// Neutrals come from Frappe's own CSS variables; accents from the matching palette below.
const FCC_PAL = {
	dark: {
		mol: "#ff6a2b", blue: "#4da3ff", green: "#34d399", amber: "#fbbf24", red: "#f05252", wait: "#8a95a1", redtext: "#f39b9b",
		bar2: "#5d6873", floor: "#2a313a", ground: "#11161b", track: "#232a33", idle: "#4a535e", chip: "#151a1f",
		area0: "rgba(251,191,36,.28)", area1: "rgba(251,191,36,0)",
		stages: ["#ff6a2b", "#ffb347", "#4da3ff", "#8a95a1", "#a78bfa", "#34d399", "#2a9d76"],
		pal: ["#ff6a2b", "#4da3ff", "#9aa4ae", "#a78bfa", "#fbbf24", "#34d399", "#f472b6", "#22d3ee", "#c084fc", "#f87171"],
		ink: "#e9edf1", mut: "#9aa4ae", line: "#3a424c", card: "#1a2027",
	},
	light: {
		mol: "#e0561c", blue: "#1d6fd1", green: "#0f8a5f", amber: "#c98a12", red: "#d93636", wait: "#7b8590", redtext: "#c62828",
		bar2: "#aab2bb", floor: "#b8c0c8", ground: "#eceff2", track: "#e4e8ec", idle: "#c3c9cf", chip: "#ffffff",
		area0: "rgba(201,138,18,.22)", area1: "rgba(201,138,18,0)",
		stages: ["#e0561c", "#d98a1f", "#1d6fd1", "#7b8590", "#6d4fd6", "#0f8a5f", "#0b6b4a"],
		pal: ["#e0561c", "#1d6fd1", "#7b8590", "#6d4fd6", "#c98a12", "#0f8a5f", "#d9467f", "#0e9bb5", "#9b51e0", "#d93636"],
		ink: "#1f272e", mut: "#6c7680", line: "#d1d8dd", card: "#ffffff",
	},
};
const FCC_SC = {};
let FCC_T = {};

function fcc_theme() {
	const dark = document.documentElement.getAttribute("data-theme") === "dark";
	const base = dark ? FCC_PAL.dark : FCC_PAL.light;
	const cs = getComputedStyle(document.documentElement);
	const v = (name, fallback) => (cs.getPropertyValue(name) || "").trim() || fallback;
	FCC_T = Object.assign({ dark }, base, {
		ink: v("--text-color", base.ink),
		mut: v("--text-muted", base.mut),
		line: v("--border-color", base.line),
		card: v("--card-bg", v("--fg-color", base.card)),
	});
	Object.assign(FCC_SC, { run: FCC_T.blue, wait: FCC_T.wait, rej: FCC_T.red, done: FCC_T.green });
	return FCC_T;
}

const FCC_REPORTS = [
	["Daily Melt and Cost", __("Heats by day with charge, FAR, yield, power and metal cost. Expand a day to see its heats."), "PR 2 / PR 9"],
	["Melting Charge Summary", __("Monthly charge mix: pig, returns, scrap, alloys, cost per kg and yield."), "PR 9"],
	["Rejection Analysis", __("Rejections by defect, moulder, item and stage, with the cost of the metal lost."), "PR 17 / 19"],
	["Moulder Production", __("Castings, weight and rejection % per moulder or contractor, for billing and review."), "PR 7"],
	["Order Position", __("Every open order line: ordered, dispatched, in stock, in process and still to cast."), "PR 8"],
	["Finishing Stock in Hand", __("Unfinished and finished stock by item and customer, as in the finishing sheet."), "PR 21"],
	["Power Consumption", __("Meter readings, heats and kWh per tonne by day and furnace against the target."), "PR 27 / 28"],
	["PM Plan vs Performed", __("Every machine's maintenance plan against the jobs actually done."), "PR 24"],
];

const FCC_RULES = [
	["Foundry Heat submitted", __("Induction heat submitted"), __("Charge issued from RM Store by Stock Entry; metal cost per kg set; furnace lining count moved on")],
	["Cupola Heat submitted", __("Cupola heat submitted"), __("Pig, returns, scrap, coke and limestone issued; cost per kg set")],
	["Production Report submitted", __("Production report submitted"), __("Castings received into WIP-Cast at heat cost; runners into Return Yard; FAR, yield and rejection written back to each heat")],
	["Rejection re-melt loop", __("Casting rejected"), __("Rejected pieces converted into return metal (Repack) so they go back into the next charge")],
	["First Line Inspection submitted", __("First line inspection submitted"), __("Good pieces moved WIP-Cast → WIP-Unfinished; rejections booked with defect and moulder")],
	["Finishing Inspection submitted", __("Finishing inspection submitted"), __("Finished pieces moved to Finished Goods; heat marked In Finished Goods")],
	["Delivery Note submitted", __("Delivery note submitted"), __("Heats marked Dispatched; matching load test certificate linked to the delivery")],
	["Load test certificate", __("Load test report submitted"), __("Pass / fail per EN 124 class; failures alert QC and sales")],
	["Purchase Receipt submitted", __("Material received"), __("Receipt shown on the plant flow and in this feed")],
	["Auto re-order", __("Stock below re-order level"), __("ERPNext raises a Material Request automatically for the buyer")],
	["Sand consumption posted", __("Sand mix log submitted"), __("Bentonite, coal dust and new sand issued from store")],
	["Sand out of spec", __("Sand batch outside limits"), __("Batch flagged red against PR 46 / PR 32 limits; QC and production alerted")],
	["Tapping temperature or CE outside grade", __("Heat chemistry or temperature off grade"), __("Heat flagged; QC and production alerted")],
	["Spectro result copied to heat", __("Spectro result saved"), __("Final chemistry copied onto the heat and checked against the grade")],
	["Power above target", __("Meter reading saved"), __("kWh per tonne worked out; alert when over target")],
	["PM jobs auto-created", __("PM task falls due"), __("PM Job created with the machine's checklist (PR 24)")],
	["PM overdue", __("PM job not done by due date"), __("Marked overdue; maintenance manager alerted")],
	["Breakdown reported", __("Breakdown logged"), __("Maintenance alerted at once (and production for critical machines)")],
	["Breakdown closed", __("Breakdown closed"), __("Downtime worked out; spares issued against the machine")],
	["Calibration due", __("Calibration due soon"), __("Reminder to QC before the due date")],
	["Rejection above limit", __("Inspection rejection over limit"), __("QC and production alerted")],
	["Moulder rejection above limit", __("Moulder over weekly limit"), __("Weekly alert with the moulder's figures")],
	["Daily summary", __("Day closes at 22:00"), __("Day summary logged and emailed to management")],
];

class FoundryCommandCentre {
	constructor(page) {
		this.page = page;
		this.charts = {};
		this.live = true;
		this.days = 30;
		this.date = frappe.datetime.get_today();
		this.data = null;
		fcc_theme();
		this.setup_toolbar();
		this.render_shell();
		this.make_drawer();
		this.bind();
		frappe.require("foundry_command_centre.bundle.js", () => this.refresh());
		frappe.realtime.on("foundry_activity", (d) => this.on_activity(d));
		// Theme switch (or the computer going dark/light in Automatic mode): redraw in the new colours
		this.theme_obs = new MutationObserver(() => this.on_theme());
		this.theme_obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
		this.timer = setInterval(() => {
			if (this.live && !document.hidden && frappe.get_route_str() === "foundry-command-centre") this.refresh(true);
		}, 60000);
	}

	// ------------------------------------------------------------------ toolbar
	setup_toolbar() {
		const p = this.page;
		this.f_date = p.add_field({
			fieldtype: "Date",
			fieldname: "date",
			label: __("Date"),
			default: this.date,
			change: () => {
				this.date = this.f_date.get_value() || frappe.datetime.get_today();
				this.refresh();
			},
		});
		this.f_days = p.add_field({
			fieldtype: "Select",
			fieldname: "days",
			label: __("Period"),
			options: [
				{ value: "7", label: __("Last 7 days") },
				{ value: "30", label: __("Last 30 days") },
				{ value: "90", label: __("Last 90 days") },
			],
			default: "30",
			change: () => {
				this.days = cint(this.f_days.get_value()) || 30;
				this.refresh();
			},
		});
		p.set_primary_action(__("Start a Heat"), () => frappe.new_doc("Foundry Heat"), "add");
		p.add_inner_button(__("Refresh"), () => this.refresh());
		p.add_menu_item(__("Foundry Settings"), () => frappe.set_route("Form", "Foundry Settings"));
		p.add_menu_item(__("Activity Log"), () => frappe.set_route("List", "Foundry Activity"));
		p.add_menu_item(__("Foundry Workspace"), () => frappe.set_route("foundry"));
	}

	render_shell() {
		const qa = [
			["Foundry Heat", __("Heat")],
			["Foundry Production Report", __("Production")],
			["Shot Blast Log", __("Shot Blast")],
			["First Line Inspection", __("First Line QC")],
			["Finishing Inspection", __("Finishing")],
			["Sand Mix Batch Log", __("Sand Batch")],
			["Breakdown Log", __("Breakdown")],
		];
		this.$w = $(`
		<div class="fcc">
			<div class="row-top">
				<div class="meta">
					<span class="live"><span class="dot"></span><a href="#" class="live-t">${__("Live")}</a></span>
					<span class="as-of"></span>
				</div>
				<div class="qa">${qa
					.map(([dt, l]) => `<button class="btn-q" data-new="${FCC_E(dt)}"><b>+</b>${FCC_E(l)}</button>`)
					.join("")}</div>
			</div>
			<div class="kpis"></div>
			<div class="panel">
				<div class="ph"><h2>${__("Plant flow")}</h2>
					<div class="legend">
						<span><i class="lg-run"></i>${__("working")}</span>
						<span><i class="lg-wait"></i>${__("waiting")}</span>
						<span><i class="lg-rej"></i>${__("off grade")}</span>
						<span><i class="lg-done"></i>${__("done")}</span>
						<span>${__("Click a heat for its journey, a station for its documents.")}</span>
					</div>
				</div>
				<div class="scroll"><svg class="plant" viewBox="0 6 1560 368" role="img" aria-label="${__("Foundry line from receiving to dispatch with live heats")}"></svg></div>
				<div class="stages" aria-label="${__("Heats by stage, last 30 days")}"></div>
			</div>
			<div class="tabs" role="tablist">
				<button class="tab" role="tab" aria-selected="true" data-p="dash">${__("Dashboard")}</button>
				<button class="tab" role="tab" aria-selected="false" data-p="rep">${__("Reports")}</button>
				<button class="tab" role="tab" aria-selected="false" data-p="auto">${__("Automation")}</button>
			</div>
			<section data-panel="dash">
				<div class="grid">
					${this.card("s8", "c1", __("Melt and yield"), __("Bars: tonnes charged. Line: yield % (FAR ÷ charge). Click a day to open it."))}
					${this.card("s4", "c2", __("Charge mix"), __("Metallic charge and alloys by weight."))}
					${this.card("s6", "c3", __("Rejection by defect"), __("Pareto of pieces rejected. Click a bar to drill into the report."))}
					${this.card("s6", "c4", __("Furnace power per tonne"), __("kWh per tonne from heat power readings, against the target."))}
					${this.card("s7", "c5", __("Order balance by customer"), __("Pieces delivered and still pending on open sales orders."))}
					${this.card("s5", "c6", __("Metal cost per kg"), __("Charge cost ÷ metallic charge, by day."))}
					${this.card("s7", "c7", __("Moulders"), __("Weight cast and rejection % at knockout, per moulder."))}
					${this.card("s5", "c8", __("Stock value by stage"), __("Raw material, return metal, work in process and finished goods."))}
				</div>
			</section>
			<section data-panel="rep" hidden>
				<div class="reps">${FCC_REPORTS.map(
					([r, d, src]) => `<div class="rep" tabindex="0" role="link" data-report="${FCC_E(r)}"><i>${FCC_E(src)}</i><h3>${FCC_E(__(r))}</h3><span>${FCC_E(d)}</span></div>`
				).join("")}</div>
			</section>
			<section data-panel="auto" hidden>
				<div class="grid">
					<div class="s7"><h2 style="margin-bottom:10px">${__("Rules running on their own")}</h2><div class="rules"></div></div>
					<div class="s5"><h2 style="margin-bottom:10px">${__("What the system did")}</h2><div class="feed"></div></div>
				</div>
			</section>
		</div>`).appendTo(this.page.main);
	}

	card(span, id, title, sub) {
		return `<div class="card ${span}"><h3>${FCC_E(title)}</h3><p>${FCC_E(sub)}</p><div class="ch" data-chart="${id}"></div></div>`;
	}

	make_drawer() {
		this.$drawer = $("body > .fcc-drawer");
		if (!this.$drawer.length) this.$drawer = $(`<aside class="fcc-drawer" aria-label="${__("Heat details")}"></aside>`).appendTo("body");
	}

	close_drawer() {
		this.$drawer && this.$drawer.removeClass("open");
	}

	bind() {
		const w = this.$w;
		w.on("click", "[data-new]", (e) => frappe.new_doc($(e.currentTarget).attr("data-new")));
		w.on("click", ".tab", (e) => this.tab($(e.currentTarget).attr("data-p")));
		w.on("click keydown", ".rep", (e) => {
			if (e.type === "keydown" && e.key !== "Enter") return;
			frappe.set_route("query-report", $(e.currentTarget).attr("data-report"));
		});
		w.on("click", ".live-t", (e) => {
			e.preventDefault();
			this.live = !this.live;
			w.find(".live-t").text(this.live ? __("Live") : __("Paused"));
			w.find(".dot").toggleClass("off", !this.live);
			if (this.live) this.refresh();
		});
		w.on("click", ".kpi", (e) => this.open_kpi($(e.currentTarget).attr("data-k")));
		w.on("click", ".ev", (e) => {
			const el = $(e.currentTarget);
			if (el.attr("data-dt") && el.attr("data-dn")) frappe.set_route("Form", el.attr("data-dt"), el.attr("data-dn"));
		});
		w.on("click", ".stages div", (e) =>
			frappe.set_route("List", "Foundry Heat", { stage: $(e.currentTarget).attr("data-stage"), docstatus: 1 })
		);
		const plant = w.find("svg.plant");
		plant.on("click keydown", ".chip, .stn", (e) => {
			if (e.type === "keydown" && e.key !== "Enter" && e.key !== " ") return;
			e.preventDefault();
			const el = $(e.currentTarget);
			if (el.hasClass("chip")) this.open_heat(el.attr("data-id"));
			else if (el.attr("data-route")) frappe.set_route(...el.attr("data-route").split("/"));
		});
		$(document).on("keydown.fcc", (e) => e.key === "Escape" && this.close_drawer());
		this.$drawer.on("click", ".x", () => this.close_drawer());
		this.ro = new ResizeObserver(() => Object.values(this.charts).forEach((c) => c.resize()));
		this.ro.observe(this.$w[0]);
	}

	on_theme() {
		fcc_theme();
		Object.values(this.charts).forEach((c) => c.dispose());
		this.charts = {};
		if (this.data) this.render();
	}

	tab(p) {
		this.$w.find(".tab").each((_, b) => b.setAttribute("aria-selected", b.dataset.p === p ? "true" : "false"));
		this.$w.find("section[data-panel]").each((_, s) => (s.hidden = s.dataset.panel !== p));
		setTimeout(() => Object.values(this.charts).forEach((c) => c.resize()), 0);
	}

	// ------------------------------------------------------------------ data
	refresh(quiet) {
		if (this.loading) return;
		this.loading = true;
		frappe
			.call({
				method: "edcons_foundry.api.get_command_centre",
				args: { date: this.date, days: this.days },
				freeze: false,
			})
			.then((r) => {
				this.data = r.message;
				this.render();
			})
			.catch(() => !quiet && frappe.show_alert({ message: __("Could not load the command centre"), indicator: "red" }))
			.finally(() => (this.loading = false));
	}

	render() {
		const d = this.data;
		this.$w.find(".as-of").text(
			__("EDCONS (MKS) Castings · {0} · updated {1}", [
				frappe.datetime.str_to_user(d.date),
				frappe.datetime.now_time().slice(0, 5),
			])
		);
		this.render_kpis(d.kpis);
		this.render_plant(d.flow, d.heats);
		this.render_stages(d.flow.stage_counts);
		this.render_charts(d.charts, d.settings);
		this.render_rules(d.rules || {});
		this.render_feed(d.activity || []);
	}

	// ------------------------------------------------------------------ KPIs
	render_kpis(kpis) {
		const spark = (arr, col) => {
			const a = (arr || []).map((v) => Number(v) || 0);
			if (a.length < 2 || !a.some((v) => v)) return "";
			const mx = Math.max(...a),
				mn = Math.min(...a);
			const pts = a
				.map((v, i) => `${((i / (a.length - 1)) * 100).toFixed(1)},${(26 - ((v - mn) / (mx - mn || 1)) * 22).toFixed(1)}`)
				.join(" ");
			return `<svg viewBox="0 0 100 28" preserveAspectRatio="none" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="${col}" stroke-width="1.6" vector-effect="non-scaling-stroke"/></svg>`;
		};
		const T = FCC_T;
		const colours = { melt: T.mol, yield: T.blue, rejection: T.red, power: T.amber, cost: T.mol };
		this.$w.find(".kpis").html(
			kpis
				.map((k) => {
					const num = typeof k.value === "number";
					const dec = k.unit === "%" || k.unit === "MT" || k.fmt === "currency" ? (k.unit === "MT" ? 2 : 1) : 0;
					const shown = num ? FCC_N(k.value, dec) : FCC_E(k.value);
					let delta = "";
					if (num && k.prev != null && k.spark.length > 1) {
						const dv = k.value - k.prev;
						if (Math.abs(dv) > 0.0001) {
							const good = k.good === "down" ? dv < 0 : dv > 0;
							delta = `<em class="${good ? "up" : "dn"}" title="${__("vs previous day")}">${dv > 0 ? "▲" : "▼"} ${FCC_N(Math.abs(dv), dec || 1)}</em>`;
						}
					}
					const warn = num && k.target && k.value > k.target;
					return `<div class="kpi${warn ? " warn" : ""}" tabindex="0" role="button" data-k="${FCC_E(k.key)}"
						title="${warn ? FCC_E(__("Above target {0}", [k.target])) : ""}">
						<small>${FCC_E(k.label)}</small><b>${shown}</b><span class="u">${FCC_E(k.unit)}</span>${delta}
						${spark(k.spark, colours[k.key] || T.blue)}</div>`;
				})
				.join("")
		);
	}

	open_kpi(key) {
		const range = { from_date: frappe.datetime.add_days(this.date, -(this.days - 1)), to_date: this.date };
		const map = {
			melt: ["Daily Melt and Cost", range],
			month: ["Melting Charge Summary", {}],
			yield: ["Daily Melt and Cost", range],
			rejection: ["Rejection Analysis", range],
			power: ["Power Consumption", range],
			cost: ["Melting Charge Summary", {}],
			wip: ["Finishing Stock in Hand", {}],
			fg: ["Finishing Stock in Hand", {}],
			orders: ["Order Position", {}],
			maint: ["PM Plan vs Performed", {}],
		};
		const [report, opts] = map[key] || map.melt;
		frappe.route_options = opts;
		frappe.set_route("query-report", report);
	}

	// ------------------------------------------------------------------ plant drawing
	render_plant(flow, heats) {
		const SX = [66, 190, 316, 442, 568, 694, 820, 946, 1072, 1198, 1324, 1462];
		const FY = 262;
		const st = flow.stations;
		const chips = (heats || []).map((h) => {
			const [idx, state] = FCC_STAGE[h.stage] || [2, "wait"];
			return {
				id: h.name,
				label: h.name.replace(/^HT-\d{4}-0*/, "HT-"),
				st: idx,
				s: h.chemistry_status === "Out of Range" ? "rej" : state,
				title: `${h.name} · ${h.furnace || ""} · ${h.grade || ""} · ${__(h.stage)}`,
			};
		});
		const busy = (i) => chips.some((c) => c.st === i && c.s === "run") || (st[i] && Number(st[i].value) > 0);
		let s = `<rect x="0" y="${FY}" width="1560" height="10" fill="${FCC_T.floor}"/><rect x="0" y="${FY + 10}" width="1560" height="110" fill="${FCC_T.ground}"/>`;
		s += SX.slice(0, -1)
			.map((x, i) => {
				const a = x + (i === 0 ? 54 : 52),
					b = SX[i + 1] - (i === 10 ? 64 : 52);
				const on = this.live && busy(i) && busy(i + 1);
				const c = on ? FCC_T.blue : FCC_T.idle;
				return `<rect x="${a}" y="${FY - 26}" width="${b - a}" height="12" rx="6" fill="${FCC_T.track}"/><line x1="${a + 6}" y1="${FY - 20}" x2="${b - 6}" y2="${FY - 20}" stroke="${c}" stroke-width="3" stroke-linecap="round" class="${on ? "flow" : ""}"/><path d="M${b - 10} ${FY - 25} l8 5 l-8 5" fill="none" stroke="${c}" stroke-width="2"/>`;
			})
			.join("");
		const ry = flow.return_yard || {};
		s += `<path d="M${SX[8]} ${FY + 52} V${FY + 70} H${SX[2]} V${FY + 64}" fill="none" stroke="${FCC_T.red}" stroke-width="2.5" stroke-dasharray="7 6" class="${this.live ? "flow" : ""}"/><path d="M${SX[9]} ${FY + 52} V${FY + 70} H${SX[8]}" fill="none" stroke="${FCC_T.red}" stroke-width="2.5" stroke-dasharray="7 6"/><path d="M${SX[2] - 6} ${FY + 64} l6 -9 l6 9" fill="${FCC_T.red}"/>
			<text x="${(SX[2] + SX[8]) / 2}" y="${FY + 92}" text-anchor="middle" fill="${FCC_T.redtext}" font-size="13">${FCC_E(
			__("Return yard {0} kg · {1} pcs rejected today · rejects and runners go back into the next heat", [
				FCC_N(ry.kg),
				FCC_N(ry.rejected_today),
			])
		)}</text>`;
		s += SX.map((x, i) => {
			const t = st[i] || {};
			return `<g class="stn" tabindex="0" role="link" data-route="${FCC_E(t.route || "")}" aria-label="${FCC_E(t.label)}">
				<rect x="${x - 60}" y="${FY - 130}" width="120" height="186" fill="transparent"/>${FCC_ART[i](x, FY)}
				<text class="sl" x="${x}" y="${FY + 30}" text-anchor="middle" fill="${FCC_T.ink}" font-size="14" font-weight="600">${FCC_E(t.label)}</text>
				<text x="${x}" y="${FY + 47}" text-anchor="middle" fill="${FCC_T.mut}" font-size="12">${FCC_E(FCC_N(t.value, t.value % 1 ? 1 : 0) + " " + (t.unit || ""))}</text></g>`;
		}).join("");
		SX.forEach((x, i) => {
			const at = chips.filter((c) => c.st === i);
			const top = FY - 128 - (i === 4 ? 10 : 0);
			at.slice(0, 4).forEach((c, j) => {
				const y = top - j * 26 - 20;
				s += `<g class="chip" data-id="${FCC_E(c.id)}" tabindex="0" role="button" aria-label="${FCC_E(c.title)}"><title>${FCC_E(c.title)}</title><rect x="${x - 50}" y="${y}" width="100" height="22" rx="11" fill="${FCC_T.chip}" stroke="${FCC_SC[c.s]}" stroke-width="1.6"/><circle cx="${x - 38}" cy="${y + 11}" r="4" fill="${FCC_SC[c.s]}"/><text x="${x - 28}" y="${y + 15.5}" fill="${FCC_T.ink}" font-size="12" font-weight="600">${FCC_E(c.label)}</text></g>`;
			});
			if (at.length > 4) s += `<text x="${x}" y="${top - 4 * 26 - 24}" text-anchor="middle" fill="${FCC_T.mut}" font-size="12">+${at.length - 4} ${__("more")}</text>`;
		});
		this.$w.find("svg.plant").html(s);
	}

	render_stages(counts) {
		const total = FCC_STAGES.reduce((a, k) => a + (counts[k] || 0), 0);
		const $s = this.$w.find(".stages");
		if (!total) {
			$s.html(`<div style="flex:1;color:var(--mut);cursor:default">${__("No heats in the last 30 days yet. Start a heat to see it move along the line.")}</div>`);
			return;
		}
		$s.html(
			FCC_STAGES.filter((k) => counts[k])
				.map(
					(k, i) =>
						`<div data-stage="${FCC_E(k)}" title="${FCC_E(__(k))}: ${counts[k]}" style="flex:${counts[k]};background:${FCC_T.stages[FCC_STAGES.indexOf(k)]}">${FCC_E(__(k))} ${counts[k]}</div>`
				)
				.join("")
		);
	}

	// ------------------------------------------------------------------ heat drawer
	open_heat(name) {
		frappe.call("edcons_foundry.foundry_production.doctype.foundry_heat.foundry_heat.get_heat_journey", { heat: name }).then((r) => {
			const { heat: h, events } = r.message;
			const cur = FCC_STAGES.indexOf(h.stage);
			const kv = [
				[__("Charge"), FCC_N(h.total_metallic) + " kg"],
				[__("FAR"), FCC_N(h.far_weight) + " kg"],
				[__("Yield"), FCC_N(h.yield_pct, 1) + " %"],
				[__("Rejection"), FCC_N(h.rejection_pct, 1) + " %"],
				[__("Tapping"), h.tapping_temp ? FCC_N(h.tapping_temp) + " °C" : "–"],
				[__("Cost"), "₹" + FCC_N(h.cost_per_kg, 2) + "/kg"],
				["C %", h.c_pct || "–"],
				["Si %", h.si_pct || "–"],
				["CE %", h.ce_pct ? FCC_N(h.ce_pct, 2) : "–"],
			];
			this.$drawer.html(`
				<button class="x">${__("Close")}</button>
				<h2>${FCC_E(h.name)}</h2>
				<p class="note">${FCC_E(frappe.datetime.str_to_user(h.posting_date))} · ${FCC_E(h.shift || "")} · ${FCC_E(h.furnace || "")} · ${FCC_E(h.grade || h.material || "")}</p>
				<div class="stagebar" title="${FCC_E(__(h.stage))}">${FCC_STAGES.map((s, i) => `<span class="${i < cur ? "on" : i === cur ? "cur" : ""}" title="${FCC_E(__(s))}"></span>`).join("")}</div>
				<p class="note">${__("Stage")}: <b style="color:var(--ink)">${FCC_E(__(h.stage))}</b>${
					h.chemistry_status === "Out of Range" ? ` · <span style="color:var(--red)">${FCC_E(h.chemistry_notes || __("chemistry off grade"))}</span>` : ""
				}</p>
				<div class="kv">${kv.map(([a, b]) => `<div><small>${FCC_E(a)}</small>${FCC_E(b)}</div>`).join("")}</div>
				<h3>${__("Charge")}</h3>
				<table><tbody>${(h.charges || [])
					.map((c) => `<tr><td>${FCC_E(c.item_code)}</td><td class="n">${FCC_N(c.qty_kg)} kg</td><td class="n">₹${FCC_N(c.amount)}</td></tr>`)
					.join("")}</tbody></table>
				<h3>${__("Journey and documents created")}</h3>
				<ul class="tl">${events
					.map(
						(e) => `<li style="--c:${e.title === __("Rejected") ? FCC_T.red : FCC_T.green}"><b>${FCC_E(e.title)}</b>
						<small>${FCC_E(frappe.datetime.str_to_user(e.time))}</small><br>
						<a href="/app/${frappe.router.slug(e.doctype)}/${encodeURIComponent(e.name)}">${FCC_E(e.doctype)} ${FCC_E(e.name)}</a>
						${e.detail ? `<br><small>${FCC_E(e.detail)}</small>` : ""}</li>`
					)
					.join("")}</ul>
				<button class="btn btn-primary btn-sm" data-open="${FCC_E(h.name)}">${__("Open heat")}</button>`);
			this.$drawer.find("[data-open]").on("click", () => {
				this.close_drawer();
				frappe.set_route("Form", "Foundry Heat", h.name);
			});
			this.$drawer.addClass("open");
			this.$drawer.find(".x").trigger("focus");
		});
	}

	// ------------------------------------------------------------------ charts
	render_charts(c, settings) {
		if (!window.echarts) {
			this.$w.find("[data-chart]").html(`<div class="empty">${__("Charts are loading. If this stays, run bench build for edcons_foundry.")}</div>`);
			return;
		}
		const T = FCC_T;
		const AX = { axisLine: { lineStyle: { color: T.line } }, axisLabel: { color: T.mut }, splitLine: { lineStyle: { color: T.track } } };
		const TT = { backgroundColor: T.card, borderColor: T.line, textStyle: { color: T.ink } };
		const base = {
			backgroundColor: "transparent",
			textStyle: { color: T.mut },
			tooltip: Object.assign({ trigger: "axis" }, TT),
			grid: { left: 48, right: 56, top: 30, bottom: 28 },
		};
		const days = c.labels.map((d) => moment(d).format("D MMM"));
		const narrow = this.$w.width() < 700;
		const has = (arr) => (arr || []).some((v) => Number(v));
		const mk = (id, opt, data_ok) => {
			const el = this.$w.find(`[data-chart="${id}"]`)[0];
			if (!data_ok) {
				if (this.charts[id]) {
					this.charts[id].dispose();
					delete this.charts[id];
				}
				el.innerHTML = `<div class="empty">${__("No data for this period yet. It fills in as documents are submitted.")}</div>`;
				return null;
			}
			if (!this.charts[id]) {
				el.innerHTML = "";
				this.charts[id] = echarts.init(el, null, { renderer: "canvas" });
			}
			this.charts[id].setOption(Object.assign({}, base, opt), true);
			return this.charts[id];
		};

		const c1 = mk(
			"c1",
			{
				legend: { data: [__("Charged t"), __("Yield %")], textStyle: { color: T.mut }, right: 0, top: 0 },
				xAxis: Object.assign({ type: "category", data: days }, AX, { axisLabel: { color: T.mut, interval: narrow ? 6 : "auto" } }),
				yAxis: [
					Object.assign({ type: "value", name: "t" }, AX),
					Object.assign({ type: "value", min: 50, max: 100 }, AX, { axisLabel: { color: T.mut, formatter: "{value}%" }, splitLine: { show: false } }),
				],
				series: [
					{ name: __("Charged t"), type: "bar", data: c.melt_mt, itemStyle: { color: T.mol, borderRadius: [3, 3, 0, 0] }, barMaxWidth: 18 },
					{
						name: __("Yield %"),
						type: "line",
						yAxisIndex: 1,
						smooth: true,
						connectNulls: true,
						data: c.yield_pct,
						lineStyle: { color: T.blue, width: 2.5 },
						itemStyle: { color: T.blue },
						symbolSize: 5,
					},
				],
			},
			has(c.melt_mt)
		);
		if (c1) {
			c1.off("click");
			c1.on("click", (p) => {
				const d = c.labels[p.dataIndex];
				frappe.route_options = { from_date: d, to_date: d };
				frappe.set_route("query-report", "Daily Melt and Cost");
			});
		}

		const pal = T.pal;
		mk(
			"c2",
			{
				tooltip: Object.assign({ trigger: "item", valueFormatter: (v) => FCC_N(v / 1000, 2) + " t" }, TT),
				legend: { type: "scroll", bottom: 0, textStyle: { color: T.mut }, itemWidth: 10, itemHeight: 10, pageTextStyle: { color: T.mut } },
				series: [
					{
						type: "pie",
						radius: ["46%", "70%"],
						center: ["50%", "42%"],
						itemStyle: { borderColor: T.card, borderWidth: 3 },
						label: { color: T.ink, formatter: "{d}%" },
						data: c.charge_mix.map((r, i) => ({ name: r.item_code, value: Math.round(r.kg), itemStyle: { color: pal[i % pal.length] } })),
					},
				],
			},
			c.charge_mix.length
		);

		const def = c.defects.filter((d) => d.defect);
		const tot = def.reduce((a, d) => a + Number(d.qty), 0);
		let cum = 0;
		const c3 = mk(
			"c3",
			{
				xAxis: Object.assign({ type: "category", data: def.map((d) => d.defect) }, AX, { axisLabel: { color: T.mut, interval: 0, rotate: narrow || def.length > 6 ? 30 : 0, fontSize: 11 } }),
				yAxis: [
					Object.assign({ type: "value", name: "pcs" }, AX),
					Object.assign({ type: "value", max: 100 }, AX, { axisLabel: { color: T.mut, formatter: "{value}%" }, splitLine: { show: false } }),
				],
				grid: { left: 48, right: 48, top: 30, bottom: 56 },
				series: [
					{
						type: "bar",
						name: __("Pieces"),
						data: def.map((d, i) => ({ value: d.qty, itemStyle: { color: i < 3 ? T.red : T.bar2, borderRadius: [3, 3, 0, 0] } })),
						barMaxWidth: 40,
					},
					{
						type: "line",
						name: __("Cumulative %"),
						yAxisIndex: 1,
						data: def.map((d) => +(((cum += Number(d.qty)) / (tot || 1)) * 100).toFixed(1)),
						lineStyle: { color: T.amber },
						itemStyle: { color: T.amber },
					},
				],
			},
			def.length
		);
		if (c3) {
			c3.off("click");
			c3.on("click", (p) => {
				if (p.seriesType !== "bar") return;
				frappe.route_options = { defect: p.name, from_date: c.labels[0], to_date: c.labels[c.labels.length - 1] };
				frappe.set_route("query-report", "Rejection Analysis");
			});
		}

		const target = settings.kwh_target;
		mk(
			"c4",
			{
				xAxis: Object.assign({ type: "category", data: days }, AX, { axisLabel: { color: T.mut, interval: narrow ? 6 : "auto" } }),
				yAxis: Object.assign({ type: "value", scale: true }, AX),
				series: [
					{
						type: "line",
						name: __("kWh per t"),
						smooth: true,
						connectNulls: true,
						data: c.kwh_per_mt,
						lineStyle: { color: T.amber, width: 2.5 },
						itemStyle: { color: T.amber },
						areaStyle: {
							color: { type: "linear", x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: T.area0 }, { offset: 1, color: T.area1 }] },
						},
						markLine: target
							? { silent: true, symbol: "none", data: [{ yAxis: target }], lineStyle: { color: T.red, type: "dashed" }, label: { color: T.red, formatter: __("target") + " {c}" } }
							: undefined,
					},
				],
			},
			has(c.kwh_per_mt)
		);

		const cust = c.orders.map((o) => o.customer).reverse();
		const c5 = mk(
			"c5",
			{
				tooltip: Object.assign({ trigger: "axis", axisPointer: { type: "shadow" } }, TT),
				legend: { top: 0, left: 0, itemGap: 16, textStyle: { color: T.mut }, itemWidth: 10, itemHeight: 10 },
				grid: { left: 110, right: 20, top: 30, bottom: 24 },
				xAxis: Object.assign({ type: "value" }, AX),
				yAxis: Object.assign({ type: "category", data: cust }, AX, { axisLabel: { color: T.mut, width: 100, overflow: "truncate" } }),
				series: [
					[__("Delivered"), "delivered", T.green],
					[__("Pending"), "pending", T.mol],
				].map(([n, k, col]) => ({
					name: n,
					type: "bar",
					stack: "a",
					data: c.orders.map((o) => Math.round(o[k])).reverse(),
					itemStyle: { color: col },
					barMaxWidth: 22,
				})),
			},
			c.orders.length
		);
		if (c5) {
			c5.off("click");
			c5.on("click", (p) => {
				frappe.route_options = { customer: p.name };
				frappe.set_route("query-report", "Order Position");
			});
		}

		mk(
			"c6",
			{
				xAxis: Object.assign({ type: "category", data: days }, AX, { axisLabel: { color: T.mut, interval: narrow ? 6 : "auto" } }),
				yAxis: Object.assign({ type: "value", scale: true }, AX, { axisLabel: { color: T.mut, formatter: "₹{value}" } }),
				tooltip: Object.assign({ trigger: "axis", valueFormatter: (v) => (v == null ? "–" : "₹" + FCC_N(v, 2)) }, TT),
				series: [
					{
						type: "line",
						name: __("₹ per kg"),
						smooth: true,
						connectNulls: true,
						data: c.cost_per_kg,
						lineStyle: { color: T.mol, width: 2.5 },
						itemStyle: { color: T.mol },
						markLine: { silent: true, symbol: "none", data: [{ type: "average", name: "avg" }], lineStyle: { color: T.mut, type: "dashed" }, label: { color: T.mut, formatter: "avg ₹{c}" } },
					},
				],
			},
			has(c.cost_per_kg)
		);

		const ml = c.moulders.filter((m) => m.moulder);
		const c7 = mk(
			"c7",
			{
				legend: { data: [__("Cast kg"), __("Rejection %")], textStyle: { color: T.mut }, right: 0, top: 0 },
				xAxis: Object.assign({ type: "category", data: ml.map((m) => m.moulder) }, AX, { axisLabel: { color: T.mut, interval: 0, rotate: ml.length > 6 ? 30 : 0, fontSize: 11 } }),
				yAxis: [
					Object.assign({ type: "value", name: "kg" }, AX),
					Object.assign({ type: "value" }, AX, { axisLabel: { color: T.mut, formatter: "{value}%" }, splitLine: { show: false } }),
				],
				grid: { left: 56, right: 48, top: 30, bottom: 56 },
				series: [
					{ name: __("Cast kg"), type: "bar", data: ml.map((m) => Math.round(m.kg)), itemStyle: { color: T.blue, borderRadius: [3, 3, 0, 0] }, barMaxWidth: 34 },
					{
						name: __("Rejection %"),
						type: "line",
						yAxisIndex: 1,
						data: ml.map((m) => (m.cast ? +((m.rej / m.cast) * 100).toFixed(1) : 0)),
						lineStyle: { color: T.red },
						itemStyle: { color: T.red },
						markLine: { silent: true, symbol: "none", data: [{ yAxis: settings.rejection_limit }], lineStyle: { color: T.red, type: "dotted" }, label: { color: T.red, formatter: __("limit") + " {c}%" } },
					},
				],
			},
			ml.length
		);
		if (c7) {
			c7.off("click");
			c7.on("click", (p) => {
				frappe.route_options = { moulder: p.name, from_date: c.labels[0], to_date: c.labels[c.labels.length - 1] };
				frappe.set_route("query-report", "Moulder Production");
			});
		}

		const sv = c.stock.filter((s) => Number(s.value) > 0);
		mk(
			"c8",
			{
				tooltip: Object.assign({ trigger: "item", valueFormatter: (v) => "₹" + FCC_N(v / 100000, 2) + " lakh" }, TT),
				legend: { bottom: 0, textStyle: { color: T.mut }, itemWidth: 10, itemHeight: 10 },
				series: [
					{
						type: "pie",
						radius: ["46%", "70%"],
						center: ["50%", "42%"],
						itemStyle: { borderColor: T.card, borderWidth: 3 },
						label: { color: T.ink, formatter: "{d}%" },
						data: sv.map((s, i) => ({ name: s.warehouse.replace(/ - [^-]+$/, ""), value: Math.round(s.value), itemStyle: { color: pal[i % pal.length] } })),
					},
				],
			},
			sv.length
		);
	}

	// ------------------------------------------------------------------ automation
	render_rules(counts) {
		this.$w.find(".rules").html(
			FCC_RULES.map(([key, when, then]) => {
				const n = counts[key] || 0;
				return `<div class="rule"><div><b>${__("When")}</b> <span class="t">${FCC_E(when)}</span></div><div class="a">${FCC_E(then)}</div><div class="c${n ? "" : " z"}" title="${__("times today")}">${n}</div></div>`;
			}).join("")
		);
	}

	ev_html(a, is_new) {
		const t = moment(a.activity_time).format("HH:mm");
		return `<div class="ev${is_new ? " new" : ""}" data-dt="${FCC_E(a.reference_doctype || "")}" data-dn="${FCC_E(a.reference_name || "")}">
			<time>${FCC_E(t)}</time><div><span class="tag ${FCC_E(a.activity_type)}">${FCC_E(__(a.activity_type))}</span>${FCC_E(a.message)}</div></div>`;
	}

	render_feed(rows) {
		const $f = this.$w.find(".feed");
		if (!rows.length) {
			$f.html(`<div class="empty">${__("Nothing yet. Every automatic step the system takes will appear here as it happens.")}</div>`);
			return;
		}
		$f.html(rows.map((a) => this.ev_html(a)).join(""));
	}

	on_activity(d) {
		const dot = this.$w.find(".dot");
		dot.removeClass("pulse");
		void dot[0].offsetWidth;
		dot.addClass("pulse");
		const $f = this.$w.find(".feed");
		$f.find(".empty").remove();
		$f.prepend(this.ev_html({ activity_time: frappe.datetime.now_datetime(), activity_type: d.type, message: d.message }, true));
		$f.children().slice(60).remove();
		if (d.type === "Alert") frappe.show_alert({ message: FCC_E(d.message), indicator: "orange" }, 7);
		if (this.live) {
			clearTimeout(this.debounce);
			this.debounce = setTimeout(() => this.refresh(true), 1500);
		}
	}
}

// ------------------------------------------------------------------ station illustrations (x = centre, FY = floor line)
const FCC_ART = [
	(x, FY) => `<g transform="translate(${x - 58},0)"><rect x="4" y="${FY - 58}" width="70" height="42" rx="4" fill="#3b4652"/><path d="M10 ${FY - 58} l8 -14 l10 6 l9 -10 l12 9 l9 -7 l10 16z" fill="#7d8792"/><rect x="74" y="${FY - 46}" width="34" height="30" rx="5" fill="#4b5865"/><rect x="82" y="${FY - 41}" width="18" height="11" rx="2" fill="#9fd3ff"/><circle cx="24" cy="${FY - 12}" r="9" fill="#0f1317"/><circle cx="24" cy="${FY - 12}" r="4" fill="#6b7480"/><circle cx="92" cy="${FY - 12}" r="9" fill="#0f1317"/><circle cx="92" cy="${FY - 12}" r="4" fill="#6b7480"/></g>`,
	(x, FY) => `<g transform="translate(${x},0)"><rect x="-48" y="${FY - 96}" width="5" height="96" fill="#56616c"/><rect x="43" y="${FY - 96}" width="5" height="96" fill="#56616c"/>${[0, 1, 2].map((r) => `<rect x="-48" y="${FY - 30 - r * 32}" width="96" height="4" fill="#56616c"/>`).join("")}${[[-40, 0, "#5b6570"], [-14, 0, "#5b6570"], [12, 0, "#5b6570"], [-40, 1, "#c9a227"], [-14, 1, "#e0e3e6"], [14, 1, "#7c6bd6"], [-40, 2, "#5b6570"], [-12, 2, "#a8b1ba"], [14, 2, "#c9a227"]].map(([a, r, c]) => `<path d="M${a} ${FY - 30 - r * 32} l3 -16 h18 l3 16z" fill="${c}"/>`).join("")}</g>`,
	(x, FY) => `<g transform="translate(${x},0)"><defs><radialGradient id="fcc-glow"><stop offset="0" stop-color="#fff3c4"/><stop offset=".45" stop-color="#ffb347"/><stop offset="1" stop-color="#ff5a1f"/></radialGradient></defs><rect x="-40" y="${FY - 96}" width="80" height="96" rx="8" fill="#39434e"/><rect x="-32" y="${FY - 86}" width="64" height="76" rx="6" fill="#262d35"/>${[0, 1, 2, 3, 4, 5].map((i) => `<rect x="-32" y="${FY - 80 + i * 12}" width="64" height="5" rx="2" fill="#b4592a" opacity=".85"/>`).join("")}<ellipse cx="0" cy="${FY - 96}" rx="36" ry="9" fill="url(#fcc-glow)"/><rect x="-6" y="${FY - 122}" width="12" height="22" fill="#56616c"/><rect x="-22" y="${FY - 126}" width="44" height="7" rx="3" fill="#6b7480"/></g>`,
	(x, FY) => `<g transform="translate(${x},0)"><path d="M-44 ${FY} l12 -26 h64 l12 26z" fill="#c8a974"/><rect x="-32" y="${FY - 96}" width="64" height="62" rx="10" fill="#45505c"/><circle cx="0" cy="${FY - 65}" r="22" fill="#2a3139"/><path d="M0 ${FY - 65} l18 -9 M0 ${FY - 65} l-18 9 M0 ${FY - 65} l9 18" stroke="#9aa4ae" stroke-width="4" stroke-linecap="round"/><rect x="-6" y="${FY - 34}" width="12" height="10" fill="#56616c"/></g>`,
	(x, FY) => `<g transform="translate(${x},0)"><rect x="-44" y="${FY - 110}" width="8" height="110" fill="#56616c"/><rect x="36" y="${FY - 110}" width="8" height="110" fill="#56616c"/><rect x="-44" y="${FY - 114}" width="88" height="12" rx="3" fill="#6b7480"/><rect x="-10" y="${FY - 102}" width="20" height="28" fill="#4b5865"/><rect x="-30" y="${FY - 74}" width="60" height="10" rx="2" fill="#8a95a1"/><rect x="-30" y="${FY - 40}" width="60" height="24" rx="2" fill="#a0805a"/><rect x="-30" y="${FY - 46}" width="60" height="6" fill="#7a5f40"/></g>`,
	(x, FY) => `<g transform="translate(${x},0)"><path d="M-40 ${FY - 92} h34 l-4 30 h-26z" fill="#4b5865"/><ellipse cx="-23" cy="${FY - 92}" rx="17" ry="5" fill="url(#fcc-glow)"/><path d="M-8 ${FY - 80} q20 2 22 40" stroke="#ff8a3d" stroke-width="5" fill="none"/><rect x="-6" y="${FY - 38}" width="52" height="22" rx="2" fill="#a0805a"/><rect x="-6" y="${FY - 44}" width="52" height="6" fill="#7a5f40"/><circle cx="14" cy="${FY - 44}" r="4" fill="#ffb347"/><path d="M-23 ${FY - 97} v-22 h50" stroke="#6b7480" stroke-width="3" fill="none"/></g>`,
	(x, FY) => `<g transform="translate(${x},0)"><rect x="-46" y="${FY - 46}" width="92" height="10" rx="2" fill="#6b7480"/>${[-36, -22, -8, 6, 20, 34].map((a) => `<rect x="${a}" y="${FY - 46}" width="3" height="10" fill="#2a3139"/>`).join("")}<rect x="-26" y="${FY - 66}" width="52" height="16" rx="3" fill="#5d6873"/><rect x="-40" y="${FY - 36}" width="6" height="36" fill="#56616c"/><rect x="34" y="${FY - 36}" width="6" height="36" fill="#56616c"/>${[0, 1, 2, 3, 4, 5, 6, 7].map((i) => `<circle cx="${-30 + i * 8}" cy="${FY - 24 + (i % 3) * 6}" r="2" fill="#c8a974"/>`).join("")}</g>`,
	(x, FY) => `<g transform="translate(${x},0)"><rect x="-42" y="${FY - 104}" width="84" height="104" rx="6" fill="#3d4853"/><rect x="-32" y="${FY - 92}" width="64" height="70" rx="4" fill="#222930"/><path d="M0 ${FY - 92} v18" stroke="#9aa4ae" stroke-width="2"/><rect x="-12" y="${FY - 74}" width="24" height="28" rx="3" fill="#6b7480"/>${[0, 1, 2, 3, 4, 5].map((i) => `<circle cx="${-24 + i * 10}" cy="${FY - 34 + (i % 2) * 4}" r="1.8" fill="#cfd5db"/>`).join("")}<rect x="-42" y="${FY - 112}" width="84" height="10" rx="3" fill="#56616c"/></g>`,
	(x, FY) => `<g transform="translate(${x},0)"><rect x="-44" y="${FY - 46}" width="88" height="8" rx="2" fill="#6b7480"/><rect x="-38" y="${FY - 38}" width="6" height="38" fill="#56616c"/><rect x="32" y="${FY - 38}" width="6" height="38" fill="#56616c"/><rect x="-30" y="${FY - 60}" width="40" height="14" rx="2" fill="#5d6873"/>${[0, 1, 2].map((i) => `<path d="M${-28 + i * 13} ${FY - 60} v14" stroke="#3d4650" stroke-width="2"/>`).join("")}<circle cx="22" cy="${FY - 84}" r="15" fill="none" stroke="#cfd5db" stroke-width="4"/><circle cx="22" cy="${FY - 84}" r="11" fill="#9fd3ff" opacity=".25"/><path d="M12 ${FY - 73} l-12 16" stroke="#cfd5db" stroke-width="5" stroke-linecap="round"/></g>`,
	(x, FY) => `<g transform="translate(${x},0)"><rect x="-44" y="${FY - 46}" width="88" height="8" rx="2" fill="#6b7480"/><rect x="-38" y="${FY - 38}" width="6" height="38" fill="#56616c"/><rect x="32" y="${FY - 38}" width="6" height="38" fill="#56616c"/><rect x="-34" y="${FY - 58}" width="44" height="12" rx="2" fill="#5d6873"/><circle cx="22" cy="${FY - 68}" r="14" fill="#8a95a1"/><circle cx="22" cy="${FY - 68}" r="5" fill="#3d4650"/><rect x="26" y="${FY - 96}" width="10" height="26" rx="3" fill="#4b5865" transform="rotate(25 31 ${FY - 83})"/>${[[8, -60, -6, -74], [10, -58, -8, -64], [12, -56, 0, -80], [6, -60, -12, -70]].map(([a, b, c, d]) => `<path d="M${a} ${FY + b} L${c} ${FY + d}" stroke="#ffc45c" stroke-width="2" stroke-linecap="round"/>`).join("")}</g>`,
	(x, FY) => `<g transform="translate(${x},0)"><rect x="-46" y="${FY - 10}" width="92" height="10" fill="#7a5f40"/>${[0, 1, 2].map((r) => [0, 1].map((c) => `<g transform="translate(${-23 + c * 46},${FY - 22 - r * 22})"><rect x="-21" y="-6" width="42" height="16" rx="2" fill="#2f363e"/><rect x="-21" y="-8" width="42" height="6" rx="2" fill="#4b5865"/><path d="M-15 -5 h30 M-15 -2 h30" stroke="#6b7480" stroke-width="1"/></g>`).join("")).join("")}</g>`,
	(x, FY) => `<g transform="translate(${x - 60},0)"><rect x="4" y="${FY - 50}" width="74" height="10" rx="2" fill="#3b4652"/>${[0, 1, 2].map((i) => `<rect x="${8 + i * 23}" y="${FY - 64}" width="20" height="14" rx="2" fill="#2f363e" stroke="#6b7480"/>`).join("")}<rect x="4" y="${FY - 40}" width="74" height="24" rx="3" fill="#3b4652"/><rect x="78" y="${FY - 50}" width="34" height="34" rx="5" fill="#ff6a2b"/><rect x="86" y="${FY - 45}" width="18" height="11" rx="2" fill="#9fd3ff"/><circle cx="24" cy="${FY - 12}" r="9" fill="#0f1317"/><circle cx="24" cy="${FY - 12}" r="4" fill="#6b7480"/><circle cx="96" cy="${FY - 12}" r="9" fill="#0f1317"/><circle cx="96" cy="${FY - 12}" r="4" fill="#6b7480"/></g>`,
];
