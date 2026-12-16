# Python API

Install the `pvm-1953md-serial` distribution and import `sony_pvm`. `PVM1953MD` accepts a port, a response `timeout` in seconds, and a `write_timeout` in seconds for pyserial. Both default to one second. An injected `sony_pvm.transport.Transport` is supported in place of a port for testing.

| Method | Result |
| --- | --- |
| `open()`, `close()` or `with PVM1953MD(...)` | Manage the connection |
| `get_status()` | Remote, input and switch snapshots with separate timestamps |
| `get_input()`, `set_input(Input.RGB_A)` | Serial selection with the raw input code available |
| `get_remote_status()` | Raw remote code and a known `RemoteMode`, when available |
| `get_switches()`, `set_tally(True)`, `set_scan_mode(ScanMode.NORMAL)` | Raw switch flags or a verified serial change |
| `get_rgb_configuration()`, `set_rgb_a_configuration(SignalType.COMPONENT, SyncMode.INTERNAL)` | Decoded fields and raw configuration byte |
| `get_picture_settings()` | All six `PictureValue` readings with raw words and integer steps |
| `set_picture(PictureControl.BRIGHTNESS, -20)` | A readback-verified integer target |
| `set_chroma()`, `set_phase()`, `set_brightness()`, `set_aperture()`, `set_contrast()`, `set_volume()` | Per-parameter forms of `set_picture()` |
| `PVM1953MD.capabilities` | Static model capability metadata and write bounds without opening a port |

## State and errors

`Observation[T]` holds a decoded `value`, the complete `raw_packet` and an `observed_at` UTC timestamp. Unknown enum values use `None` alongside their raw byte or bit field. Picture values retain their raw word regardless of alignment. Callers can consider a snapshot stale after a time limit, physical change, connection loss or uncertain operation. The driver makes fresh serial reads on demand and keeps no state cache.

`Change[T]` holds the `requested` target, `serially_reported` observation, `acknowledgements_complete` and `physically_verified`. The last field is `None` because independent visual or instrument observations belong to the operator or host application. `acknowledgements_complete=False` means the final target was verified in a serial readback despite at least one uncertain ACK. It is true for an already-satisfied request with no writes.

- `TransportError`, `ResponseTimeout`, `ChecksumError` and `UnexpectedResponse` describe transport and reply failures. Malformed response exceptions expose the relevant raw bytes when available.
- `NegativeAcknowledgement` exposes the request payload, response frame and raw error code.
- `UnsupportedValue` means the target or starting state is outside the tested software policy.
- `VerificationError` carries an acknowledged write's mismatching observation and expected value.
- `UncertainWriteError` carries the target, write payload, any reconciliation observation and the original write error when available. Query fresh state before deciding whether to attempt another write.

The client's lock spans each logical transaction, including read–modify–write, reconciliation and multi-step operations. Individual operations may leave a partial state when the monitor fails partway through. Use one client per physical port and decide how to present or recover partial changes at the application layer.

## Diagnostics

Set the `sony_pvm.client` logger to DEBUG and read the structured `direction` and `packet_hex` fields. The CLI's `--verbose` option renders these packets to stderr. The diagnostic inquiry API and CLI are read-only.

```python
from sony_pvm.diagnostics import ExperimentalInquiry, inquire

frame = inquire(monitor, ExperimentalInquiry.STATUS_ALL).value
print(frame.raw.hex(" "))
```

```sh
sony-pvm --port /dev/ttyUSB0 --json diagnostic status-all
```

## RackIO integration

Keep the driver independent and declare it as a RackIO dependency once a package version or pinned Git revision is available through RackIO's install process. Store the configured serial port in the device instance configuration. Give one RackIO device instance exclusive ownership of one `PVM1953MD` and run blocking calls in its device worker. Use capability bounds for UI controls. Publish requested state and timestamped serial readback separately. On disconnect or `UncertainWriteError`, mark the affected reading stale and reconcile with a fresh inquiry. Any independent physical confirmation belongs in a separate field.

For example, a RackIO adapter could map input, tally and scan directly to the production setters, use periodic fresh `get_status()` reads, and enable picture controls after the driver passes a hardware smoke test on the deployment unit.
