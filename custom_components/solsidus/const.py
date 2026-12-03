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

# Controller states reported by firmware (components/controller/runtime.c).
CONTROLLER_STATES = ["automatic", "fallback", "blocked", "read_only", "disabled"]
