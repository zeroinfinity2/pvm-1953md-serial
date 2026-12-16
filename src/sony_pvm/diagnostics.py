"""Read-only research inquiries with unresolved or incomplete semantics."""

from datetime import datetime, timezone
from enum import Enum

from .client import PVM1953MD
from .models import Observation
from .protocol import Frame


class ExperimentalInquiry(Enum):
    INPUT_03 = bytes.fromhex("60 03")
    INPUT_ALL = bytes.fromhex("60 FF")
    LEVEL_04 = bytes.fromhex("61 04")
    REPLY_7B = bytes.fromhex("6B")
    REPLY_7B_95 = bytes.fromhex("6B 95")
    REPLY_7C = bytes.fromhex("6C")
    STATUS_11 = bytes.fromhex("6D 11")
    STATUS_ALL = bytes.fromhex("6D FF")


def inquire(monitor: PVM1953MD, inquiry: ExperimentalInquiry) -> Observation[Frame]:
    """Return the complete matching frame without decoding its data."""
    if not isinstance(inquiry, ExperimentalInquiry):
        raise TypeError("inquiry must be an ExperimentalInquiry")
    with monitor._lock:
        request = inquiry.value
        frame = monitor._exchange(request, request[0] + 0x10)
        return Observation(frame, frame.raw, datetime.now(timezone.utc))
