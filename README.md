# Klimosz Cloud for Home Assistant

Unofficial [Home Assistant](https://www.home-assistant.io/) integration for Klimosz pellet
boilers with the **RT16-Pelet** controller, connected to the **i-Klimosz** cloud
(`i-klimosz.pl`). It reads the boiler status and lets you control a small set of verified
parameters from Home Assistant.

> [!WARNING]
> **Unofficial and unsupported.** This project is not affiliated with, endorsed by or
> supported by Klimosz or the manufacturer of the controller and the i-Klimosz cloud.
> All product names are the property of their owners.
>
> **Use at your own risk.** This integration can switch a heating appliance and change its
> settings. It talks to an undocumented web interface that the manufacturer can change at
> any time, which may break the integration without warning. Keep the boiler's own safety
> devices and settings in place and do not rely on Home Assistant for safety.
>
> Tested only with **RT16-Pelet V1.14** and the **BLRC1** gateway, one boiler per account.

## Features

- Boiler, circuit 1, DHW, outside, return, feeder and flue temperatures
- Burner state (off, starting, stabilizing, burning, support, economy, extinguishing),
  operating mode, fan output, feeder timing
- Season fuel counter (kg), burner work time, heater work time and on/off cycles,
  with long-term statistics for daily charts
- Alarm sensor with the alarm names as an attribute, controller connection sensor
- Controls: burner on/off, heating mode (SUMMER … AUTO), circuit 1 setpoint,
  DHW setpoint, weather curve and shift for circuit 1
- Optional outside temperature offset (applied in Home Assistant only)
- English and Slovak translations

Circuit 2 and room thermostats (TP1/TP2) are not supported: their write commands have not
been verified.

## Safety by design

Controlling a boiler deserves more care than a light bulb:

- **Only verified commands.** Every write uses exactly the command captured from the
  official i-Klimosz website. No command is guessed.
- **Range checks.** Values outside the controller's allowed range are rejected before
  anything is sent.
- **Read-back confirmation.** After a command the integration polls the controller until it
  reports the new value (up to 35 s). The state in Home Assistant never changes
  optimistically; if the change cannot be confirmed you get an error and should check the
  boiler before retrying.
- **One command at a time,** sent once and never retried automatically.
- **Credentials stay private.** They are sent only to the i-Klimosz hosts over HTTPS and
  never written to the log.

## Installation

### HACS (recommended)

1. In HACS open the menu (⋮) → **Custom repositories**.
2. Add `https://github.com/Orimslav/ha-klimosz-cloud` with type **Integration**.
3. Install **Klimosz Cloud** and restart Home Assistant.

### Manual

Copy `custom_components/klimosz_cloud` into `/config/custom_components/` and restart
Home Assistant.

## Configuration

**Settings → Devices & services → Add integration → Klimosz Cloud**, then sign in with your
i-Klimosz account (the same one you use on the website). The account should have one boiler.

Options (**Configure** on the integration):

| Option | Default | Meaning |
|---|---|---|
| Update interval | 30 s | How often the cloud is read |
| Outside temperature offset | 0 | Added to the outside sensor in Home Assistant only; the boiler keeps its own value |

## Entities

Entity IDs below are the defaults for a device named *Klimosz*. If you assign the device to
an area during setup, Home Assistant may add the area as a prefix
(for example `sensor.kitchen_klimosz_boiler_temperature`).

| Entity | Description |
|---|---|
| `switch.klimosz_burner_enabled` | Burner enabled (on/off) |
| `select.klimosz_heating_mode_winter_summer` | Heating mode: SUMMER, AUTUMN, WINTER, WINTER DHW prio., WINTER DHW prio. timed, AUTO |
| `number.klimosz_temp_setpoint_circuit_1` | Circuit 1 setpoint, 20–95 °C |
| `number.klimosz_dhw_temp_setpoint` | DHW setpoint, 0–80 °C |
| `number.klimosz_weather_curve_number_circuit_1` | Weather curve 0–13 (0 = weather control off, otherwise the curve number shown on the website) |
| `number.klimosz_shift_circuit_1` | Circuit 1 shift ("T room" on the website), 10–30 °C |
| `sensor.klimosz_boiler_temperature` | Boiler temperature |
| `sensor.klimosz_boiler_target_temperature` | Boiler target temperature |
| `sensor.klimosz_co1_temperature` | Circuit 1 temperature |
| `sensor.klimosz_dhw_temperature` | DHW temperature |
| `sensor.klimosz_outside_temperature` | Outside temperature (with optional offset) |
| `sensor.klimosz_burner_state` | Burner state |
| `sensor.klimosz_fan_output` | Fan output (%) |
| `sensor.klimosz_fuel_counter` | Season fuel consumption (kg) |
| `sensor.klimosz_burner_work_time` | Burner work time (h) |
| `sensor.klimosz_heater_on_off_cycles` | Igniter on/off cycles |
| `binary_sensor.klimosz_alarm` | Alarm active |
| `sensor.klimosz_error_code` | Alarm bits; attribute `alarms` lists the alarm names |

There are more sensors (return, feeder and flue temperature, circuit 2, feeder timing,
diagnostics); see the device page.

Notes:

- **Economy state.** The cloud reports "support" also when the boiler is waiting in economy
  mode (no flame, fan at 0 %). The integration shows this as `economy`; the original value
  is in the `controller_state` attribute.
- **Fuel counter** is the boiler's season counter. Reset it on the boiler at the start of a
  season. Because it is `total_increasing`, Home Assistant statistics can show daily
  consumption directly (see the dashboard examples).

## Dashboard examples

The [`examples`](examples) folder contains two dashboard views (type *sections*). Open your
dashboard → ✏ edit → add a view → ⋮ → **Edit in YAML** and paste the file.

- [`dashboard_basic.yaml`](examples/dashboard_basic.yaml) – uses only entities of this
  integration.
- [`dashboard_extended.yaml`](examples/dashboard_extended.yaml) – adds a smart plug that
  measures the boiler's electricity (the ~500 W igniter shows up nicely) and season costs.
  It needs a few helpers, described in [`extended_helpers.md`](examples/extended_helpers.md).

Both use the illustration [`examples/www/klimosz/boiler.svg`](examples/www/klimosz/boiler.svg).
Copy it to `/config/www/klimosz/boiler.svg` (it is then served as `/local/klimosz/boiler.svg`).

**Your own photo:** copy a picture of your boiler to `/config/www/klimosz/`, for example
`my_boiler.jpg`, and in the dashboard YAML replace `/local/klimosz/boiler.svg` with
`/local/klimosz/my_boiler.jpg` (it appears twice: desktop and phone header).

## How it works

The i-Klimosz cloud has no public API. The integration signs in like the website does, reads
the status of the boiler gateway every 30 seconds and decodes it. Expired sessions are
renewed automatically; a busy gateway is retried a few times. Control commands use the same
requests as the website (see [Safety by design](#safety-by-design)).

## Development

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt   # Windows: .venv\Scripts\pip
.venv/bin/python -m pytest
.venv/bin/python -m ruff check .
```

## License

[MIT](LICENSE)
