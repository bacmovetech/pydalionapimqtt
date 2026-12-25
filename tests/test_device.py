"""Tests of the Dalion device model, with messages captured from a DALION-4."""

import asyncio
from pathlib import Path
from typing import Any

from pydalionapimqtt import (
    Dalion,
    DalionUpdate,
    EntityKind,
    EntityRef,
    LightCommand,
    LightState,
    UpdateType,
    channel,
    commander,
    lamp,
)

BASE = "dalion/1241000009"
CAPTURE = Path(__file__).parent / "fixtures" / "dalion4_capture.txt"


class FakeMqtt:
    """Publish / subscribe callbacks recording the calls."""

    def __init__(self) -> None:
        self.published: list[tuple[str, str, int, bool]] = []
        self.subscribed: list[str] = []
        self.unsubscribed: list[Any] = []

    async def publish(self, topic: str, payload: str, qos: int, retain: bool) -> None:
        self.published.append((topic, payload, qos, retain))

    async def subscribe(self, topic: str, callback: Any) -> Any:
        self.subscribed.append(topic)
        return topic

    async def unsubscribe(self, handle: Any) -> None:
        self.unsubscribed.append(handle)


def make_dalion(
    discovery_prefix: str | None = "homeassistant",
) -> tuple[Dalion, FakeMqtt, list[DalionUpdate]]:
    mqtt = FakeMqtt()
    dalion = Dalion(
        BASE,
        "1241000009",
        mqtt.publish,
        mqtt.subscribe,
        mqtt.unsubscribe,
        discovery_prefix=discovery_prefix,
    )
    updates: list[DalionUpdate] = []
    dalion.add_listener(updates.append)
    return dalion, mqtt, updates


def replay_capture(dalion: Dalion) -> None:
    for line in CAPTURE.read_text(encoding="utf-8").splitlines():
        topic, _, payload = line.partition(" ")
        dalion.handle_message(topic, payload.encode())


def test_start_and_stop_subscribe_the_base_and_discovery_topics() -> None:
    dalion, mqtt, _ = make_dalion()
    asyncio.run(dalion.start())
    assert mqtt.subscribed == [f"{BASE}/#", "homeassistant/+/dalion_1241000009/+/config"]
    asyncio.run(dalion.stop())
    assert mqtt.unsubscribed == mqtt.subscribed


def test_capture_from_a_dalion_4() -> None:
    dalion, _, updates = make_dalion()
    replay_capture(dalion)

    assert dalion.available is True
    assert dalion.info is not None
    assert dalion.info.hostname == "DALION"

    assert {ref.kind for ref in dalion.entities} == set(EntityKind)

    assert dalion.states[channel(4)] == LightState(is_on=True, brightness=44, color_temp=167)
    assert dalion.states[commander(1)] is False
    assert dalion.states[EntityRef(EntityKind.ILLUMINANCE, 4, 0)] == 2

    config = dalion.configs[lamp(4, 0)]
    assert config.name == "Lamp 4-00"
    assert (config.min_mireds, config.max_mireds) == (166, 400)
    assert dalion.configs[commander(1)].name == "Commander 01"

    # every message of the capture was understood, one object per entity
    assert len([u for u in updates if u.type is not UpdateType.ADDED]) == 295
    assert len([u for u in updates if u.type is UpdateType.ADDED]) == 193
    assert not [u for u in updates if u.type is UpdateType.REMOVED]


def test_dalion_integration_mode_reads_the_configs_under_the_base_topic() -> None:
    dalion, mqtt, updates = make_dalion(discovery_prefix=None)
    asyncio.run(dalion.start())
    assert mqtt.subscribed == [f"{BASE}/#"]

    dalion.handle_message(f"{BASE}/config/c4_lamp0", b'{"name":"Lamp 4-00","min_mirs":166}')
    dalion.handle_message(f"{BASE}/config/commander9", b'{"name":"Commander 09"}')
    dalion.handle_message(f"{BASE}/config/unknown", b'{"name":"x"}')
    # Home Assistant mode configs are ignored without a discovery prefix
    dalion.handle_message("homeassistant/light/dalion_1241000009/c4_lamp1/config", b'{"name":"y"}')
    assert dalion.configs[lamp(4, 0)].name == "Lamp 4-00"
    assert dalion.configs[commander(9)].name == "Commander 09"
    assert set(dalion.configs) == {lamp(4, 0), commander(9)}

    dalion.handle_message(f"{BASE}/config/commander9", b"")
    assert commander(9) not in dalion.configs
    assert [u.type for u in updates if u.type is not UpdateType.ADDED] == [
        UpdateType.CONFIG,
        UpdateType.CONFIG,
        UpdateType.REMOVED,
    ]


def test_button_events_are_not_states() -> None:
    dalion, _, updates = make_dalion()
    ref = EntityRef(EntityKind.BUTTON, 1, 8, 1)
    dalion.handle_message(ref.state_topic(BASE), b'{"event_type":"short_press"}')
    assert [(u.type, u.value) for u in updates] == [
        (UpdateType.ADDED, dalion.get(ref)),
        (UpdateType.EVENT, "short_press"),
    ]
    assert ref not in dalion.states


def test_removed_state_and_config() -> None:
    dalion, _, updates = make_dalion()
    dalion.handle_message(f"{BASE}/c4/lamp/0/state", b'{"state":"OFF","brightness":0}')
    dalion.handle_message(
        "homeassistant/light/dalion_1241000009/c4_lamp0/config", b'{"name":"Lamp"}'
    )
    dalion.handle_message(f"{BASE}/c4/lamp/0/state", b"")
    dalion.handle_message("homeassistant/light/dalion_1241000009/c4_lamp0/config", b"")
    assert [u.type for u in updates] == [
        UpdateType.ADDED,
        UpdateType.STATE,
        UpdateType.CONFIG,
        UpdateType.REMOVED,
        UpdateType.REMOVED,
    ]
    assert dalion.entities == set()


def test_ignored_messages() -> None:
    dalion, _, updates = make_dalion()
    dalion.handle_message(f"{BASE}/c4/lamp/0/set", b'{"state":"ON"}')
    dalion.handle_message(f"{BASE}/c4/lamp/0/state", b"not json")
    dalion.handle_message("homeassistant/light/dalion_999/c4_lamp0/config", b'{"name":"x"}')
    dalion.handle_message("homeassistant/light/dalion_1241000009/unknown/config", b'{"name":"x"}')
    dalion.handle_message(f"{BASE}/status", b"rebooting")
    assert updates == []


def test_commands() -> None:
    dalion, mqtt, _ = make_dalion()
    asyncio.run(dalion.async_set_light(lamp(1, 5), LightCommand(on=True, brightness=750)))
    asyncio.run(dalion.async_set_commander(commander(3), True))
    asyncio.run(dalion.async_set_commander(commander(3), False))
    assert mqtt.published == [
        (f"{BASE}/c1/lamp/5/set", '{"state":"ON","brightness":750}', 0, False),
        (f"{BASE}/commander/3/set", "ON", 0, False),
        (f"{BASE}/commander/3/set", "OFF", 0, False),
    ]


def test_listener_removal() -> None:
    dalion, _, updates = make_dalion()
    remove = dalion.add_listener(lambda u: None)
    remove()
    remove()
    dalion.handle_message(f"{BASE}/status", b"offline")
    assert dalion.available is False
    assert len(updates) == 1
