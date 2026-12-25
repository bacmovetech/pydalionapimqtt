"""Payloads of the DALION MQTT interface."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .const import BRIGHTNESS_SCALE, BUTTON_EVENT_TYPES, OFF, ON, SCENE_COUNT

_SCENE_PREFIX = "Scene "


class PayloadError(ValueError):
    """A payload that does not have the expected format."""


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    """``<base>/info``: the DALION itself."""

    model: str
    serial_number: str
    firmware: str
    hostname: str
    ip: str


@dataclass(frozen=True, slots=True)
class LightState:
    """State of a lamp, a group or a channel.

    ``brightness`` is 0 to 1000 (0.1 % steps). ``color_temp`` is the colour
    temperature in mireds of DT8 Tc lights, else None.
    """

    is_on: bool
    brightness: int
    color_temp: int | None = None


@dataclass(frozen=True, slots=True)
class LightCommand:
    """Command of a lamp, a group or a channel.

    Only the fields that are not None are sent. ``scene`` (0-15) recalls a
    DALI scene. ``brightness`` is 0 to 1000, ``color_temp`` in mireds.
    """

    on: bool | None = None
    brightness: int | None = None
    color_temp: int | None = None
    scene: int | None = None

    def to_payload(self) -> str:
        """Return the JSON payload of the command."""
        data: dict[str, Any] = {}
        if self.on is not None:
            data["state"] = ON if self.on else OFF
        if self.brightness is not None:
            data["brightness"] = min(max(int(self.brightness), 0), BRIGHTNESS_SCALE)
        if self.color_temp is not None:
            data["color_temp"] = int(self.color_temp)
        if self.scene is not None:
            if not 0 <= self.scene < SCENE_COUNT:
                raise ValueError(f"scene {self.scene} out of range")
            data["effect"] = f"{_SCENE_PREFIX}{self.scene}"
        if not data:
            raise ValueError("empty light command")
        return json.dumps(data, separators=(",", ":"))


@dataclass(frozen=True, slots=True)
class EntityConfig:
    """Name and capabilities of an entity, from its discovery config.

    ``min_mireds`` / ``max_mireds`` are set for DT8 Tc lights. ``scenes`` are
    the DALI scenes programmed in the light.
    """

    name: str
    unique_id: str | None = None
    min_mireds: int | None = None
    max_mireds: int | None = None
    scenes: tuple[int, ...] = field(default_factory=tuple)


def _text(payload: bytes | str) -> str:
    if isinstance(payload, bytes):
        try:
            return payload.decode("utf-8")
        except UnicodeDecodeError as err:
            raise PayloadError("not UTF-8") from err
    return payload


def _json_object(payload: bytes | str) -> dict[str, Any]:
    try:
        data = json.loads(_text(payload))
    except json.JSONDecodeError as err:
        raise PayloadError("invalid JSON") from err
    if not isinstance(data, dict):
        raise PayloadError("not a JSON object")
    return data


def _int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise PayloadError(f"{name} is not an integer")
    return value


def parse_info(payload: bytes | str) -> DeviceInfo:
    """Parse ``<base>/info``."""
    data = _json_object(payload)
    try:
        return DeviceInfo(
            model=str(data["model"]),
            serial_number=str(data["serial_number"]),
            firmware=str(data["firmware"]),
            hostname=str(data["hostname"]),
            ip=str(data["ip"]),
        )
    except KeyError as err:
        raise PayloadError(f"missing {err.args[0]}") from err


def parse_on_off(payload: bytes | str) -> bool:
    """Parse ``ON`` / ``OFF`` (failure, occupancy, commander state)."""
    text = _text(payload).strip()
    if text == ON:
        return True
    if text == OFF:
        return False
    raise PayloadError(f"not ON or OFF: {text!r}")


def parse_illuminance(payload: bytes | str) -> int:
    """Parse an illuminance in lux."""
    text = _text(payload).strip()
    if not text.isdigit():
        raise PayloadError(f"not an illuminance: {text!r}")
    return int(text)


def parse_light_state(payload: bytes | str) -> LightState:
    """Parse the state of a light."""
    data = _json_object(payload)
    state = data.get("state")
    if state not in (ON, OFF):
        raise PayloadError("state is not ON or OFF")
    brightness = _int(data.get("brightness"), "brightness")
    if not 0 <= brightness <= BRIGHTNESS_SCALE:
        raise PayloadError("brightness out of range")
    color_temp = None
    if data.get("color_mode") == "color_temp" and "color_temp" in data:
        color_temp = _int(data["color_temp"], "color_temp")
    return LightState(is_on=(state == ON), brightness=brightness, color_temp=color_temp)


def parse_button_event(payload: bytes | str) -> str:
    """Parse a push button event; returns its type (``short_press``...)."""
    data = _json_object(payload)
    event_type = data.get("event_type")
    if event_type not in BUTTON_EVENT_TYPES:
        raise PayloadError(f"unknown event type {event_type!r}")
    return str(event_type)


def parse_entity_config(payload: bytes | str) -> EntityConfig | None:
    """Parse a discovery config; None for an empty payload (entity removed)."""
    if not _text(payload).strip():
        return None
    data = _json_object(payload)
    name = data.get("name")
    if not isinstance(name, str):
        raise PayloadError("missing name")
    scenes: list[int] = []
    for effect in data.get("fx_list", []):
        if isinstance(effect, str) and effect.startswith(_SCENE_PREFIX):
            number = effect[len(_SCENE_PREFIX) :]
            if number.isdigit() and int(number) < SCENE_COUNT:
                scenes.append(int(number))
    min_mireds = data.get("min_mirs")
    max_mireds = data.get("max_mirs")
    return EntityConfig(
        name=name,
        unique_id=data.get("uniq_id") if isinstance(data.get("uniq_id"), str) else None,
        min_mireds=_int(min_mireds, "min_mirs") if min_mireds is not None else None,
        max_mireds=_int(max_mireds, "max_mirs") if max_mireds is not None else None,
        scenes=tuple(scenes),
    )
