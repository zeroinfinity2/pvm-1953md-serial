# Serial protocol

All byte values in this document are hexadecimal. The [hardware experiments](../research/evidence-index.md) used 9600 baud, eight data bits, even parity and one stop bit. Software, RTS/CTS and DSR/DTR flow control were disabled. Host RTS was asserted separately.

## Frame

```text
Request   02 LENGTH 01 41 COMMAND [DATA...]  CHECKSUM
Response  02 LENGTH 41 01 RESPONSE [DATA...] CHECKSUM
```

The payload begins with destination and source addresses and ends at the command or final data byte. The monitor address is `01` and the host address is `41`. The length byte counts the payload, with a minimum of three. Total transmitted length is `LENGTH + 3`. A checksum makes the sum of all bytes from LENGTH through CHECKSUM equal to zero modulo 256.

```python
checksum = (-sum(length_and_payload)) & 0xFF
```

Recorded packets

| Meaning | Direction | Wire bytes |
| --- | --- | --- |
| Remote inquiry | TX | `02 03 01 41 6E 4D` |
| REMOTE & LOCAL | RX | `02 04 41 01 7E 12 2A` |
| ACK | RX | `02 03 41 01 04 B7` |
| NAK with error byte `01` | RX | `02 04 41 01 05 01 B4` |
| NAK with error byte `00` | RX | `02 04 41 01 05 00 B5` |

Sources for the recorded packets include the [switch test](../research/captures/pvm_switch_test_20261212_215802.json), [brightness test](../research/captures/pvm_brightness_test_20261216_143118.json) and [picture controls test](../research/captures/pvm_picture_controls_test_20261216_150709.json).

## Transaction handling

The driver checks lengths, checksums, addresses, reply command and known selectors or data lengths. It handles fragmented frames and discards mismatches within the response deadline. A byte equal to STX can occur inside a payload. The parser uses the declared length and checksum to identify frames.

ACK has command `04` with no data. NAK has command `05` and one error byte. The driver preserves the error byte, including `00`. ACK and NAK carry no request ID. Operate one controller per physical port and keep requests sequential. A delayed response to an identical command can be indistinguishable from a fresh one.

After an uncertain write the driver issues a read-only inquiry. It confirms success only if that readback agrees with the expected state. A relative write is never resent automatically. See [state and errors](api.md#state-and-errors).
