"""Tests of the payloads."""

import json

import pytest

from pydalionapimqtt import LightCommand, LightState, PayloadError, parse_info
from pydalionapimqtt.payloads import (
    parse_button_event,
    parse_entity_config,
    parse_illuminance,
    parse_light_state,
    parse_on_off,
)


def test_info() -> None:
    info = parse_info(
        b'{"model":"DALION-4","serial_number":"1241000009","firmware":"2.64.2",'
        b'"hostname":"DALION","ip":"192.0.2.10"}'
    )
    assert info.model == "DALION-4"
    assert info.serial_number == "1241000009"
    assert info.firmware == "2.64.2"
    with pytest.raises(PayloadError):
        parse_info('{"model":"DALION-4"}')


def test_light_state() -> None:
    assert parse_light_state(
        '{"state":"ON","brightness":44,"color_mode":"color_temp","color_temp":167}'
    ) == LightState(is_on=True, brightness=44, color_temp=167)
    assert parse_light_state(
        '{"state":"OFF","brightness":0,"color_mode":"brightness"}'
    ) == LightState(is_on=False, brightness=0)


@pytest.mark.parametrize(
    "payload",
    [
        "ON",
        "{}",
        '{"state":"MAYBE","brightness":1}',
        '{"state":"ON","brightness":1001}',
        '{"state":"ON","brightness":"5"}',
        '{"state":"ON","brightness":true}',
        b"\xff",
        "[1]",
    ],
)
def test_invalid_light_states(payload: str | bytes) -> None:
    with pytest.raises(PayloadError):
        parse_light_state(payload)


def test_light_command_payloads() -> None:
    assert json.loads(LightCommand(on=True, brightness=750).to_payload()) == {
        "state": "ON",
        "brightness": 750,
    }
    assert json.loads(LightCommand(on=False).to_payload()) == {"state": "OFF"}
    assert json.loads(LightCommand(brightness=2000, color_temp=370).to_payload()) == {
        "brightness": 1000,
        "color_temp": 370,
    }
    assert json.loads(LightCommand(scene=3).to_payload()) == {"effect": "Scene 3"}
    with pytest.raises(ValueError):
        LightCommand().to_payload()
    with pytest.raises(ValueError):
        LightCommand(scene=16).to_payload()


def test_simple_values() -> None:
    assert parse_on_off("ON") is True
    assert parse_on_off(b"OFF") is False
    assert parse_illuminance("350") == 350
    assert parse_button_event('{"event_type":"short_press"}') == "short_press"
    for bad in (
        lambda: parse_on_off("on"),
        lambda: parse_illuminance("-1"),
        lambda: parse_button_event('{"event_type":"double"}'),
    ):
        with pytest.raises(PayloadError):
            bad()


def test_entity_config() -> None:
    config = parse_entity_config(
        '{"name":"Lamp 4-00","uniq_id":"dalion_1241000009_c4_lamp0","min_mirs":166,'
        '"max_mirs":400,"effect":true,"fx_list":["Scene 0","Scene 2","Other"]}'
    )
    assert config is not None
    assert config.name == "Lamp 4-00"
    assert config.unique_id == "dalion_1241000009_c4_lamp0"
    assert (config.min_mireds, config.max_mireds) == (166, 400)
    assert config.scenes == (0, 2)
    assert parse_entity_config("") is None
    with pytest.raises(PayloadError):
        parse_entity_config('{"uniq_id":"x"}')
