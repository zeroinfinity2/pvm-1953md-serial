"""Serial I/O with the verified port settings and an offline test seam."""

from __future__ import annotations

from typing import Protocol

from .exceptions import TransportError

READ_POLL_SECONDS = 0.02


class Transport(Protocol):
    """A synchronous byte stream. Empty reads may occur before the deadline."""

    def open(self) -> None: ...
    def close(self) -> None: ...
    def write(self, data: bytes) -> None: ...
    def read(self, size: int, timeout: float) -> bytes: ...


class SerialTransport:
    def __init__(self, port: str, write_timeout: float) -> None:
        self.port = port
        self.write_timeout = write_timeout
        self._serial = None

    def open(self) -> None:
        try:
            import serial
        except ImportError as exc:
            raise TransportError("Install pyserial to open an RS-232 port") from exc
        connection = None
        try:
            connection = serial.Serial(
                baudrate=9600,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_EVEN,
                stopbits=serial.STOPBITS_ONE,
                xonxoff=False,
                rtscts=False,
                dsrdtr=False,
                timeout=READ_POLL_SECONDS,
                write_timeout=self.write_timeout,
            )
            connection.port = self.port
            connection.rts = True
            connection.open()
            connection.reset_input_buffer()
        except (OSError, ValueError) as exc:
            if connection is not None:
                try:
                    connection.close()
                except OSError:
                    pass
            raise TransportError(f"Could not open serial port {self.port!r}") from exc
        self._serial = connection

    def close(self) -> None:
        connection, self._serial = self._serial, None
        if connection is not None:
            try:
                connection.close()
            except OSError as exc:
                raise TransportError("Could not close serial port") from exc

    def write(self, data: bytes) -> None:
        if self._serial is None:
            raise TransportError("Serial port is closed")
        try:
            written = self._serial.write(data)
        except OSError as exc:
            raise TransportError("Serial write failed") from exc
        if written != len(data):
            raise TransportError(f"Serial write sent {written} of {len(data)} bytes")

    def read(self, size: int, timeout: float) -> bytes:
        if self._serial is None:
            raise TransportError("Serial port is closed")
        try:
            poll_timeout = min(timeout, READ_POLL_SECONDS)
            if self._serial.timeout != poll_timeout:
                self._serial.timeout = poll_timeout
            return self._serial.read(size)
        except OSError as exc:
            raise TransportError("Serial read failed") from exc
