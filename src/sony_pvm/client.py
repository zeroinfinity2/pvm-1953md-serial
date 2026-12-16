"""Thread-safe, readback-verified control of a Sony PVM-1953MD."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timezone
from math import isfinite
from threading import RLock
from time import monotonic
from typing import TypeVar

from . import commands as cmd
from .exceptions import (
    NegativeAcknowledgement, ProtocolError, PVMError, ResponseTimeout, TransportError,
    UncertainWriteError, UnexpectedResponse, UnsupportedValue, VerificationError,
)
from .models import (
    Capabilities, Change, Input, InputStatus, Observation, PictureControl,
    PictureSettings, RGBConfiguration, RemoteStatus, ScanMode, SignalType, Status,
    SwitchStatus, SyncMode,
)
from .protocol import CONTROLLER, MONITOR, Frame, FrameReader, build_frame
from .transport import SerialTransport, Transport

LOGGER = logging.getLogger(__name__)
T = TypeVar("T")
U = TypeVar("U")


def _project(observation: Observation[T], transform: Callable[[T], U]) -> Observation[U]:
    return Observation(transform(observation.value), observation.raw_packet, observation.observed_at)


class PVM1953MD:
    """One monitor connection. Use one instance and one controller per port."""

    capabilities = Capabilities(
        "Sony PVM-1953MD", tuple(Input), tuple(ScanMode), True,
        tuple((control, register[3]) for control, register in cmd.PICTURE_REGISTERS.items()),
        cmd.RGB_A_STATES, False, False,
    )

    def __init__(
        self,
        port: str | None = None,
        *,
        timeout: float = 1.0,
        write_timeout: float = 1.0,
        transport: Transport | None = None,
    ) -> None:
        if not isfinite(timeout) or timeout <= 0 or not isfinite(write_timeout) or write_timeout <= 0:
            raise ValueError("Timeouts must be finite and greater than zero")
        if transport is None:
            if port is None:
                raise ValueError("Provide a serial port or an injected transport")
            transport = SerialTransport(port, write_timeout)
        elif port is not None:
            raise ValueError("Provide a serial port or an injected transport")
        self.timeout = timeout
        self._transport = transport
        self._lock = RLock()
        self._open = False

    def open(self) -> PVM1953MD:
        with self._lock:
            if not self._open:
                self._transport.open()
                self._open = True
        return self

    def close(self) -> None:
        with self._lock:
            if self._open:
                self._open = False
                self._transport.close()

    def __enter__(self) -> PVM1953MD:
        return self.open()

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        try:
            self.close()
        except TransportError:
            if exc_value is None:
                raise
            LOGGER.exception("Serial close failed while handling another exception")

    def _exchange(
        self, request: bytes, expected: int, *, length: int | None = None, prefix: bytes = b"",
    ) -> Frame:
        if not self._open:
            raise TransportError("Monitor connection is closed")
        raw = build_frame(MONITOR, CONTROLLER, request[0], request[1:])
        LOGGER.debug("Sending PVM packet", extra={"direction": "tx", "packet_hex": raw.hex(" ")})
        self._transport.write(raw)

        reader = FrameReader()
        deadline = monotonic() + self.timeout
        last_error: ProtocolError | None = None
        while True:
            try:
                frame = reader.pop()
                if frame is not None:
                    LOGGER.debug("Received PVM packet", extra={
                        "direction": "rx", "packet_hex": frame.raw.hex(" "),
                    })
                    if (frame.destination, frame.source) != (CONTROLLER, MONITOR):
                        raise UnexpectedResponse("Unexpected response addresses", frame.raw)
                    if frame.command == cmd.NAK and len(frame.data) == 1:
                        raise NegativeAcknowledgement(request, frame)
                    if frame.command != expected:
                        raise UnexpectedResponse(f"Expected reply 0x{expected:02X}", frame.raw)
                    if ((length is not None and len(frame.data) != length)
                            or not frame.data.startswith(prefix)):
                        raise UnexpectedResponse("Unexpected response data", frame.raw)
                    return frame
            except ProtocolError as exc:
                if last_error is None:
                    last_error = exc
                LOGGER.debug("Discarding PVM response: %s", exc, extra={
                    "direction": "rx", "packet_hex": exc.raw.hex(" "),
                })
                continue

            remaining = deadline - monotonic()
            if remaining <= 0:
                if reader.discard_incomplete_start():
                    continue
                if last_error is not None:
                    raise last_error
                raise ResponseTimeout(f"No complete reply for {request.hex(' ')}")
            reader.feed(self._transport.read(1, remaining))

    def _query(
        self,
        request: bytes,
        decode: Callable[[bytes], T],
        *,
        length: int | None = None,
        prefix: bytes = b"",
    ) -> Observation[T]:
        with self._lock:
            frame = self._exchange(request, request[0] + 0x10, length=length, prefix=prefix)
            return Observation(decode(frame.data), frame.raw, datetime.now(timezone.utc))

    def _change(
        self,
        request: bytes,
        requested: object,
        expected: T,
        readback: Callable[[], Observation[T]],
    ) -> tuple[Observation[T], bool]:
        # A positive ACK for any write looks the same. Readback confirms the result.
        if not self._open:
            raise TransportError("Monitor connection is closed")
        write_error: PVMError | None = None
        try:
            self._exchange(request, cmd.ACK, length=0)
        except (ResponseTimeout, TransportError, ProtocolError) as exc:
            write_error = exc
        try:
            observed = readback()
        except PVMError as exc:
            raise UncertainWriteError(requested, request, write_error=write_error) from exc
        if observed.value != expected:
            if write_error is not None:
                raise UncertainWriteError(
                    requested, request, observed, write_error=write_error,
                ) from write_error
            raise VerificationError(requested, expected, observed)
        return observed, write_error is None

    def get_input(self) -> Observation[InputStatus]:
        return self._query(cmd.INPUT_QUERY, cmd.input_status, length=15)

    def set_input(self, selected: Input) -> Change[Input]:
        if not isinstance(selected, Input):
            raise TypeError("selected must be an Input")
        with self._lock:
            status, acknowledged = self._change(
                bytes((0x21, 0x80, selected, 0x00)), selected, InputStatus(selected, int(selected)),
                self.get_input,
            )
            return Change(selected, _project(status, lambda value: selected), acknowledged)

    def get_remote_status(self) -> Observation[RemoteStatus]:
        return self._query(cmd.REMOTE_QUERY, cmd.remote_status, length=1)

    def get_switches(self) -> Observation[SwitchStatus]:
        return self._query(cmd.SWITCH_QUERY, lambda data: SwitchStatus(data[1]), length=2, prefix=b"\x80")

    def get_status(self) -> Status:
        with self._lock:
            return Status(self.get_remote_status(), self.get_input(), self.get_switches())

    def set_tally(self, enabled: bool) -> Change[bool]:
        if type(enabled) is not bool:
            raise TypeError("enabled must be a bool")
        with self._lock:
            status, acknowledged = self._change(
                cmd.switch_write(cmd.TALLY, enabled), enabled, enabled,
                lambda: _project(self.get_switches(), lambda value: value.tally),
            )
            return Change(enabled, status, acknowledged)

    def set_scan_mode(self, mode: ScanMode) -> Change[ScanMode]:
        if not isinstance(mode, ScanMode):
            raise TypeError("mode must be a ScanMode")
        with self._lock:
            first = cmd.OVERSCAN if mode is ScanMode.UNDERSCAN else cmd.UNDERSCAN
            opposing_active = (
                (lambda value: value.overscan)
                if first == cmd.OVERSCAN else (lambda value: value.underscan)
            )
            _, disabled_ack = self._change(
                cmd.switch_write(first, False), mode, False,
                lambda: _project(self.get_switches(), opposing_active),
            )
            second = cmd.UNDERSCAN if mode is ScanMode.UNDERSCAN else cmd.OVERSCAN
            status, final_ack = self._change(
                cmd.switch_write(second, mode is not ScanMode.NORMAL), mode, mode,
                lambda: _project(self.get_switches(), lambda value: value.scan_mode),
            )
            return Change(mode, _project(status, lambda value: mode), disabled_ack and final_ack)

    def get_rgb_configuration(self) -> Observation[RGBConfiguration]:
        return self._query(cmd.RGB_QUERY, cmd.rgb_configuration, length=2, prefix=b"\x10")

    def set_rgb_a_configuration(self, signal: SignalType, sync: SyncMode) -> Change[RGBConfiguration]:
        if not isinstance(signal, SignalType) or not isinstance(sync, SyncMode):
            raise TypeError("signal and sync must be SignalType and SyncMode")
        target = (signal, sync)
        if target not in cmd.RGB_A_STATES:
            raise UnsupportedValue("RGB A supports RGB/internal, component/internal and component/external")
        with self._lock:
            status = self.get_rgb_configuration()
            baseline = status.value.a
            current = (baseline.signal, baseline.sync)
            if current not in cmd.RGB_A_STATES:
                raise UnsupportedValue(f"RGB A source configuration is unverified: {current!r}")
            upper = status.value.raw & 0xF0
            desired = cmd.rgb_configuration(bytes((0x10, upper | signal << 2 | sync)))
            transitions = [target] if current != target else []
            if baseline.signal != signal and baseline.sync != sync:
                transitions.insert(0, (SignalType.COMPONENT, SyncMode.INTERNAL))
            acknowledgements = True
            for next_signal, next_sync in transitions:
                raw = upper | next_signal << 2 | next_sync
                expected = cmd.rgb_configuration(bytes((0x10, raw)))
                status, acknowledged = self._change(
                    bytes((0x2F, raw)), desired, expected, self.get_rgb_configuration,
                )
                acknowledgements &= acknowledged
            return Change(desired, status, acknowledgements)

    def get_picture_settings(self) -> Observation[PictureSettings]:
        with self._lock:
            frame = self._exchange(cmd.PICTURE_QUERY, 0x72, length=13, prefix=b"\x01")
            return Observation(cmd.picture_settings(frame), frame.raw, datetime.now(timezone.utc))

    def set_picture(self, control: PictureControl, target: int) -> Change[int]:
        if not isinstance(control, PictureControl):
            raise TypeError("control must be a PictureControl")
        limits = cmd.PICTURE_REGISTERS[control][3]
        if type(target) is not int or not limits.minimum <= target <= limits.maximum:
            raise UnsupportedValue(
                f"{control.value} target must be an integer in [{limits.minimum}, {limits.maximum}]",
            )

        def read_steps() -> Observation[int | None]:
            return _project(self.get_picture_settings(), lambda settings: settings[control].steps)

        with self._lock:
            state = read_steps()
            current = state.value
            if current is None or not limits.minimum <= current <= limits.maximum:
                raise UnsupportedValue(f"{control.value} starting value is outside the tested envelope")
            acknowledgements = True
            while current != target:
                waypoint = 0 if current * target < 0 else target
                delta = max(-limits.max_step, min(limits.max_step, waypoint - current))
                state, acknowledged = self._change(
                    cmd.relative_write(control, delta), target, current + delta, read_steps,
                )
                current += delta
                acknowledgements &= acknowledged
            return Change(target, _project(state, lambda value: target), acknowledgements)

    def set_chroma(self, target: int) -> Change[int]:
        return self.set_picture(PictureControl.CHROMA, target)

    def set_phase(self, target: int) -> Change[int]:
        return self.set_picture(PictureControl.PHASE, target)

    def set_brightness(self, target: int) -> Change[int]:
        return self.set_picture(PictureControl.BRIGHTNESS, target)

    def set_aperture(self, target: int) -> Change[int]:
        return self.set_picture(PictureControl.APERTURE, target)

    def set_contrast(self, target: int) -> Change[int]:
        return self.set_picture(PictureControl.CONTRAST, target)

    def set_volume(self, target: int) -> Change[int]:
        return self.set_picture(PictureControl.VOLUME, target)
