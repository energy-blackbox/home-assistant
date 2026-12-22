# Solsidus for Home Assistant

See your Solsidus box in Home Assistant: battery, solar, home and grid power,
the charge target the box chose for tonight, the solar forecast and the
firmware version. From box firmware 1.12.2 also grid voltage, inverter state,
fault and warning codes, temperatures, the inverter settings the box sees,
battery packs and each solar input.

The integration talks only to the box on your home network. It needs no
Solsidus account and no internet connection, and it is **read-only**: Home
Assistant can watch the box but cannot change its settings or the inverter.

## Install

1. In Home Assistant open **HACS → ⋮ → Custom repositories**.
2. Add `https://github.com/energy-blackbox/home-assistant` with type
   **Integration**.
3. Find **Solsidus** in HACS, download it, and restart Home Assistant.
4. Open **Settings → Devices & services**. Your box appears under
   **Discovered**. Select **Add** and enter the box password.

The box must have finished setup first.

### Box password

From box firmware 1.9.0 the box asks for its password before it shows
anything, also to Home Assistant. Enter the password you set on the box's own
page when you add the box. Home Assistant keeps it with the integration's
settings, signs in to the box and stays signed in; when the box ends the
session, it signs in again on its own.

- **Wrong password, or you changed it on the box:** Home Assistant stops
  reading the box and shows **Reconfigure** under **Settings → Devices &
  services**. Enter the current password there.
- **The box has no password yet:** open `http://<box address>` in a browser,
  set a password on the box's page, then enter it in Home Assistant.
- **Too many wrong attempts:** the box refuses sign-in for a minute. Home
  Assistant waits that minute before it tries again.
- **Firmware older than 1.9.0:** the box answers without a password. You can
  leave the password empty; enter it anyway if the box has one, so Home
  Assistant keeps working after the box updates to 1.9.0.

Use version 0.2.0 or later of this integration with box firmware 1.9.0.
Version 0.1.0 cannot sign in and stops reading a box on 1.9.0.

### Not discovered? Add it by address

Discovery uses mDNS, which some networks block: Home Assistant in Docker
without host networking, the box on a separate guest or IoT network, or some
mesh routers.

1. Find the box's IP address in your router's list of connected devices. Its
   name starts with `energy-blackbox` (for example `energy-blackbox` or
   `energy-blackbox-35B8`). Check it by opening `http://<that address>` in a
   browser: the box's own page should appear.
2. In Home Assistant select **Settings → Devices & services → Add integration →
   Solsidus** and enter the address.
3. Give the box a fixed IP address in your router (DHCP reservation), so Home
   Assistant still finds it after a router restart.

Home Assistant must be able to reach the box on port 80.

## What you get

| Entity | Notes |
|---|---|
| Battery | State of charge, % |
| Solar power, Home power | W |
| Grid power | W, positive while importing from the grid |
| Battery power | W, positive while charging |
| Solar energy, Home energy, Grid import, Grid export, Battery charged, Battery discharged | Lifetime counters in kWh, ready for the Energy dashboard |
| Active charge target | The target the inverter is running now, % |
| Planned charge target | The target of the box's latest decision, with its explanation |
| Control | Automatic, Fallback, Waiting, Read-only or Off |
| Next decision | When the box decides next |
| Solar forecast | Forecast PV energy for the date in the `date` attribute |
| Projected saving | The box's projected saving for the date in the `date` attribute, with range and confidence. A projection, not a measured saving. |
| Inverter | Whether the box reaches the inverter |
| Battery fault, Battery alarm | The battery's (BMS) fault and alarm flags. Called Inverter fault and Inverter alarm before 0.3.0; existing entity IDs stay. |
| Forecast up to date, Cloud | Diagnostics |
| Firmware | Running and offered version. The box installs updates itself. |

Live values come from the box's one-minute record. If the box has no fresh
reading, the entity shows as unavailable instead of an old number.

### Inverter details (box firmware 1.12.2)

Integration version 0.3.0 reads what the box last read from the inverter. An
entity appears once the box reports its value, so you see only what your
inverter gives: a single-phase inverter has no L2 and L3, and a box on older
firmware shows none of these.

| Entity | Notes | Needs |
|---|---|---|
| Grid voltage L1, L2, L3 | V per phase; a single-phase inverter has only L1 | 1.12.2 |
| Grid frequency | Hz | 1.12.2 |
| Grid | On while the inverter sees the grid: any phase above 100 V. Off when every phase is at or below 100 V, for example in a power cut while the house runs on the battery. One lost phase with the others normal still shows on; check the voltages for that. | 1.12.2 |
| Inverter temperature | °C | 1.12.2 |
| DC transformer temperature | °C, diagnostic | 1.12.2 and an updated inverter profile |
| Inverter state | Standby, Self-check, Normal, Alarm or Fault; the raw value in the `code` attribute. Deye only. | 1.12.2 |
| Inverter faults, Inverter warnings | On while the inverter reports an active fault or warning. The codes (for example `F13`, `W02`) are in the `codes` attribute and the raw words in `words`; the inverter manual names them. Other brands give only the words. | 1.12.2 |
| Work mode | Selling first, Zero export to load or Zero export to CT. Diagnostic. | 1.12.2 and an updated inverter profile |
| Zero export, Solar sell, Max sell power | The inverter settings, read-only. Diagnostic. | 1.12.2 and an updated inverter profile |
| Time of use | The time-of-use setting (for example `Week` or `Disabled`); the six program rows (start, target %, grid charge) in the `program` attribute. Diagnostic. | 1.12.2; the rows from a regular read need an updated inverter profile |
| Program 2 charge source | Disabled, Grid, Generator or Both. Diagnostic. | 1.12.2 |
| Battery health | State of health as the battery reports it, % | 1.12.2 |
| Pack *n* health, Pack *n* cell spread | Per battery pack: health, % and the difference between its highest and lowest cell, mV | 1.12.2 |
| Pack *n* charge, cycles, lowest cell, highest cell, temperature, voltage, current | Per battery pack, disabled by default; enable them under the entity's settings | 1.12.2 |
| PV*n* power, PV*n* voltage, PV*n* current | Each solar input (MPPT); current is disabled by default | 1.5.0 |

The updated inverter profiles that read the work mode, sell settings, DC
transformer temperature and the program rows are for Deye three-phase
inverters and roll out to boxes after 1.12.2. Until a box has one, those
entities do not appear.

Grid, temperatures, state and settings are read by the box every 30 seconds
to 5 minutes and show as unavailable when the box's copy is older than 5 to 15
minutes (for example while the inverter is offline). The battery packs are
read about once a day, so the pack values are a daily snapshot, not a live
reading; the `observed_at` attribute says when. Fault, warning and state
names are for Deye inverters; other brands show the raw values.

**See when someone changes the inverter settings.** This automation sends a
notification with the old and new value when the work mode, Zero export, Max
sell power or the Time of use program changes; paste it under **Settings →
Automations & scenes → Create automation → ⋮ → Edit in YAML**.

```yaml
alias: Inverter settings changed
triggers:
  - trigger: state
    id: setting
    entity_id:
      - sensor.solsidus_work_mode
      - binary_sensor.solsidus_zero_export
      - sensor.solsidus_max_sell_power
      - sensor.solsidus_time_of_use
    not_from: [unavailable, unknown]
    not_to: [unavailable, unknown]
  - trigger: state
    id: program
    entity_id: sensor.solsidus_time_of_use
    attribute: program
conditions:
  - condition: template
    value_template: >-
      {{ trigger.from_state is not none and trigger.to_state is not none
         and trigger.from_state.state not in ['unavailable', 'unknown']
         and trigger.to_state.state not in ['unavailable', 'unknown'] }}
actions:
  - action: notify.notify
    data:
      title: Inverter setting changed
      message: >-
        {{ trigger.to_state.name }}:
        {% if trigger.id == 'program' %}{{ trigger.from_state.attributes.program }}
        → {{ trigger.to_state.attributes.program }}
        {% else %}{{ trigger.from_state.state }} → {{ trigger.to_state.state }}{% endif %}
```

It needs the updated Deye three-phase inverter profiles that roll out after
firmware 1.12.2. Changes from or to unavailable are ignored, so a restart or
an offline inverter sends nothing.

If an energy counter briefly reads lower (for example 0 during an inverter
hiccup), the last value is kept until it recovers, so the Energy dashboard does
not count your lifetime total twice. A drop that lasts more than 10 minutes,
such as a replaced inverter, is accepted.

### Energy dashboard

Under **Settings → Dashboards → Energy** use:

- Grid consumption: **Grid import**; return to grid: **Grid export**
- Solar production: **Solar energy**
- Battery: **Battery charged** (energy going in) and **Battery discharged**
  (energy coming out)

## Load on the box

Home Assistant reads the box once a minute: one status read, the newest
telemetry minute and, from firmware 1.12.2, the inverter details and solar
inputs. The box answers all of them from its memory and never asks the
inverter for them, so Home Assistant adds no traffic to the inverter's logger.
Firmware details are read every 30 minutes. A box on firmware without the
inverter details is asked again only after its firmware changes or after 30
minutes. Home Assistant signs in only when the box asks for a session, so it
does not sign in on every read.

## Read the box locally

The same read-only endpoints are open to your own scripts on your home
network. They only read; nothing here changes the box or the inverter.

| Endpoint | What it gives | Firmware |
|---|---|---|
| `GET /api/inverter/live` | What the box last read from the inverter: `grid`, `temperatures`, `status` (run state, fault and warning codes), `settings`, `tou_program` and `battery` (packs) | 1.12.2 |
| `GET /api/pv/live` | The newest power, voltage and current of each solar input (`mppt`) | 1.5.0 |
| `GET /api/telemetry?from=<unix>&to=<unix>&res=1m` | The box's record, one point per minute (`res=1h` for hours): power, battery level, lifetime energy counters | all |
| `GET /api/status` | Box, inverter, controller, forecast and cloud state | all |

Sign in once with the box password and keep the session cookie, the way the
integration does:

```sh
BOX="http://<box address>"

# Sign in: the box answers {"state":"authenticated"} and sets the cookie ebb_session.
curl -s -c box.cookies -H 'Content-Type: application/json' \
  -d '{"password":"<box password>"}' "$BOX/api/auth/login"

# Read with the cookie.
curl -s -b box.cookies "$BOX/api/inverter/live"
curl -s -b box.cookies "$BOX/api/pv/live"
curl -s -b box.cookies "$BOX/api/telemetry?from=$(( $(date +%s) - 3600 ))&to=$(date +%s)&res=1m"
curl -s -b box.cookies "$BOX/api/status"
```

- **Values can be null.** A value the inverter does not report, or the box has
  not read since it started, is `null`. Each section of `/api/inverter/live`
  has `observed_at_epoch_s` and `age_s`, so you can tell how old it is; values
  stay after the inverter goes offline.
- **Reuse the session.** The box keeps four sessions; a fifth sign-in ends the
  oldest, which may be Home Assistant's. Sign in again only when a read
  answers `401`.
- **Wrong password five times in a minute** locks sign-in for a minute
  (`429` with `Retry-After`).
- **`404`** means the box firmware is older than the endpoint. `/api/pv/live`
  answers `503` until the box has read the solar inputs once after a start.
- Firmware older than 1.9.0 answers without signing in.

## Releases

Maintainers release from **Actions → Release → Run workflow** on `main` with
a version such as `0.1.0`; the workflow writes it into `manifest.json`. The workflow runs the checks and tests, creates the tag
`v0.1.0` and publishes `solsidus.zip`, which HACS installs.

## License

Apache License 2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE).
