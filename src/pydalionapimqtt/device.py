"""A DALION on an MQTT broker.

The library has no MQTT client: the application (for example the Home
Assistant integration, through its MQTT integration) provides publish,
subscribe and unsubscribe coroutines.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .const import OFF, OFFLINE, ON, ONLINE
from .entities import (
    DalionBinarySensor,
    DalionButton,
    DalionCommander,
    DalionEntity,
    DalionIlluminanceSensor,
    DalionLight,
    create_entity,
)
from .payloads import (
    DeviceInfo,
    EntityConfig,
    LightCommand,
    LightState,
    PayloadError,
    parse_button_event,
    parse_entity_config,
    parse_illuminance,
    parse_info,
    parse_light_state,
    parse_on_off,
)
from .topics import EntityKind, EntityRef, parse_key, parse_topic

_LOGGER = logging.getLogger(__name__)

Payload = bytes | str
MessageCallback = Callable[[str, Payload], None]
PublishFn = Callable[[str, str, int, bool], Awaitable[None]]
"""publish(topic, payload, qos, retain)"""
SubscribeFn = Callable[[str, MessageCallback], Awaitable[Any]]
"""subscribe(topic filter, callback) -> handle for unsubscribe"""
UnsubscribeFn = Callable[[Any], Awaitable[None]]

EntityValue = LightState | bool | int
"""Light state, ON/OFF (failure, occupancy, commander) or lux."""


class UpdateType(StrEnum):
    """What changed in a :class:`Dalion`."""

    INFO = "info"
    AVAILABILITY = "availability"
    ADDED = "added"
    STATE = "state"
    EVENT = "event"
    CONFIG = "config"
    REMOVED = "removed"


@dataclass(frozen=True, slots=True)
class DalionUpdate:
    """A change, given to the listeners.

    ``value`` is the new state (STATE), the event type (EVENT), the
    :class:`EntityConfig` (CONFIG), the :class:`DeviceInfo` (INFO), the
    availability (AVAILABILITY) or the new entity object (ADDED, sent before
    the first state, description or event of the entity).
    """

    type: UpdateType
    ref: EntityRef | None = None
    value: Any = None


Listener = Callable[[DalionUpdate], None]


class Dalion:
    """A DALION seen through its MQTT topics."""

    def __init__(
        self,
        base_topic: str,
        serial_number: str,
        publish: PublishFn,
        subscribe: SubscribeFn,
        unsubscribe: UnsubscribeFn,
        *,
        discovery_prefix: str | None = None,
    ) -> None:
        """Initialize.

        The entity descriptions (names, colour temperature range, scenes) are
        read from ``<base>/config/<key>`` (discovery mode "DALION Integration").
        ``discovery_prefix``: also read the Home Assistant discovery configs
        under this prefix (discovery mode "Home Assistant"), None to ignore.
        """
        self.base_topic = base_topic.rstrip("/")
        self.serial_number = serial_number
        self._publish = publish
        self._subscribe = subscribe
        self._unsubscribe = unsubscribe
        self._discovery_prefix = discovery_prefix
        self._handles: list[Any] = []
        self._listeners: list[Listener] = []
        self.info: DeviceInfo | None = None
        self.available: bool | None = None
        self.states: dict[EntityRef, EntityValue] = {}
        self.configs: dict[EntityRef, EntityConfig] = {}
        self._entities: dict[EntityRef, DalionEntity] = {}

    @property
    def node_id(self) -> str:
        """Node identifier of the discovery configs: ``dalion_<serial>``."""
        return f"dalion_{self.serial_number}"

    @property
    def entities(self) -> set[EntityRef]:
        """References of the entities seen so far."""
        return set(self._entities)

    def get(self, ref: EntityRef) -> DalionEntity | None:
        """Return the entity object of a reference, None if not seen."""
        return self._entities.get(ref)

    @property
    def lights(self) -> list[DalionLight]:
        """Lamps, groups and channels."""
        return [e for e in self._entities.values() if isinstance(e, DalionLight)]

    @property
    def binary_sensors(self) -> list[DalionBinarySensor]:
        """Lamp failures and occupancy sensors."""
        return [e for e in self._entities.values() if isinstance(e, DalionBinarySensor)]

    @property
    def illuminance_sensors(self) -> list[DalionIlluminanceSensor]:
        """Light sensors."""
        return [e for e in self._entities.values() if isinstance(e, DalionIlluminanceSensor)]

    @property
    def buttons(self) -> list[DalionButton]:
        """Push button instances."""
        return [e for e in self._entities.values() if isinstance(e, DalionButton)]

    @property
    def commanders(self) -> list[DalionCommander]:
        """Commanders."""
        return [e for e in self._entities.values() if isinstance(e, DalionCommander)]

    async def start(self) -> None:
        """Subscribe to the topics of the DALION."""
        self._handles.append(await self._subscribe(f"{self.base_topic}/#", self.handle_message))
        if self._discovery_prefix:
            self._handles.append(
                await self._subscribe(
                    f"{self._discovery_prefix}/+/{self.node_id}/+/config",
                    self.handle_message,
                )
            )

    async def stop(self) -> None:
        """Unsubscribe."""
        handles, self._handles = self._handles, []
        for handle in handles:
            await self._unsubscribe(handle)

    def add_listener(self, listener: Listener) -> Callable[[], None]:
        """Call listener on every change; returns a function that removes it."""
        self._listeners.append(listener)

        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    async def async_set_light(self, ref: EntityRef, command: LightCommand) -> None:
        """Command a lamp, a group or a channel."""
        if not ref.is_light:
            raise ValueError(f"{ref.kind} is not a light")
        await self._publish(ref.command_topic(self.base_topic), command.to_payload(), 0, False)

    async def async_set_commander(self, ref: EntityRef, start: bool) -> None:
        """Start (True) or stop (False) a commander."""
        if ref.kind is not EntityKind.COMMANDER:
            raise ValueError(f"{ref.kind} is not a commander")
        await self._publish(ref.command_topic(self.base_topic), ON if start else OFF, 0, False)

    def handle_message(self, topic: str, payload: Payload) -> None:
        """Handle a message of the subscribed topics."""
        try:
            self._handle_message(topic, payload)
        except PayloadError as err:
            _LOGGER.debug("Ignored %s: %s", topic, err)

    def _handle_message(self, topic: str, payload: Payload) -> None:
        if topic == f"{self.base_topic}/status":
            text = payload.decode() if isinstance(payload, bytes) else payload
            if text in (ONLINE, OFFLINE):
                self.available = text == ONLINE
                self._notify(DalionUpdate(UpdateType.AVAILABILITY, value=self.available))
            return
        if topic == f"{self.base_topic}/info":
            self.info = parse_info(payload)
            self._notify(DalionUpdate(UpdateType.INFO, value=self.info))
            return
        config_prefix = f"{self.base_topic}/config/"
        if topic.startswith(config_prefix):
            self._handle_config(parse_key(topic[len(config_prefix) :]), payload)
            return
        if topic.endswith("/config"):
            self._handle_config(self._discovery_config_ref(topic), payload)
            return

        parsed = parse_topic(self.base_topic, topic)
        if parsed is None:
            return
        ref, last = parsed
        if last == "set":
            return
        if not payload:
            # retained state deleted
            if self.states.pop(ref, None) is not None:
                self._removed(ref)
            return
        if ref.kind is EntityKind.BUTTON:
            event_type = parse_button_event(payload)
            self._added(ref)
            self._notify(DalionUpdate(UpdateType.EVENT, ref, event_type))
            return

        value: EntityValue
        if ref.is_light:
            value = parse_light_state(payload)
        elif ref.kind is EntityKind.ILLUMINANCE:
            value = parse_illuminance(payload)
        else:
            value = parse_on_off(payload)
        self.states[ref] = value
        self._added(ref)
        self._notify(DalionUpdate(UpdateType.STATE, ref, value))

    def _discovery_config_ref(self, topic: str) -> EntityRef | None:
        """Entity of ``<prefix>/<component>/<node id>/<key>/config``."""
        if not self._discovery_prefix:
            return None
        levels = topic.split("/")
        prefix_levels = self._discovery_prefix.count("/") + 1
        if (
            len(levels) != prefix_levels + 4
            or "/".join(levels[:prefix_levels]) != self._discovery_prefix
            or levels[prefix_levels + 1] != self.node_id
        ):
            return None
        return parse_key(levels[prefix_levels + 2])

    def _handle_config(self, ref: EntityRef | None, payload: Payload) -> None:
        if ref is None:
            return
        config = parse_entity_config(payload)
        if config is None:
            if self.configs.pop(ref, None) is not None:
                self._removed(ref)
            return
        self.configs[ref] = config
        self._added(ref)
        self._notify(DalionUpdate(UpdateType.CONFIG, ref, config))

    def _added(self, ref: EntityRef) -> None:
        """Create the entity object at the first message of the entity."""
        if ref not in self._entities:
            entity = create_entity(self, ref)
            self._entities[ref] = entity
            self._notify(DalionUpdate(UpdateType.ADDED, ref, entity))

    def _removed(self, ref: EntityRef) -> None:
        """State or description deleted; the entity goes with both."""
        self._notify(DalionUpdate(UpdateType.REMOVED, ref))
        if ref not in self.states and ref not in self.configs:
            self._entities.pop(ref, None)

    def _notify(self, update: DalionUpdate) -> None:
        for listener in list(self._listeners):
            listener(update)
        entity = self._entities.get(update.ref) if update.ref is not None else None
        if entity is not None:
            entity.notify_listeners(update)
