"""Constants of the DALION MQTT interface."""

from __future__ import annotations

from typing import Final

DEFAULT_BASE_PREFIX: Final = "dalion"
"""Default base topic prefix; the base topic is ``dalion/<serial number>``."""

DISCOVERY_TOPIC: Final = "dalion/+/info"
"""Topic filter to detect DALIONs with the default base topic."""

BRIGHTNESS_SCALE: Final = 1000
"""Brightness scale of the light states and commands (0.1 % steps)."""

ON: Final = "ON"
OFF: Final = "OFF"
ONLINE: Final = "online"
OFFLINE: Final = "offline"

CHANNEL_COUNT_MAX: Final = 4
LAMP_COUNT: Final = 64
GROUP_COUNT: Final = 16
INPUT_COUNT: Final = 32
BUTTON_INSTANCE_COUNT: Final = 32
SCENE_COUNT: Final = 16
COMMANDER_COUNT: Final = 64

BUTTON_EVENT_TYPES: Final = (
    "press",
    "release",
    "short_press",
    "long_press_start",
    "long_press_stop",
)
