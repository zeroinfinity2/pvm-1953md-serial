"""Binary framing for monitor address 41 and controller address 01."""

from __future__ import annotations

from dataclasses import dataclass

from .exceptions import ChecksumError, ProtocolError

STX = 0x02
MONITOR = 0x01
CONTROLLER = 0x41


def checksum(length_and_payload: bytes) -> int:
    return (-sum(length_and_payload)) & 0xFF


def build_frame(destination: int, source: int, command: int, data: bytes = b"") -> bytes:
    payload = bytes((destination, source, command)) + data
    if len(payload) > 255:
        raise ValueError("Payload exceeds the one-byte frame length")
    body = bytes((len(payload),)) + payload
    return bytes((STX,)) + body + bytes((checksum(body),))


@dataclass(frozen=True, slots=True)
class Frame:
    destination: int
    source: int
    command: int
    data: bytes
    raw: bytes


def parse_frame(raw: bytes) -> Frame:
    if len(raw) < 6 or raw[0] != STX or raw[1] + 3 != len(raw):
        raise ProtocolError("Invalid frame marker or length", raw)
    if sum(raw[1:]) & 0xFF:
        raise ChecksumError("Invalid frame checksum", raw)
    return Frame(raw[2], raw[3], raw[4], raw[5:-1], raw)


class FrameReader:
    """Read an arbitrary sequence of fragmented or concatenated frames."""

    def __init__(self) -> None:
        self.buffer = bytearray()

    def feed(self, chunk: bytes) -> None:
        self.buffer.extend(chunk)

    def discard_incomplete_start(self) -> bool:
        """At the deadline, look for a complete frame after a truncated one."""
        if self.buffer.find(STX, 1) < 0:
            return False
        del self.buffer[0]
        return True

    def pop(self) -> Frame | None:
        start = self.buffer.find(STX)
        if start < 0:
            self.buffer.clear()
            return None
        del self.buffer[:start]
        if len(self.buffer) < 2:
            return None
        size = self.buffer[1] + 3
        if size < 6:
            bad = bytes(self.buffer[:2])
            del self.buffer[0]
            raise ProtocolError("Frame payload is shorter than its header", bad)
        if len(self.buffer) < size:
            return None
        raw = bytes(self.buffer[:size])
        try:
            frame = parse_frame(raw)
        except ChecksumError:
            # The candidate's length may be corrupt. Search again for STX.
            del self.buffer[0]
            raise
        del self.buffer[:size]
        return frame
