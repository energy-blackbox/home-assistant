"""Constants for the Solsidus integration."""

from datetime import timedelta

DOMAIN = "solsidus"

# Config entry key for the box session cookie value (a secret, like the
# password). Kept so a Home Assistant restart reuses the session instead of
# signing in again: the box keeps only four sessions (ADR-0181).
CONF_SESSION = "session"
MANUFACTURER = "Solsidus"

# One coordinator refresh reads /api/status (in-memory on the box) and the
# last few minutes of /api/telemetry. The box records one telemetry point per
# minute, so polling faster gains nothing and only adds load (ADR-0072 §5).
SCAN_INTERVAL = timedelta(seconds=60)

# /api/firmware changes rarely; read it on every Nth refresh only.
FIRMWARE_EVERY_N_REFRESHES = 30

# Telemetry window requested per refresh. Wide enough to tolerate a few
# minutes of clock skew between Home Assistant and the box.
TELEMETRY_WINDOW_S = 600

# A telemetry point older than this is shown as unavailable, not as a value.
TELEMETRY_MAX_AGE_S = 300

REQUEST_TIMEOUT_S = 15

# A lifetime energy counter that drops is held at its last value; the drop is
# accepted only after it has lasted this long (a real reset or replacement).
COUNTER_DROP_HOLD_S = 600

# Firmware 1.12.2 serves GET /api/inverter/live and 1.5.0 GET /api/pv/live.
# Older firmware answers 404: the endpoint is then not read again until the
# box reports another firmware version or this long has passed.
UNSUPPORTED_RECHECK_S = 1800

# A section of /api/inverter/live older than this is shown as unavailable.
# The box polls the grid every 30 s, faults, settings and temperatures every
# 60-300 s, and reads the battery packs about once a day.
LIVE_MAX_AGE_S = {
    "grid": 300,
    "temperatures": 900,
    "status": 900,
    "settings": 900,
    "tou_program": 900,
    "battery": 2 * 86400,
}

# A /api/pv/live sample older than this is shown as unavailable.
PV_LIVE_MAX_AGE_S = 300

# The grid is on when any phase the inverter reports is above this voltage.
GRID_ON_MIN_V = 100.0

# Controller states reported by firmware (components/controller/runtime.c).
CONTROLLER_STATES = ["automatic", "fallback", "blocked", "read_only", "disabled"]
