app_name = "edcons_foundry"
app_title = "EDCONS Foundry"
app_publisher = "EDCONS (MKS) Castings"
app_description = (
	"Lean foundry flow for ERPNext: order and pattern, plan, sand, moulding, heat with QC and pouring, "
	"casting lots through finishing and final testing, labour pay, dispatch, billing and profit"
)
app_license = "mit"
required_apps = ["erpnext"]

add_to_apps_screen = [
	{
		"name": "edcons_foundry",
		"logo": "/assets/edcons_foundry/images/foundry.svg",
		"title": "EDCONS Foundry",
		"route": "/app/foundry",
	}
]

app_include_css = "foundry.bundle.css"

# buttons the foundry adds to standard forms
doctype_js = {
	"Sales Order": "public/js/sales_order.js",
	"Production Plan": "public/js/production_plan.js",
	"Work Order": "public/js/work_order.js",
	"Delivery Note": "public/js/delivery_note.js",
}

# custom fields on standard doctypes (Item, Sales Order, Work Order, Stock Entry, Delivery Note, Sales Invoice ...)
fixtures = [
	{"dt": "Custom Field", "filters": [["module", "=", "Foundry Masters"]]},
]

after_install = "edcons_foundry.install.after_install"
after_migrate = "edcons_foundry.install.after_migrate"

jinja = {
	"methods": ["edcons_foundry.utils.labels.qr_data_uri"],
}

doc_events = {
	"Item": {
		# fill a missing HSN code before India Compliance checks it ("HSN/SAC Code is required")
		"before_validate": "edcons_foundry.utils.gst.item_before_validate",
		# a casting gets its one-line BOM (liquid metal per piece) in the background; it is hidden on
		# every screen (ERPNext's Production Plan and Work Order need one, the client never sees it)
		"on_update": "edcons_foundry.events.item.on_update",
	},
	"Purchase Receipt": {
		"before_validate": "edcons_foundry.events.purchase_receipt.before_validate",
		"on_submit": "edcons_foundry.events.purchase_receipt.on_submit",
	},
	"Material Request": {
		"after_insert": "edcons_foundry.events.material_request.after_insert",
	},
	"Sales Order": {
		"on_submit": "edcons_foundry.events.sales_order.on_submit",
		"on_cancel": "edcons_foundry.events.sales_order.on_cancel",
	},
	"Production Plan": {
		"validate": "edcons_foundry.events.production_plan.validate",
		"on_submit": "edcons_foundry.events.production_plan.on_submit",
	},
	"Work Order": {
		"before_validate": "edcons_foundry.events.work_order.before_validate",
	},
	"Delivery Note": {
		"before_validate": "edcons_foundry.events.delivery_note.before_validate",
		"on_submit": "edcons_foundry.events.delivery_note.on_submit",
		"on_cancel": "edcons_foundry.events.delivery_note.on_cancel",
	},
	"Sales Invoice": {
		"before_validate": "edcons_foundry.events.sales_invoice.before_validate",
		"on_submit": "edcons_foundry.events.sales_invoice.on_submit",
		"on_cancel": "edcons_foundry.events.sales_invoice.on_cancel",
	},
	# a labour payment cancelled or deleted frees its shop-floor lines again
	"Purchase Invoice": {
		"on_cancel": "edcons_foundry.events.labour.free_lines",
		"on_trash": "edcons_foundry.events.labour.free_lines",
	},
	"Additional Salary": {
		"on_cancel": "edcons_foundry.events.labour.free_lines",
		"on_trash": "edcons_foundry.events.labour.free_lines",
	},
}

scheduler_events = {
	"daily": [
		"edcons_foundry.tasks.close_finished_heats",
	],
	"weekly": [
		"edcons_foundry.tasks.rejection_alerts",
	],
	"cron": {
		"0 22 * * *": ["edcons_foundry.tasks.send_daily_summary"],
	},
}
