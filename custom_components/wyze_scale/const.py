"""Constants for the Wyze Scale (local BLE) integration."""

DOMAIN = "wyze_scale"

# GATT characteristics
NOTIFY_UUID = "7365642e-6a69-7561-6e2e-424653563231"
WRITE_UUID = "7265632e-6a69-7561-6e2e-424653563231"
# Service UUID the scale advertises (also used by the bluetooth matcher in manifest.json)
ADV_SERVICE_UUID = "636f6d2e-6a69-7561-6e2e-424653563231"

CONF_DEVICE_KEY = "device_key"          # base64 XXTEA key exported from the Wyze app
CONF_POLL_MINUTES = "poll_minutes"
CONF_TOLERANCE = "tolerance_kg"
CONF_MIN_COUNT = "min_count"
CONF_MIN_SPAN_DAYS = "min_span_days"
CONF_LANGUAGE = "language"

DEFAULT_POLL_MINUTES = 60               # one short read-only connection per hour while the scale is in range
DEFAULT_TOLERANCE_KG = 3.0
DEFAULT_MIN_COUNT = 5                   # weigh-ins needed before a track becomes a member
DEFAULT_MIN_SPAN_DAYS = 3               # ... spread over at least this many days

GUEST_ID = "guest"
EVENT_MEASUREMENT = f"{DOMAIN}_measurement"
ISSUE_NEW_MEMBERS = "new_members"

# Entity name labels (names are built here so members' names can change without a reload)
LABELS = {
    "zh": {"weight": "体重", "body_fat": "体脂率", "muscle": "肌肉量", "impedance": "阻抗",
           "last_weigh_in": "上次称重", "weigh_ins": "称重次数", "guest": "访客", "member": "成员{n}"},
    "en": {"weight": "weight", "body_fat": "body fat", "muscle": "muscle mass", "impedance": "impedance",
           "last_weigh_in": "last weigh-in", "weigh_ins": "weigh-ins", "guest": "Guest", "member": "Member {n}"},
}
