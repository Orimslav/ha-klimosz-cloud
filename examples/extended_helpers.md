# Helpers for the extended dashboard

The extended dashboard adds the boiler's electricity, measured by a smart plug, and the
heating costs of the current season. Below, `sensor.boiler_plug_power` and
`sensor.boiler_plug_energy` stand for your plug's power (W) and total energy (kWh) sensors.
Replace them with your own entity IDs.

## 1. Electricity this season (Utility Meter)

**Settings → Devices & services → Helpers → Create helper → Utility Meter**

| Field | Value |
|---|---|
| Name | `Boiler energy season` → `sensor.boiler_energy_season` |
| Input sensor | your plug's energy sensor (`sensor.boiler_plug_energy`) |
| Meter reset cycle | No cycle |
| Periodically resetting | on (many plugs reset their counter after a restart) |

## 2. Prices (Number helpers)

**Create helper → Number**, mode *Input field*:

| Name | Entity | Unit | Example |
|---|---|---|---|
| Pellet price | `input_number.pellet_price` | €/t | 0–2000, step 1 |
| Electricity price | `input_number.electricity_price` | €/kWh | 0–2, step 0.001 |

## 3. Season costs (template sensors)

Add to `configuration.yaml` (or a file included from it) and restart Home Assistant.
The sensors are `unknown` while a source is unavailable, so they never drop to 0 €.

```yaml
template:
  - sensor:
      - name: Pellet cost season
        unique_id: pellet_cost_season
        unit_of_measurement: "€"
        availability: >-
          {{ has_value('sensor.klimosz_fuel_counter') and has_value('input_number.pellet_price') }}
        state: >-
          {{ (states('sensor.klimosz_fuel_counter') | float / 1000
              * states('input_number.pellet_price') | float) | round(2) }}

      - name: Electricity cost season
        unique_id: electricity_cost_season
        unit_of_measurement: "€"
        availability: >-
          {{ has_value('sensor.boiler_energy_season') and has_value('input_number.electricity_price') }}
        state: >-
          {{ (states('sensor.boiler_energy_season') | float
              * states('input_number.electricity_price') | float) | round(2) }}

      - name: Heating cost season
        unique_id: heating_cost_season
        unit_of_measurement: "€"
        availability: >-
          {{ has_value('sensor.pellet_cost_season') and has_value('sensor.electricity_cost_season') }}
        state: >-
          {{ (states('sensor.pellet_cost_season') | float
              + states('sensor.electricity_cost_season') | float) | round(2) }}
```

A price change recalculates the whole season. These sensors deliberately have no
`state_class`; to compare seasons, use the statistics of kg and kWh.

## 4. New season (automation)

Reset the fuel counter on the boiler at the start of the heating season. This automation
then resets the electricity counter as well:

```yaml
alias: Boiler – new season
description: Reset the season electricity meter when the boiler's fuel counter shows 0.
triggers:
  - trigger: state
    entity_id: sensor.klimosz_fuel_counter
    to: "0"
actions:
  - action: utility_meter.reset
    target:
      entity_id: sensor.boiler_energy_season
  - action: persistent_notification.create
    data:
      title: Boiler – new season
      message: The fuel counter shows 0 kg; the season electricity meter was reset.
mode: single
```

## 5. Alarm notification (optional)

```yaml
alias: Boiler alarm
triggers:
  - trigger: state
    entity_id: binary_sensor.klimosz_alarm
    from: "off"
    to: "on"
actions:
  - action: notify.notify
    data:
      title: Boiler alarm
      message: >-
        {{ state_attr('sensor.klimosz_error_code', 'alarms') | join(', ') or 'Unknown alarm' }}
mode: single
```
