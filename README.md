# pydalionapimqtt

Python library for the MQTT interface of the
[DALION](https://www.bacmove.com) DALI gateway by Technologies BACMOVE Inc.

The DALION publishes the states of its DALI lights, inputs and commanders to an
MQTT broker and receives commands. This library parses and builds those topics
and payloads. It has no MQTT client and no dependencies: the application
provides publish, subscribe and unsubscribe coroutines (for example the MQTT
integration of Home Assistant).

## Topics

The base topic is `dalion/<serial number>` by default.

| Topic | Content |
| --- | --- |
| `<base>/status` | `online` / `offline` (last will) |
| `<base>/info` | JSON: model, serial number, firmware, host name, IP address |
| `<base>/c<n>/lamp/<a>/state`, `.../set` | Lamp state and command (JSON) |
| `<base>/c<n>/group/<g>/state`, `.../set` | DALI group state and command |
| `<base>/c<n>/all/state`, `.../set` | Channel (broadcast) state and command |
| `<base>/c<n>/lamp/<a>/failure` | Lamp failure `ON` / `OFF` |
| `<base>/c<n>/input/<i>/occupancy` | Occupancy `ON` / `OFF` |
| `<base>/c<n>/input/<i>/illuminance` | Illuminance in lux |
| `<base>/c<n>/input/<i>/button/<b>/event` | Push button event (JSON) |
| `<base>/commander/<c>/state`, `.../set` | Commander running `ON` / `OFF`, start / stop |
| `<base>/config/<key>` | Description of an entity (JSON): name, colour temperature range, scenes |

`<n>` is the DALI channel (1-4), `<a>` the lamp index (0-63, not the DALI short
address), `<g>` the DALI group (0-15), `<i>` the input index (0-31), `<b>` the
DALI instance of the push button (0-31), `<c>` the commander number (1-64) and
`<key>` the entity key (for example `c4_lamp0`, `commander9`).

The descriptions are on `<base>/config/<key>` when the Discovery Mode of the
DALION is "DALION Integration". In "Home Assistant" mode they are Home
Assistant discovery configs instead: pass `discovery_prefix="homeassistant"` to
read them.

## Usage

```python
from pydalionapimqtt import Dalion, DalionLight, UpdateType, lamp


async def publish(topic: str, payload: str, qos: int, retain: bool) -> None: ...
async def subscribe(topic: str, callback): ...  # returns a handle
async def unsubscribe(handle) -> None: ...


dalion = Dalion("dalion/1241000009", "1241000009", publish, subscribe, unsubscribe)


def on_update(update):
    if update.type is UpdateType.ADDED:
        print("new entity:", update.value)  # DalionLight, DalionCommander...


dalion.add_listener(on_update)
await dalion.start()

for light in dalion.lights:
    print(light.name, light.is_on, light.brightness)

light = dalion.get(lamp(1, 0))
await light.async_turn_on(brightness=750)
await dalion.commanders[0].async_start()
```

Entity objects: `DalionLight` (lamps, groups, channels), `DalionBinarySensor`
(lamp failures, occupancy), `DalionIlluminanceSensor`, `DalionButton` (push
button events) and `DalionCommander`. Each has `name`, `key`, `unique_id`,
`available` and `add_listener()` for its own changes.

Entity names, colour temperature ranges and DALI scenes come from the
descriptions on `<base>/config/<key>` (see above).

## Development

```sh
pip install -e ".[dev]"
pytest
ruff check .
mypy
```

The tests replay messages captured from a DALION-4 (`tests/fixtures`).

## License

MIT License
