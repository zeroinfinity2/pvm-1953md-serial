"""Errors raised by the PVM-1953MD driver."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .models import Observation
    from .protocol import Frame


class PVMError(Exception):
    """Base class for driver failures."""


class TransportError(PVMError):
    """The connection could not be opened, read, written or closed."""


class ResponseTimeout(PVMError, TimeoutError):
    """The response deadline elapsed without a complete matching frame."""


class ProtocolError(PVMError):
    """A frame or response violated the expected protocol."""

    def __init__(self, message: str, raw: bytes = b"") -> None:
        super().__init__(message)
        self.raw = raw


class ChecksumError(ProtocolError):
    """The received checksum was invalid."""


class UnexpectedResponse(ProtocolError):
    """A frame had the wrong addresses, command or data shape."""


class NegativeAcknowledgement(PVMError):
    """The monitor returned a valid NAK. Error codes are retained verbatim."""

    def __init__(self, request: bytes, response: Frame) -> None:
        self.request = request
        self.response = response
        self.code: int = response.data[0]
        super().__init__(f"PVM returned NAK 0x{self.code:02X} for {request.hex(' ')}")


class UnsupportedValue(PVMError, ValueError):
    """A requested or current value is outside the supported write policy."""


class VerificationError(PVMError):
    """A write was acknowledged but readback did not match the expected state."""

    def __init__(self, requested: object, expected: object, observed: Observation[object]):
        self.requested = requested
        self.expected = expected
        self.observed = observed
        super().__init__(f"Readback returned {observed.value!r}; expected {expected!r}")


class UncertainWriteError(PVMError):
    """The write outcome could not be confirmed through serial readback."""

    def __init__(
        self,
        requested: object,
        request: bytes,
        observed: Observation[object] | None = None,
        *,
        write_error: PVMError | None = None,
    ) -> None:
        self.requested = requested
        self.request = request
        self.observed = observed
        self.write_error = write_error
        detail = "no serial readback" if observed is None else f"readback was {observed.value!r}"
        super().__init__(f"Outcome of {request.hex(' ')} is uncertain ({detail})")
