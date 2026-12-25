"""Tests of the entity objects."""

import asyncio
from pathlib import Path
from typing import Any

from pydalionapimqtt import (
    Dalion,
    DalionBinarySensor,
    DalionButton,
    DalionCommander,
    DalionIlluminanceSensor,
    DalionLight,
    DalionUpdate,
    EntityKind,
    EntityRef,
    UpdateType,
    channel,
    commander,
    group,
    lamp,
)

BASE = "dalion/1241000009"
CAPTURE = Path(__file__).parent / "fixtures" / "dalion4_capture.txt"


class FakeMqtt:
    """Records the published messages."""

    def __init__(self) -> None:
        self.published: list[tuple[str, str]] = []

    async def publish(self, topic: str, payload: str, qos: int, retain: bool) -> None:
        self.published.append((topic, payload))

    async def subscribe(self, topic: str, callback: Any) -> Any:
        return topic

    async def unsubscribe(self, handle: Any) -> None:
        return None


def loaded_dalion() -> tuple[Dalion, FakeMqtt]:
    mqtt = FakeMqtt()
    dalion = Dalion(
        BASE,
        "1241000009",
        mqtt.publish,
        mqtt.subscribe,
        mqtt.unsubscribe,
        discovery_prefix="homeassistant",
    )
    for line in CAPTURE.read_text(encoding="utf-8").splitlines():
        topic, _, payload = line.partition(" ")
        dalion.handle_message(topic, payload.encode())
    return dalion, mqtt


def test_entity_lists_by_type() -> None:
    dalion, _ = loaded_dalion()
    assert len(dalion.lights) + len(dalion.binary_sensors) + len(dalion.illuminance_sensors) + len(
        dalion.buttons
    ) + len(dalion.commanders) == len(dalion.entities)
    assert {type(e) for e in dalion.lights} == {DalionLight}
    assert {e.ref.kind for e in dalion.binary_sensors} == {
        EntityKind.LAMP_FAILURE,
        EntityKind.OCCUPANCY,
    }
    assert all(isinstance(e, DalionIlluminanceSensor) for e in dalion.illuminance_sensors)
    assert all(isinstance(e, DalionButton) for e in dalion.buttons)
    assert sorted(c.ref.index for c in dalion.commanders) == [1, 2, 3, 4, 9, 10, 11]


def test_light_state_and_capabilities() -> None:
    dalion, _ = loaded_dalion()
    light = dalion.get(lamp(4, 0))
    assert isinstance(light, DalionLight)
    assert light.name == "Lamp 4-00"
    assert light.key == "c4_lamp0"
    assert light.unique_id == "dalion_1241000009_c4_lamp0"
    assert light.available is True
    assert (light.is_on, light.brightness, light.color_temp) == (True, 44, 167)
    assert light.supports_color_temp
    assert (light.min_mireds, light.max_mireds) == (166, 400)
    assert light.scenes == (0, 1, 2)
    assert repr(light) == "DalionLight('c4_lamp0', 'Lamp 4-00')"


def test_light_commands() -> None:
    dalion, mqtt = loaded_dalion()
    light = dalion.get(channel(4))
    assert isinstance(light, DalionLight)
    asyncio.run(light.async_turn_on(brightness=500, color_temp=370))
    asyncio.run(light.async_turn_on())
    asyncio.run(light.async_turn_off())
    asyncio.run(light.async_recall_scene(3))
    assert mqtt.published == [
        (f"{BASE}/c4/all/set", '{"state":"ON","brightness":500,"color_temp":370}'),
        (f"{BASE}/c4/all/set", '{"state":"ON"}'),
        (f"{BASE}/c4/all/set", '{"state":"OFF"}'),
        (f"{BASE}/c4/all/set", '{"effect":"Scene 3"}'),
    ]


def test_sensors_and_commanders() -> None:
    dalion, mqtt = loaded_dalion()
    occupancy = dalion.get(EntityRef(EntityKind.OCCUPANCY, 4, 0))
    illuminance = dalion.get(EntityRef(EntityKind.ILLUMINANCE, 4, 0))
    cmd = dalion.get(commander(1))
    assert isinstance(occupancy, DalionBinarySensor)
    assert occupancy.is_on is False
    assert isinstance(illuminance, DalionIlluminanceSensor)
    assert illuminance.illuminance == 2
    assert isinstance(cmd, DalionCommander)
    assert cmd.name == "Commander 01"
    assert cmd.is_running is False
    asyncio.run(cmd.async_start())
    asyncio.run(cmd.async_stop())
    assert mqtt.published == [(f"{BASE}/commander/1/set", "ON"), (f"{BASE}/commander/1/set", "OFF")]


def test_default_names_without_description() -> None:
    mqtt = FakeMqtt()
    dalion = Dalion(BASE, "1241000009", mqtt.publish, mqtt.subscribe, mqtt.unsubscribe)
    dalion.handle_message(f"{BASE}/c2/group/5/state", b'{"state":"OFF","brightness":0}')
    dalion.handle_message(f"{BASE}/commander/9/state", b"ON")
    dalion.handle_message(f"{BASE}/c3/input/7/button/2/event", b'{"event_type":"press"}')
    names = {e.key: e.name for e in (dalion.get(r) for r in dalion.entities) if e}
    assert names == {
        "c2_group5": "Group 2-05",
        "commander9": "Commander 09",
        "c3_input7_button2": "Input 3-07 Button 2",
    }
    light = dalion.get(group(2, 5))
    assert isinstance(light, DalionLight)
    assert not light.supports_color_temp
    assert light.scenes == ()


def test_entity_listeners_and_removal() -> None:
    mqtt = FakeMqtt()
    dalion = Dalion(BASE, "1241000009", mqtt.publish, mqtt.subscribe, mqtt.unsubscribe)
    added: list[DalionUpdate] = []
    dalion.add_listener(lambda u: added.append(u) if u.type is UpdateType.ADDED else None)

    dalion.handle_message(f"{BASE}/c1/lamp/3/state", b'{"state":"ON","brightness":10}')
    assert len(added) == 1
    light = added[0].value
    assert isinstance(light, DalionLight)

    seen: list[UpdateType] = []
    remove = light.add_listener(lambda u: seen.append(u.type))
    dalion.handle_message(f"{BASE}/c1/lamp/3/state", b'{"state":"ON","brightness":20}')
    dalion.handle_message(f"{BASE}/c1/lamp/4/state", b'{"state":"ON","brightness":20}')
    assert light.brightness == 20
    assert seen == [UpdateType.STATE]

    dalion.handle_message(f"{BASE}/c1/lamp/3/state", b"")
    assert seen == [UpdateType.STATE, UpdateType.REMOVED]
    assert dalion.get(lamp(1, 3)) is None
    remove()
    remove()
