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
   **Discovered**. Select **Add**.

If the box is not discovered, select **Add integration → Solsidus** and enter
its address (for example `192.168.0.124` or `energy-blackbox.local`).

The box must have finished setup first.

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

### Energy dashboard

Under **Settings → Dashboards → Energy** use:

- Grid consumption: **Grid import**; return to grid: **Grid export**
- Solar production: **Solar energy**
- Battery: **Battery charged** (energy going in) and **Battery discharged**
  (energy coming out)

## Load on the box

Home Assistant reads the box once a minute: one status read and the newest
telemetry minute. Firmware details are read every 30 minutes.
