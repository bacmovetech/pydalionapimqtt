"""Topics of the DALION MQTT interface.

Every topic is under the base topic of the DALION (``dalion/<serial number>``
by default):

- ``<base>/status``, ``<base>/info``
- ``<base>/c<n>/lamp/<a>/state|set``, ``<base>/c<n>/group/<g>/state|set``,
  ``<base>/c<n>/all/state|set`` (lights)
- ``<base>/c<n>/lamp/<a>/failure``
- ``<base>/c<n>/input/<i>/occupancy``, ``<base>/c<n>/input/<i>/illuminance``,
  ``<base>/c<n>/input/<i>/button/<b>/event``
- ``<base>/commander/<c>/state|set``
- ``<base>/config/<key>``: description of an entity (discovery mode
  "DALION Integration"); ``<key>`` is :attr:`EntityRef.key`

``<n>`` is the DALI channel (1 to 4), ``<a>`` the lamp index (0 to 63, not the
DALI short address), ``<g>`` the DALI group (0 to 15), ``<i>`` the input index
(0 to 31), ``<b>`` the DALI instance of the push button (0 to 31) and ``<c>``
the commander number (1 to 64).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .const import (
    BUTTON_INSTANCE_COUNT,
    CHANNEL_COUNT_MAX,
    COMMANDER_COUNT,
    GROUP_COUNT,
    INPUT_COUNT,
    LAMP_COUNT,
)


class EntityKind(StrEnum):
    """Kind of a DALION entity."""

    LAMP = "lamp"
    GROUP = "group"
    CHANNEL = "all"
    LAMP_FAILURE = "failure"
    OCCUPANCY = "occupancy"
    ILLUMINANCE = "illuminance"
    BUTTON = "button"
    COMMANDER = "commander"


LIGHT_KINDS = frozenset({EntityKind.LAMP, EntityKind.GROUP, EntityKind.CHANNEL})


@dataclass(frozen=True, slots=True)
class EntityRef:
    """A DALION entity: a light, an input or a commander.

    ``channel`` is 1-based (``None`` for a commander). ``index`` is the lamp
    index, the group, the input index or the commander number (0 for a
    channel). ``instance`` is the push button instance (0 otherwise).
    """

    kind: EntityKind
    channel: int | None
    index: int = 0
    instance: int = 0

    @property
    def is_light(self) -> bool:
        """Return True for a lamp, a group or a channel."""
        return self.kind in LIGHT_KINDS

    @property
    def key(self) -> str:
        """Entity key: unique within a DALION, used in its config topics.

        For example ``c4_lamp0``, ``c1_group2``, ``c4_all``,
        ``c1_lamp3_failure``, ``c3_input2_occupancy``, ``c1_input8_button1``,
        ``commander9``.
        """
        ch = f"c{self.channel}"
        match self.kind:
            case EntityKind.LAMP:
                return f"{ch}_lamp{self.index}"
            case EntityKind.GROUP:
                return f"{ch}_group{self.index}"
            case EntityKind.CHANNEL:
                return f"{ch}_all"
            case EntityKind.LAMP_FAILURE:
                return f"{ch}_lamp{self.index}_failure"
            case EntityKind.OCCUPANCY:
                return f"{ch}_input{self.index}_occupancy"
            case EntityKind.ILLUMINANCE:
                return f"{ch}_input{self.index}_illuminance"
            case EntityKind.BUTTON:
                return f"{ch}_input{self.index}_button{self.instance}"
            case EntityKind.COMMANDER:
                return f"commander{self.index}"

    def state_topic(self, base_topic: str) -> str:
        """Return the topic the DALION publishes the state of the entity on."""
        ch = f"{base_topic}/c{self.channel}"
        match self.kind:
            case EntityKind.LAMP:
                return f"{ch}/lamp/{self.index}/state"
            case EntityKind.GROUP:
                return f"{ch}/group/{self.index}/state"
            case EntityKind.CHANNEL:
                return f"{ch}/all/state"
            case EntityKind.LAMP_FAILURE:
                return f"{ch}/lamp/{self.index}/failure"
            case EntityKind.OCCUPANCY:
                return f"{ch}/input/{self.index}/occupancy"
            case EntityKind.ILLUMINANCE:
                return f"{ch}/input/{self.index}/illuminance"
            case EntityKind.BUTTON:
                return f"{ch}/input/{self.index}/button/{self.instance}/event"
            case EntityKind.COMMANDER:
                return f"{base_topic}/commander/{self.index}/state"

    def command_topic(self, base_topic: str) -> str:
        """Return the command topic of a light or a commander."""
        if not (self.is_light or self.kind is EntityKind.COMMANDER):
            raise ValueError(f"{self.kind} has no command topic")
        return self.state_topic(base_topic).removesuffix("/state") + "/set"


def lamp(channel: int, index: int) -> EntityRef:
    """Return a lamp (channel 1-4, lamp index 0-63)."""
    return EntityRef(EntityKind.LAMP, channel, index)


def group(channel: int, index: int) -> EntityRef:
    """Return a DALI group (channel 1-4, group 0-15)."""
    return EntityRef(EntityKind.GROUP, channel, index)


def channel(channel: int) -> EntityRef:
    """Return all the lamps of a channel (DALI broadcast)."""
    return EntityRef(EntityKind.CHANNEL, channel)


def commander(number: int) -> EntityRef:
    """Return a commander (1-64)."""
    return EntityRef(EntityKind.COMMANDER, None, number)


def _number(text: str, low: int, high: int) -> int | None:
    """Return the decimal number in text if low <= number <= high."""
    if not text.isdigit() or len(text) > 3:
        return None
    value = int(text)
    return value if low <= value <= high else None


def parse_topic(base_topic: str, topic: str) -> tuple[EntityRef, str] | None:
    """Parse a topic of an entity.

    Returns the entity and the last topic level (``state``, ``set``,
    ``failure``, ``occupancy``, ``illuminance`` or ``event``), or None when
    the topic is not an entity topic of this base topic (``status`` and
    ``info`` included).
    """
    prefix = base_topic + "/"
    if not topic.startswith(prefix):
        return None
    levels = topic[len(prefix) :].split("/")

    if levels[0] == "commander":
        if len(levels) == 3 and levels[2] in ("state", "set"):
            number = _number(levels[1], 1, COMMANDER_COUNT)
            if number is not None:
                return EntityRef(EntityKind.COMMANDER, None, number), levels[2]
        return None

    if len(levels) < 3 or not levels[0].startswith("c"):
        return None
    ch = _number(levels[0][1:], 1, CHANNEL_COUNT_MAX)
    if ch is None:
        return None
    kind, rest = levels[1], levels[2:]

    if kind == "all" and len(rest) == 1 and rest[0] in ("state", "set"):
        return EntityRef(EntityKind.CHANNEL, ch), rest[0]

    if len(rest) < 2:
        return None

    if kind == "lamp" and len(rest) == 2:
        index = _number(rest[0], 0, LAMP_COUNT - 1)
        if index is not None:
            if rest[1] in ("state", "set"):
                return EntityRef(EntityKind.LAMP, ch, index), rest[1]
            if rest[1] == "failure":
                return EntityRef(EntityKind.LAMP_FAILURE, ch, index), rest[1]
        return None

    if kind == "group" and len(rest) == 2 and rest[1] in ("state", "set"):
        index = _number(rest[0], 0, GROUP_COUNT - 1)
        if index is not None:
            return EntityRef(EntityKind.GROUP, ch, index), rest[1]
        return None

    if kind == "input":
        index = _number(rest[0], 0, INPUT_COUNT - 1)
        if index is None:
            return None
        if len(rest) == 2 and rest[1] == "occupancy":
            return EntityRef(EntityKind.OCCUPANCY, ch, index), rest[1]
        if len(rest) == 2 and rest[1] == "illuminance":
            return EntityRef(EntityKind.ILLUMINANCE, ch, index), rest[1]
        if len(rest) == 4 and rest[1] == "button" and rest[3] == "event":
            instance = _number(rest[2], 0, BUTTON_INSTANCE_COUNT - 1)
            if instance is not None:
                return EntityRef(EntityKind.BUTTON, ch, index, instance), rest[3]
    return None


def base_topic_from_info_topic(topic: str) -> str | None:
    """Return the base topic of an ``<base>/info`` topic."""
    base, sep, last = topic.rpartition("/")
    return base if (sep and last == "info" and base) else None


def parse_key(key: str) -> EntityRef | None:
    """Parse an entity key (:attr:`EntityRef.key`)."""
    if key.startswith("commander"):
        number = _number(key[len("commander") :], 1, COMMANDER_COUNT)
        return EntityRef(EntityKind.COMMANDER, None, number) if number else None

    ch_text, sep, rest = key.partition("_")
    if not sep or not ch_text.startswith("c"):
        return None
    ch = _number(ch_text[1:], 1, CHANNEL_COUNT_MAX)
    if ch is None:
        return None
    if rest == "all":
        return EntityRef(EntityKind.CHANNEL, ch)

    for word, kind, high in (
        ("lamp", EntityKind.LAMP, LAMP_COUNT),
        ("group", EntityKind.GROUP, GROUP_COUNT),
        ("input", None, INPUT_COUNT),
    ):
        if not rest.startswith(word):
            continue
        number_text, _, suffix = rest[len(word) :].partition("_")
        index = _number(number_text, 0, high - 1)
        if index is None:
            return None
        if kind is not None and suffix == "":
            return EntityRef(kind, ch, index)
        if kind is EntityKind.LAMP and suffix == "failure":
            return EntityRef(EntityKind.LAMP_FAILURE, ch, index)
        if kind is None and suffix == "occupancy":
            return EntityRef(EntityKind.OCCUPANCY, ch, index)
        if kind is None and suffix == "illuminance":
            return EntityRef(EntityKind.ILLUMINANCE, ch, index)
        if kind is None and suffix.startswith("button"):
            instance = _number(suffix[len("button") :], 0, BUTTON_INSTANCE_COUNT - 1)
            if instance is not None:
                return EntityRef(EntityKind.BUTTON, ch, index, instance)
        return None
    return None
