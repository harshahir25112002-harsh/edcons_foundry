app_name = "edcons_foundry"
app_title = "EDCONS Foundry"
app_publisher = "EDCONS (MKS) Castings"
app_description = "Foundry management for ERPNext: melting, moulding, finishing, quality, maintenance and command centre"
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

# Custom fields on standard doctypes (Item, Customer, Stock Entry, Delivery Note Item, Asset)
fixtures = [
	{"dt": "Custom Field", "filters": [["module", "=", "Foundry Masters"]]},
]

after_install = "edcons_foundry.install.after_install"
after_migrate = "edcons_foundry.install.after_migrate"

doc_events = {
	"Item": {
		# fill a missing HSN code before India Compliance checks it ("HSN/SAC Code is required")
		"before_validate": "edcons_foundry.utils.gst.item_before_validate",
	},
	"Delivery Note": {
		"on_submit": "edcons_foundry.events.delivery_note.on_submit",
		"on_cancel": "edcons_foundry.events.delivery_note.on_cancel",
	},
	"Purchase Receipt": {
		"on_submit": "edcons_foundry.events.purchase_receipt.on_submit",
	},
	"Material Request": {
		"after_insert": "edcons_foundry.events.material_request.after_insert",
	},
}

scheduler_events = {
	"daily": [
		"edcons_foundry.tasks.create_pm_jobs",
		"edcons_foundry.tasks.mark_overdue_pm_jobs",
		"edcons_foundry.tasks.calibration_reminders",
	],
	"weekly": [
		"edcons_foundry.tasks.moulder_rejection_alerts",
	],
	"cron": {
		"0 22 * * *": ["edcons_foundry.tasks.send_daily_summary"],
	},
}
