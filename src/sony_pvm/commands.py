"""Request payloads and model-specific response decoding."""

from enum import IntEnum
from typing import TypeVar

from .exceptions import UnexpectedResponse
from .models import (
    Input, InputStatus, PictureControl, PictureLimits, PictureSettings, PictureValue,
    RGBChannel, RGBConfiguration, RemoteMode, RemoteStatus, SignalType, SyncMode,
)
from .protocol import Frame

ACK = 0x04
NAK = 0x05
INPUT_QUERY = b"\x60\x01"
SWITCH_QUERY = b"\x6d\x80"
REMOTE_QUERY = b"\x6e"
RGB_QUERY = b"\x6d\x10"
PICTURE_QUERY = b"\x62\x01"

TALLY = 0x35
OVERSCAN = 0x36
UNDERSCAN = 0x33

# Selector, zero-based offset, observed neutral raw word, software write limits.
PICTURE_REGISTERS = {
    PictureControl.CHROMA: (0x01, 1, 0x0800, PictureLimits(0, 1, 1)),
    PictureControl.PHASE: (0x02, 3, 0x0800, PictureLimits(0, 1, 1)),
    PictureControl.BRIGHTNESS: (0x04, 5, 0x0800, PictureLimits(-20, 1, 20)),
    PictureControl.APERTURE: (0x08, 7, 0x0000, PictureLimits(0, 1, 1)),
    PictureControl.CONTRAST: (0x10, 9, 0x0800, PictureLimits(0, 1, 1)),
    PictureControl.VOLUME: (0x80, 11, 0x0000, PictureLimits(0, 1, 1)),
}

RGB_A_STATES = (
    (SignalType.RGB, SyncMode.INTERNAL),
    (SignalType.COMPONENT, SyncMode.INTERNAL),
    (SignalType.COMPONENT, SyncMode.EXTERNAL),
)

EnumType = TypeVar("EnumType", bound=IntEnum)


def enum_or_none(enum: type[EnumType], value: int) -> EnumType | None:
    try:
        return enum(value)
    except ValueError:
        return None


def input_status(data: bytes) -> InputStatus:
    return InputStatus(enum_or_none(Input, data[1]), data[1])


def remote_status(data: bytes) -> RemoteStatus:
    return RemoteStatus(enum_or_none(RemoteMode, data[0]), data[0])


def switch_write(selector: int, enabled: bool) -> bytes:
    return bytes((0x29 if enabled else 0x2A, selector))


def _rgb_channel(nibble: int) -> RGBChannel:
    signal = nibble >> 2
    sync = nibble & 3
    return RGBChannel(enum_or_none(SignalType, signal), enum_or_none(SyncMode, sync), signal, sync)


def rgb_configuration(data: bytes) -> RGBConfiguration:
    raw = data[1]
    return RGBConfiguration(_rgb_channel(raw & 0x0F), _rgb_channel(raw >> 4), raw)


def picture_settings(frame: Frame) -> PictureSettings:
    if len(frame.data) != 13 or frame.data[0] != 1:
        raise UnexpectedResponse("Unexpected picture register block", frame.raw)
    values = {}
    for control, (_, offset, neutral, _) in PICTURE_REGISTERS.items():
        raw = int.from_bytes(frame.data[offset:offset + 2], "big")
        steps, remainder = divmod(raw - neutral, 16)
        values[control.value] = PictureValue(raw, steps if remainder == 0 else None)
    return PictureSettings(**values)


def relative_write(control: PictureControl, delta: int) -> bytes:
    selector, _, _, limits = PICTURE_REGISTERS[control]
    if type(delta) is not int or not 0 < abs(delta) <= limits.max_step:
        raise ValueError(f"Unsupported relative step for {control.value}: {delta!r}")
    encoded = (delta * 16) & 0x0FFF
    return bytes((0x47, selector)) + encoded.to_bytes(2, "big")
