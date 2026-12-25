"""Entities of a DALION: lights, binary sensors, illuminance sensors, push
buttons and commanders, with their state and commands."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from .payloads import EntityConfig, LightCommand, LightState
from .topics import EntityKind, EntityRef

if TYPE_CHECKING:
    from .device import Dalion, DalionUpdate

EntityListener = Callable[["DalionUpdate"], None]


def default_name(ref: EntityRef) -> str:
    """Name of an entity without description, as the DALION names it."""
    match ref.kind:
        case EntityKind.LAMP:
            return f"Lamp {ref.channel}-{ref.index:02}"
        case EntityKind.GROUP:
            return f"Group {ref.channel}-{ref.index:02}"
        case EntityKind.CHANNEL:
            return f"Channel {ref.channel}"
        case EntityKind.LAMP_FAILURE:
            return f"Lamp {ref.channel}-{ref.index:02} Failure"
        case EntityKind.OCCUPANCY:
            return f"Input {ref.channel}-{ref.index:02} Occupancy"
        case EntityKind.ILLUMINANCE:
            return f"Input {ref.channel}-{ref.index:02} Illuminance"
        case EntityKind.BUTTON:
            return f"Input {ref.channel}-{ref.index:02} Button {ref.instance}"
        case EntityKind.COMMANDER:
            return f"Commander {ref.index:02}"


class DalionEntity:
    """An entity of a DALION."""

    def __init__(self, dalion: Dalion, ref: EntityRef) -> None:
        """Initialize."""
        self._dalion = dalion
        self.ref = ref
        self._listeners: list[EntityListener] = []

    def __repr__(self) -> str:
        """Return the representation."""
        return f"{type(self).__name__}({self.key!r}, {self.name!r})"

    @property
    def key(self) -> str:
        """Entity key, unique within the DALION (``c4_lamp0``, ``commander9``)."""
        return self.ref.key

    @property
    def unique_id(self) -> str:
        """Identifier unique across DALIONs: ``dalion_<serial>_<key>``."""
        return f"{self._dalion.node_id}_{self.key}"

    @property
    def config(self) -> EntityConfig | None:
        """Description published by the DALION, None if not received."""
        return self._dalion.configs.get(self.ref)

    @property
    def name(self) -> str:
        """Configured name, else the default name."""
        config = self.config
        return config.name if config is not None else default_name(self.ref)

    @property
    def available(self) -> bool:
        """Return True when the DALION is online."""
        return self._dalion.available is True

    def add_listener(self, listener: EntityListener) -> Callable[[], None]:
        """Call listener on every change of this entity; returns a remover."""
        self._listeners.append(listener)

        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    def notify_listeners(self, update: DalionUpdate) -> None:
        """Give an update of this entity to its listeners (used by Dalion)."""
        for listener in list(self._listeners):
            listener(update)


class DalionLight(DalionEntity):
    """A lamp, a DALI group or a channel (broadcast)."""

    @property
    def state(self) -> LightState | None:
        """Last state, None if unknown."""
        value = self._dalion.states.get(self.ref)
        return value if isinstance(value, LightState) else None

    @property
    def is_on(self) -> bool | None:
        """Return True when on, None if unknown."""
        state = self.state
        return state.is_on if state is not None else None

    @property
    def brightness(self) -> int | None:
        """Brightness, 0 to 1000 (0.1 % steps), None if unknown."""
        state = self.state
        return state.brightness if state is not None else None

    @property
    def color_temp(self) -> int | None:
        """Colour temperature in mireds (DT8 Tc lights), else None."""
        state = self.state
        return state.color_temp if state is not None else None

    @property
    def min_mireds(self) -> int | None:
        """Coolest colour temperature (DT8 Tc lights), else None."""
        config = self.config
        return config.min_mireds if config is not None else None

    @property
    def max_mireds(self) -> int | None:
        """Warmest colour temperature (DT8 Tc lights), else None."""
        config = self.config
        return config.max_mireds if config is not None else None

    @property
    def supports_color_temp(self) -> bool:
        """Return True for a DT8 Tc light."""
        return self.min_mireds is not None and self.max_mireds is not None

    @property
    def scenes(self) -> tuple[int, ...]:
        """DALI scenes programmed in the light."""
        config = self.config
        return config.scenes if config is not None else ()

    async def async_turn_on(
        self, brightness: int | None = None, color_temp: int | None = None
    ) -> None:
        """Turn on; without brightness, the light returns to its last level."""
        await self._dalion.async_set_light(
            self.ref, LightCommand(on=True, brightness=brightness, color_temp=color_temp)
        )

    async def async_turn_off(self) -> None:
        """Turn off."""
        await self._dalion.async_set_light(self.ref, LightCommand(on=False))

    async def async_recall_scene(self, scene: int) -> None:
        """Recall a DALI scene (0-15)."""
        await self._dalion.async_set_light(self.ref, LightCommand(scene=scene))


class DalionBinarySensor(DalionEntity):
    """A lamp failure or an occupancy sensor."""

    @property
    def is_on(self) -> bool | None:
        """Failure / occupied, None if unknown."""
        value = self._dalion.states.get(self.ref)
        return value if isinstance(value, bool) else None


class DalionIlluminanceSensor(DalionEntity):
    """A light sensor."""

    @property
    def illuminance(self) -> int | None:
        """Illuminance in lux, None if unknown."""
        value = self._dalion.states.get(self.ref)
        return value if isinstance(value, int) and not isinstance(value, bool) else None


class DalionButton(DalionEntity):
    """A push button instance; its events are given to the listeners
    (:class:`~pydalionapimqtt.UpdateType` EVENT, value = event type)."""


class DalionCommander(DalionEntity):
    """A commander (sequence of commands)."""

    @property
    def is_running(self) -> bool | None:
        """Return True while the commander runs, None if unknown."""
        value = self._dalion.states.get(self.ref)
        return value if isinstance(value, bool) else None

    async def async_start(self) -> None:
        """Start from the first step (nothing if already running)."""
        await self._dalion.async_set_commander(self.ref, True)

    async def async_stop(self) -> None:
        """Stop (nothing if stopped)."""
        await self._dalion.async_set_commander(self.ref, False)


def create_entity(dalion: Dalion, ref: EntityRef) -> DalionEntity:
    """Return the entity object of a reference."""
    match ref.kind:
        case EntityKind.LAMP | EntityKind.GROUP | EntityKind.CHANNEL:
            return DalionLight(dalion, ref)
        case EntityKind.LAMP_FAILURE | EntityKind.OCCUPANCY:
            return DalionBinarySensor(dalion, ref)
        case EntityKind.ILLUMINANCE:
            return DalionIlluminanceSensor(dalion, ref)
        case EntityKind.BUTTON:
            return DalionButton(dalion, ref)
        case EntityKind.COMMANDER:
            return DalionCommander(dalion, ref)
