"""Public enums, serial observations and write results."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum, StrEnum
from typing import Generic, TypeVar


class Input(IntEnum):
    LINE_A = 0x00
    LINE_B = 0x20
    RGB_A = 0x40
    RGB_B = 0x60


class ScanMode(StrEnum):
    NORMAL = "normal"
    OVERSCAN = "overscan"
    UNDERSCAN = "underscan"


class RemoteMode(IntEnum):
    REMOTE_AND_LOCAL = 0x12
    LOCAL = 0x22


class SignalType(IntEnum):
    RGB = 1
    COMPONENT = 2


class SyncMode(IntEnum):
    INTERNAL = 1
    EXTERNAL = 2


class PictureControl(StrEnum):
    CHROMA = "chroma"
    PHASE = "phase"
    BRIGHTNESS = "brightness"
    APERTURE = "aperture"
    CONTRAST = "contrast"
    VOLUME = "volume"


@dataclass(frozen=True, slots=True)
class InputStatus:
    selected: Input | None
    code: int


@dataclass(frozen=True, slots=True)
class RemoteStatus:
    mode: RemoteMode | None
    code: int


@dataclass(frozen=True, slots=True)
class SwitchStatus:
    flags: int

    @property
    def tally(self) -> bool:
        return bool(self.flags & 0x08)

    @property
    def overscan(self) -> bool:
        return bool(self.flags & 0x04)

    @property
    def underscan(self) -> bool:
        return bool(self.flags & 0x02)

    @property
    def scan_mode(self) -> ScanMode | None:
        return {
            0: ScanMode.NORMAL,
            2: ScanMode.UNDERSCAN,
            4: ScanMode.OVERSCAN,
        }.get(self.flags & 0x06)


@dataclass(frozen=True, slots=True)
class RGBChannel:
    signal: SignalType | None
    sync: SyncMode | None
    signal_bits: int
    sync_bits: int


@dataclass(frozen=True, slots=True)
class RGBConfiguration:
    a: RGBChannel
    b: RGBChannel
    raw: int


@dataclass(frozen=True, slots=True)
class PictureValue:
    raw: int
    steps: int | None


@dataclass(frozen=True, slots=True)
class PictureSettings:
    chroma: PictureValue
    phase: PictureValue
    brightness: PictureValue
    aperture: PictureValue
    contrast: PictureValue
    volume: PictureValue

    def __getitem__(self, control: PictureControl) -> PictureValue:
        return getattr(self, control.value)


T_co = TypeVar("T_co", covariant=True)


@dataclass(frozen=True, slots=True)
class Observation(Generic[T_co]):
    """A single serial snapshot with the complete packet and UTC timestamp."""

    value: T_co
    raw_packet: bytes
    observed_at: datetime


@dataclass(frozen=True, slots=True)
class Change(Generic[T_co]):
    requested: T_co
    serially_reported: Observation[T_co]
    acknowledgements_complete: bool
    physically_verified: None = None


@dataclass(frozen=True, slots=True)
class Status:
    remote: Observation[RemoteStatus]
    input: Observation[InputStatus]
    switches: Observation[SwitchStatus]


@dataclass(frozen=True, slots=True)
class PictureLimits:
    minimum: int
    maximum: int
    max_step: int


@dataclass(frozen=True, slots=True)
class Capabilities:
    model: str
    inputs: tuple[Input, ...]
    scan_modes: tuple[ScanMode, ...]
    tally: bool
    picture_limits: tuple[tuple[PictureControl, PictureLimits], ...]
    rgb_a_write_states: tuple[tuple[SignalType, SyncMode], ...]
    rgb_b_write: bool
    geometry_write: bool
