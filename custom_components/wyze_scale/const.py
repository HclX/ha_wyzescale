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
CONF_SYNC_TIMES = "sync_times"          # comma separated HH:MM, local time
CONF_MAX_SWING = "max_swing_kg"          # drop single-point spikes larger than this from derived data (0 = off)

DEFAULT_POLL_MINUTES = 60               # (v0.1/v0.2 option, no longer used)
DEFAULT_SYNC_TIMES = "03:00"            # one read-only sync per day keeps the scale battery happy
RETRY_MINUTES = 15                      # a missed scheduled sync is retried this often ...
RETRY_WINDOW_HOURS = 6                  # ... for this long (also on any advertisement in that window)
DEFAULT_TOLERANCE_KG = 3.0
DEFAULT_MIN_COUNT = 5                   # weigh-ins needed before a track becomes a member
DEFAULT_MIN_SPAN_DAYS = 3               # ... spread over at least this many days
DEFAULT_MAX_SWING_KG = 3.0              # a weigh-in >this kg from BOTH time-neighbours (same direction) is a glitch

GUEST_ID = "guest"
EVENT_MEASUREMENT = f"{DOMAIN}_measurement"
ISSUE_NEW_MEMBERS = "new_members"
SERVICE_IMPORT = "import_records"

# Entity name labels (names are built here so members' names can change without a reload)
LABELS = {
    "zh": {"weight": "体重", "body_fat": "体脂率", "muscle": "肌肉量", "impedance": "阻抗",
           "last_weigh_in": "上次称重", "weigh_ins": "称重次数", "guest": "访客", "member": "成员{n}"},
    "en": {"weight": "weight", "body_fat": "body fat", "muscle": "muscle mass", "impedance": "impedance",
           "last_weigh_in": "last weigh-in", "weigh_ins": "weigh-ins", "guest": "Guest", "member": "Member {n}"},
}
