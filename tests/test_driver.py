"""Offline tests using captured packets and a stateful simulated monitor."""

import json
import threading
import time
import unittest
from collections import deque
from pathlib import Path
from unittest.mock import Mock, patch

from sony_pvm import (
    ChecksumError, Input, NegativeAcknowledgement, PictureControl, ProtocolError, PVM1953MD,
    RemoteMode, ResponseTimeout, ScanMode, SignalType, SyncMode, TransportError,
    UncertainWriteError, UnexpectedResponse, UnsupportedValue, VerificationError,
)
from sony_pvm.commands import relative_write
from sony_pvm.diagnostics import ExperimentalInquiry, inquire
from sony_pvm.protocol import FrameReader, build_frame, checksum, parse_frame
from sony_pvm.transport import SerialTransport

CAPTURES = Path(__file__).resolve().parents[1] / "research" / "captures"
NEUTRAL = bytes.fromhex("01 08 00 08 00 08 00 00 00 08 00 00 00")
ACK = bytes.fromhex("02 03 41 01 04 B7")
NAK = bytes.fromhex("02 04 41 01 05 01 B4")


def reply(command, data=b""):
    return build_frame(0x41, 0x01, command, data)


class SimulatedMonitor:
    def __init__(self):
        self.opened = False
        self.rx = bytearray()
        self.requests = []
        self.replies = deque()
        self.picture = bytearray(NEUTRAL)
        self.input = 0x60
        self.flags = 0
        self.rgb = 0x69
        self.remote = 0x12
        self.on_request = None

    def open(self):
        self.opened = True

    def close(self):
        self.opened = False

    def read(self, size, timeout):
        if not self.rx:
            time.sleep(timeout)
        data = bytes(self.rx[:size])
        del self.rx[:size]
        return data

    def write(self, raw):
        frame = parse_frame(raw)
        if (frame.destination, frame.source) != (0x01, 0x41):
            raise AssertionError("Driver sent the wrong addresses")
        request = bytes((frame.command,)) + frame.data
        self.requests.append(request)
        if self.on_request:
            self.on_request(request)
        response = self.replies.popleft() if self.replies else self.respond(request)
        self.rx.extend(response)

    def respond(self, request):
        command, *data = request
        if command == 0x6E:
            return reply(0x7E, bytes((self.remote,)))
        if request == b"\x60\x01":
            return reply(0x70, bytes((1, self.input)) + bytes(13))
        if request == b"\x6d\x80":
            return reply(0x7D, bytes((0x80, self.flags)))
        if request == b"\x6d\x10":
            return reply(0x7D, bytes((0x10, self.rgb)))
        if request == b"\x62\x01":
            return reply(0x72, bytes(self.picture))
        if command == 0x21:
            self.input = data[1]
        elif command in (0x29, 0x2A):
            mask = {0x33: 2, 0x35: 8, 0x36: 4}[data[0]]
            self.flags = self.flags | mask if command == 0x29 else self.flags & ~mask
        elif command == 0x2F:
            self.rgb = data[0]
        elif command == 0x47:
            selector, high, low = data
            offset = {1: 1, 2: 3, 4: 5, 8: 7, 16: 9, 128: 11}[selector]
            delta = high << 8 | low
            if delta >= 0x800:
                delta -= 0x1000
            raw = int.from_bytes(self.picture[offset:offset + 2], "big") + delta
            self.picture[offset:offset + 2] = raw.to_bytes(2, "big")
        else:
            raise AssertionError(f"Unexpected request: {request.hex(' ')}")
        return ACK


class ProtocolTests(unittest.TestCase):
    def test_captured_packets(self):
        records = json.loads((CAPTURES / "pvm_switch_test_20261212_215802.json").read_bytes())
        checked = 0
        for record in records:
            if "tx" not in record:
                continue
            tx = bytes.fromhex(record["tx"])
            rx = bytes.fromhex(record["rx"])
            request = bytes.fromhex(record["command"])
            self.assertEqual(tx, build_frame(0x01, 0x41, request[0], request[1:]))
            packet = parse_frame(rx)
            self.assertEqual(packet.raw, rx)
            self.assertEqual((packet.destination, packet.source), (0x41, 0x01))
            self.assertEqual(packet.command, int(record["reply"], 16))
            self.assertEqual(packet.data, bytes.fromhex(record["data"]))
            checked += 1
        self.assertGreater(checked, 10)
        self.assertEqual(checksum(bytes.fromhex("03 01 41 6E")), 0x4D)

    def test_rejects_corrupt_checksum(self):
        with self.assertRaises(ChecksumError):
            parse_frame(ACK[:-1] + b"\xb6")

    def test_length_limits(self):
        with self.assertRaises(ProtocolError):
            parse_frame(ACK[:-1])
        with self.assertRaises(ValueError):
            build_frame(1, 0x41, 0x47, bytes(253))
        self.assertEqual(len(build_frame(1, 0x41, 0x47, bytes(252))), 258)

    def test_fragmentation_noise_and_embedded_stx(self):
        reader = FrameReader()
        raw = reply(0x7D, b"\x80\x02")
        for chunk in (b"junk", raw[:2], raw[2:6], raw[6:7]):
            reader.feed(chunk)
            self.assertIsNone(reader.pop())
        reader.feed(raw[7:] + ACK)
        self.assertEqual(reader.pop().data, b"\x80\x02")
        self.assertEqual(reader.pop().command, 4)

    def test_signed_relative_encoding(self):
        for delta, encoding in {1: "00 10", -1: "0F F0", 20: "01 40", -20: "0E C0"}.items():
            self.assertEqual(
                relative_write(PictureControl.BRIGHTNESS, delta),
                b"\x47\x04" + bytes.fromhex(encoding),
            )
        for invalid in (True, 0, 21, -21, 0.5):
            with self.assertRaises(ValueError):
                relative_write(PictureControl.BRIGHTNESS, invalid)


class DriverTests(unittest.TestCase):
    def setUp(self):
        self.fake = SimulatedMonitor()
        self.client = PVM1953MD(transport=self.fake, timeout=0.02).open()
        self.addCleanup(self.client.close)

    def test_context_and_closed_error(self):
        self.client.close()
        with self.assertRaises(TransportError):
            self.client.set_input(Input.LINE_A)
        with self.client as opened:
            self.assertIs(opened, self.client)
            self.assertTrue(self.fake.opened)
        self.assertFalse(self.fake.opened)

    def test_remote_unknown_is_preserved(self):
        self.assertEqual(self.client.get_status().remote.value.mode, RemoteMode.REMOTE_AND_LOCAL)
        self.fake.remote = 0x22
        self.assertEqual(self.client.get_remote_status().value.mode, RemoteMode.LOCAL)
        self.fake.remote = 0x81
        self.assertIsNone(self.client.get_remote_status().value.mode)
        self.assertEqual(self.client.get_remote_status().value.code, 0x81)

    def test_wrong_address_then_matching_frame(self):
        self.fake.replies.append(build_frame(0x01, 0x41, 0x7E, b"\x22") + reply(0x7E, b"\x12"))
        self.assertEqual(self.client.get_remote_status().value.code, 0x12)

    def test_wrong_addresses_only(self):
        self.fake.replies.append(build_frame(0x01, 0x41, 0x7E, b"\x12"))
        with self.assertRaises(UnexpectedResponse):
            self.client.get_remote_status()

    def test_bad_checksum_then_valid_frame(self):
        good = reply(0x7E, b"\x12")
        self.fake.replies.append(good[:-1] + b"\x00" + good)
        self.assertEqual(self.client.get_remote_status().value.code, 0x12)

    def test_bad_checksum_only(self):
        self.fake.replies.append(bytes.fromhex("02 04 41 01 7E 12 FF"))
        with self.assertRaises(ChecksumError):
            self.client.get_remote_status()

    def test_length_corruption_can_recover_at_deadline(self):
        self.fake.replies.append(b"\x02\xfe\x41" + reply(0x7E, b"\x12"))
        self.assertEqual(self.client.get_remote_status().value.code, 0x12)

    def test_response_must_match_query_selector(self):
        self.fake.replies.append(ACK + reply(0x7D, b"\x10\x69") + reply(0x7D, b"\x80\x08"))
        self.assertTrue(self.client.get_switches().value.tally)

    def test_truncated_frame_times_out(self):
        self.fake.replies.append(reply(0x7E, b"\x12")[:-2])
        with self.assertRaises(ResponseTimeout):
            self.client.get_remote_status()

    def test_nak_preserves_request_frame_and_error(self):
        self.fake.replies.append(NAK)
        with self.assertRaises(NegativeAcknowledgement) as error:
            self.client.set_input(Input.RGB_A)
        self.assertEqual(error.exception.code, 1)
        self.assertEqual(error.exception.response.raw, NAK)
        self.assertEqual(error.exception.request.hex(" "), "21 80 40 00")
        self.assertEqual(len(self.fake.requests), 1)

    def test_all_inputs_and_unknown_input(self):
        for selected in Input:
            change = self.client.set_input(selected)
            self.assertEqual(self.fake.requests[-2], bytes((0x21, 0x80, selected, 0)))
            self.assertEqual(change.requested, selected)
            self.assertEqual(change.serially_reported.value, selected)
            self.assertIsNone(change.physically_verified)
        self.fake.input = 0xA0
        self.assertIsNone(self.client.get_input().value.selected)
        self.assertEqual(self.client.get_input().value.code, 0xA0)

    def test_scan_disables_opposing_mode_and_preserves_tally(self):
        self.fake.flags = 0x0E
        self.assertIsNone(self.client.get_switches().value.scan_mode)
        self.fake.requests.clear()
        for mode in (ScanMode.OVERSCAN, ScanMode.UNDERSCAN, ScanMode.NORMAL):
            self.assertEqual(self.client.set_scan_mode(mode).serially_reported.value, mode)
            self.assertTrue(self.client.get_switches().value.tally)
        self.assertEqual(
            [req.hex(" ") for req in self.fake.requests if req[0] in (0x29, 0x2A)],
            ["2a 33", "29 36", "2a 36", "29 33", "2a 33", "2a 36"],
        )
        self.assertFalse(self.client.set_tally(False).serially_reported.value)

    def test_scan_stops_if_disable_did_not_take_effect(self):
        self.fake.flags = 0x02
        self.fake.replies.append(ACK)
        with self.assertRaises(VerificationError):
            self.client.set_scan_mode(ScanMode.OVERSCAN)
        self.assertEqual(self.fake.requests, [b"\x2a\x33", b"\x6d\x80"])

    def test_rgb_a_transitions_preserve_rgb_b_bits(self):
        self.fake.rgb = 0xE5
        self.assertIsNone(self.client.get_rgb_configuration().value.b.signal)
        result = self.client.set_rgb_a_configuration(SignalType.COMPONENT, SyncMode.EXTERNAL)
        self.assertEqual(result.serially_reported.value.raw, 0xEA)
        self.assertEqual(result.serially_reported.value.b.signal_bits, 3)
        self.assertEqual(
            [request.hex() for request in self.fake.requests if request[0] == 0x2F],
            ["2fe9", "2fea"],
        )

    def test_rgb_a_unverified_values_fail_without_writing(self):
        with self.assertRaises(UnsupportedValue):
            self.client.set_rgb_a_configuration(SignalType.RGB, SyncMode.EXTERNAL)
        self.fake.rgb = 0x60
        with self.assertRaises(UnsupportedValue):
            self.client.set_rgb_a_configuration(SignalType.RGB, SyncMode.INTERNAL)
        self.assertEqual(self.fake.requests, [b"\x6d\x10"])

    def test_picture_decode_neutral_signed_and_unaligned(self):
        picture = self.client.get_picture_settings().value
        self.assertEqual(picture.chroma.raw, 0x0800)
        self.assertEqual(picture.aperture.raw, 0)
        self.assertEqual(picture.volume.raw, 0)
        self.fake.picture[5:7] = bytes.fromhex("07 F0")
        self.fake.picture[7:9] = bytes.fromhex("00 01")
        picture = self.client.get_picture_settings().value
        self.assertEqual(picture.brightness.steps, -1)
        self.assertEqual(picture.aperture.raw, 1)
        self.assertIsNone(picture.aperture.steps)

    def test_all_picture_selectors_and_readback(self):
        for control, selector in zip(PictureControl, (1, 2, 4, 8, 16, 128), strict=True):
            after = self.client.set_picture(control, 1)
            self.assertEqual(after.serially_reported.value, 1)
            self.assertEqual(self.fake.requests[-2], bytes((0x47, selector, 0, 16)))
            self.assertEqual(self.client.set_picture(control, 0).serially_reported.value, 0)
            self.assertEqual(self.fake.requests[-2], bytes((0x47, selector, 15, 240)))

    def test_brightness_crosses_neutral_with_verified_steps(self):
        self.assertEqual(self.client.set_brightness(-20).serially_reported.value, -20)
        self.assertEqual(self.client.set_brightness(1).serially_reported.value, 1)
        self.assertEqual(
            [request.hex() for request in self.fake.requests if request[0] == 0x47],
            ["47040ec0", "47040140", "47040010"],
        )

    def test_picture_noop_and_limits(self):
        self.assertTrue(self.client.set_brightness(0).acknowledgements_complete)
        self.assertEqual(self.fake.requests, [b"\x62\x01"])
        for control, value in ((PictureControl.VOLUME, -1), (PictureControl.CONTRAST, 5),
                               (PictureControl.BRIGHTNESS, -21), (PictureControl.PHASE, True)):
            with self.assertRaises(UnsupportedValue):
                self.client.set_picture(control, value)
        self.assertEqual(len(self.fake.requests), 1)

    def test_ack_without_effect_is_a_verification_error(self):
        self.fake.replies.extend((reply(0x72, NEUTRAL), ACK))
        with self.assertRaises(VerificationError) as error:
            self.client.set_brightness(-1)
        self.assertEqual(error.exception.observed.value, 0)

    def test_missing_ack_success_after_readback_without_retry(self):
        real_response = self.fake.respond

        def drop_ack(request):
            response = real_response(request)
            return b"" if request[0] == 0x47 else response

        with patch.object(self.fake, "respond", side_effect=drop_ack):
            result = self.client.set_brightness(-1)
        self.assertEqual(result.serially_reported.value, -1)
        self.assertFalse(result.acknowledgements_complete)
        self.assertEqual(self.fake.requests, [b"\x62\x01", b"\x47\x04\x0f\xf0", b"\x62\x01"])

    def test_lost_write_no_retry_when_readback_is_unchanged(self):
        self.fake.replies.extend((reply(0x72, NEUTRAL), b""))
        with self.assertRaises(UncertainWriteError) as error:
            self.client.set_brightness(-1)
        self.assertEqual(error.exception.observed.value, 0)
        self.assertIsInstance(error.exception.write_error, ResponseTimeout)
        self.assertEqual(len(self.fake.requests), 3)

    def test_received_ack_but_lost_readback(self):
        self.fake.replies.extend((reply(0x72, NEUTRAL), ACK, b""))
        with self.assertRaises(UncertainWriteError) as error:
            self.client.set_brightness(-1)
        self.assertIsNone(error.exception.observed)
        self.assertIsNone(error.exception.write_error)
        self.assertIsInstance(error.exception.__cause__, ResponseTimeout)
        self.assertEqual(len(self.fake.requests), 3)

    def test_read_only_experimental_inquiry_retains_complete_frame(self):
        raw = reply(0x7B, b"2222")
        self.fake.replies.append(raw)
        response = inquire(self.client, ExperimentalInquiry.REPLY_7B)
        self.assertEqual(response.value.data, b"2222")
        self.assertEqual(response.raw_packet, raw)

    def test_picture_transactions_never_interleave(self):
        entered = threading.Event()
        release = threading.Event()
        second_started = threading.Event()
        results = []
        errors = []

        def wait_on_first_request(request):
            if len(self.fake.requests) == 1:
                entered.set()
                if not release.wait(2):
                    raise AssertionError("Test did not release the first transaction")

        def apply(target, started=None):
            if started is not None:
                started.set()
            try:
                results.append(self.client.set_brightness(target).serially_reported.value)
            except Exception as exc:
                errors.append(exc)

        self.fake.on_request = wait_on_first_request
        threads = [threading.Thread(target=apply, args=(-1,)),
                   threading.Thread(target=apply, args=(-2, second_started))]
        threads[0].start()
        try:
            self.assertTrue(entered.wait(2))
            threads[1].start()
            self.assertTrue(second_started.wait(2))
            self.assertEqual(self.fake.requests, [b"\x62\x01"])
        finally:
            release.set()
            for worker in threads:
                if worker.ident is not None:
                    worker.join(2)
        self.assertFalse(any(worker.is_alive() for worker in threads))
        self.assertFalse(errors)
        self.assertEqual(results, [-1, -2])
        self.assertEqual(self.fake.requests, [
            b"\x62\x01", b"\x47\x04\x0f\xf0", b"\x62\x01",
            b"\x62\x01", b"\x47\x04\x0f\xf0", b"\x62\x01",
        ])


class SerialTransportTests(unittest.TestCase):
    def test_pyserial_configuration_and_partial_write(self):
        import serial

        connection = Mock()
        connection.write.return_value = 2
        transport = SerialTransport("test-port", 0.5)
        with patch("serial.Serial", return_value=connection) as create:
            transport.open()
        create.assert_called_once_with(
            baudrate=9600, bytesize=8, parity=serial.PARITY_EVEN, stopbits=1,
            xonxoff=False, rtscts=False, dsrdtr=False, timeout=0.02, write_timeout=0.5,
        )
        self.assertEqual(connection.port, "test-port")
        self.assertTrue(connection.rts)
        connection.open.assert_called_once_with()
        connection.reset_input_buffer.assert_called_once_with()
        with self.assertRaises(TransportError):
            transport.write(b"123")
        transport.close()
        connection.close.assert_called_once_with()
