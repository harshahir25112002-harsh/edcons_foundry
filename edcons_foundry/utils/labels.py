"""QR codes for bin tags and packing labels (used from print formats as qr_data_uri(text))."""

import base64
import io

import frappe


def qr_data_uri(text, scale=4):
	"""PNG QR code as a data: URI, so it prints without any file or internet access."""
	if not text:
		return ""
	try:
		import pyqrcode

		buf = io.BytesIO()
		pyqrcode.create(str(text), error="M").png(buf, scale=int(scale or 4), quiet_zone=2)
		return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
	except Exception:
		frappe.log_error(title="Foundry QR code")
		return ""
