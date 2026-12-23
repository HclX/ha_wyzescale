"""Constants for the Wyze Scale (local BLE) integration."""

DOMAIN = "wyze_scale"

# GATT characteristics (see main.py in the repository root)
NOTIFY_UUID = "7365642e-6a69-7561-6e2e-424653563231"
WRITE_UUID = "7265632e-6a69-7561-6e2e-424653563231"
# Service UUID the scale advertises (used by the bluetooth matcher in manifest.json)
ADV_SERVICE_UUID = "636f6d2e-6a69-7561-6e2e-424653563231"

CONF_DEVICE_KEY = "device_key"          # base64 XXTEA key exported from the Wyze app
CONF_PROFILES = "profiles"
CONF_POLL_MINUTES = "poll_minutes"
CONF_TOLERANCE = "tolerance_kg"

DEFAULT_POLL_MINUTES = 60               # one short read-only connection per hour while the scale is in range
DEFAULT_TOLERANCE_KG = 3.0

GUEST_ID = "guest"
EVENT_MEASUREMENT = f"{DOMAIN}_measurement"
