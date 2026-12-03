# Solsidus for Home Assistant

See your Solsidus box in Home Assistant: battery, solar, home and grid power,
the charge target the box chose for tonight, the solar forecast and the
firmware version.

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
| Inverter, Inverter fault, Inverter alarm | Connection and problem flags |
| Forecast up to date, Cloud | Diagnostics |
| Firmware | Running and offered version. The box installs updates itself. |

Live values come from the box's one-minute record. If the box has no fresh
reading, the entity shows as unavailable instead of an old number.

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

Home Assistant reads the box once a minute: one status read and the newest
telemetry minute. Firmware details are read every 30 minutes. It signs in only
when the box asks for a session, so it does not sign in on every read.

## Releases

Maintainers release from **Actions → Release → Run workflow** with a version
such as `0.1.0`. The workflow runs the checks and tests, creates the tag
`v0.1.0` and publishes `solsidus.zip`, which HACS installs.

## License

Apache License 2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE).
