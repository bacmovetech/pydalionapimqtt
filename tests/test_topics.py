"""Tests of the topics."""

import pytest

from pydalionapimqtt import (
    EntityKind,
    EntityRef,
    base_topic_from_info_topic,
    channel,
    commander,
    group,
    lamp,
    parse_key,
    parse_topic,
)

BASE = "dalion/1241000009"

ALL_KINDS = [
    (lamp(4, 0), "dalion/1241000009/c4/lamp/0/state", "c4_lamp0"),
    (group(1, 15), "dalion/1241000009/c1/group/15/state", "c1_group15"),
    (channel(2), "dalion/1241000009/c2/all/state", "c2_all"),
    (
        EntityRef(EntityKind.LAMP_FAILURE, 1, 63),
        "dalion/1241000009/c1/lamp/63/failure",
        "c1_lamp63_failure",
    ),
    (
        EntityRef(EntityKind.OCCUPANCY, 3, 31),
        "dalion/1241000009/c3/input/31/occupancy",
        "c3_input31_occupancy",
    ),
    (
        EntityRef(EntityKind.ILLUMINANCE, 4, 0),
        "dalion/1241000009/c4/input/0/illuminance",
        "c4_input0_illuminance",
    ),
    (
        EntityRef(EntityKind.BUTTON, 1, 8, 31),
        "dalion/1241000009/c1/input/8/button/31/event",
        "c1_input8_button31",
    ),
    (commander(64), "dalion/1241000009/commander/64/state", "commander64"),
]


@pytest.mark.parametrize(("ref", "topic", "key"), ALL_KINDS)
def test_state_topic_and_key_round_trip(ref: EntityRef, topic: str, key: str) -> None:
    assert ref.state_topic(BASE) == topic
    assert parse_topic(BASE, topic) == (ref, topic.rsplit("/", 1)[1])
    assert ref.key == key
    assert parse_key(key) == ref


def test_command_topics() -> None:
    assert lamp(1, 5).command_topic(BASE) == f"{BASE}/c1/lamp/5/set"
    assert channel(4).command_topic(BASE) == f"{BASE}/c4/all/set"
    assert commander(3).command_topic(BASE) == f"{BASE}/commander/3/set"
    assert parse_topic(BASE, f"{BASE}/c1/group/2/set") == (group(1, 2), "set")
    assert parse_topic(BASE, f"{BASE}/commander/9/set") == (commander(9), "set")
    with pytest.raises(ValueError):
        EntityRef(EntityKind.OCCUPANCY, 1, 0).command_topic(BASE)


@pytest.mark.parametrize(
    "topic",
    [
        f"{BASE}/status",
        f"{BASE}/info",
        f"{BASE}/c0/lamp/0/state",
        f"{BASE}/c5/lamp/0/state",
        f"{BASE}/c1/lamp/64/state",
        f"{BASE}/c1/group/16/state",
        f"{BASE}/c1/input/32/occupancy",
        f"{BASE}/c1/input/0/button/32/event",
        f"{BASE}/c1/lamp/0/other",
        f"{BASE}/c1/lamp//state",
        f"{BASE}/c1/lamp/+1/state",
        f"{BASE}/commander/0/state",
        f"{BASE}/commander/65/state",
        f"{BASE}/c1/commander/1/state",
        "dalion/other/c1/lamp/0/state",
        f"{BASE}x/c1/lamp/0/state",
    ],
)
def test_invalid_topics(topic: str) -> None:
    assert parse_topic(BASE, topic) is None


@pytest.mark.parametrize(
    "key",
    [
        "c0_lamp0",
        "c1_lamp64",
        "c1_group16",
        "c1_input32_occupancy",
        "c1_lamp0_other",
        "commander0",
        "commander65",
        "c1_input0",
        "c1_all_x",
        "lamp0",
    ],
)
def test_invalid_keys(key: str) -> None:
    assert parse_key(key) is None


def test_base_topic_from_info_topic() -> None:
    assert base_topic_from_info_topic("dalion/1241000009/info") == "dalion/1241000009"
    assert base_topic_from_info_topic("site/a/dalion/info") == "site/a/dalion"
    assert base_topic_from_info_topic("dalion/1241000009/status") is None
    assert base_topic_from_info_topic("info") is None
