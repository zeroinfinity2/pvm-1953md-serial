# Sony PVM-1953MD RS-232

A Python library and command-line tool for controlling the Sony PVM-1953MD professional CRT over its external RS-232C port. The project preserves the experiments behind the driver because the model-specific Sony *Interface Manual for Programmers* has been difficult to locate.

| Capability | Coverage |
| --- | --- |
| Video input | Select LINE A, LINE B, RGB A, or RGB B and read the serial selection |
| Tally and scan | Switch tally and select normal scan, overscan, or underscan with flag readback |
| Remote status | Read REMOTE & LOCAL and LOCAL, with raw values retained for unknown modes |
| RGB and component | Read both channel bit fields and write the tested RGB A configurations |
| Picture and audio | Read six registers and set bounded integer targets through verified relative adjustments |
| Diagnostics | Timestamped raw reply packets, packet logging, and separate read-only experimental inquiries |

Physical observations come from the supplied [experiment archive](research/README.md). Automated tests use recorded packets and a simulator. See the [evidence index](research/evidence-index.md) for coverage and confidence.

## Install

Use Python 3.11 or later. Install from the checkout with `python -m pip install .`. The runtime dependency is pyserial. Version 0.1.0 is distributed from source here.

Use an RS-232-level USB adapter and connect to the rear RS-232C port. The verified serial profile is 9600 baud, 8E1, RTS asserted and flow control disabled. Set the monitor's remote menu to **REMOTE & LOCAL** for initial testing. See the [hardware setup](docs/hardware-setup.md) for connector details and troubleshooting.

**CRT electrical hazard.** Keep the cabinet closed. The CRT contains dangerous high voltage. External serial control requires access only to the rear connectors. Refer internal service to qualified personnel. [Sony operating instructions](https://www.ifixit.com/Document/TND5KRBChBdWC6tS/Sony%20Trinitron%20Color%20Video%20Monitor%20Operators%20Manual_EN_FR_SP.pdf)

## Python

```python
from sony_pvm import Input, PVM1953MD, ScanMode

with PVM1953MD(port="/dev/ttyUSB0", timeout=1.0) as monitor:
    monitor.set_input(Input.RGB_B)
    monitor.set_scan_mode(ScanMode.NORMAL)
    monitor.set_tally(True)

    change = monitor.set_brightness(-20)
    print(change.requested, change.serially_reported.value)

    picture = monitor.get_picture_settings()
    print(picture.value.brightness.steps, picture.raw_packet.hex(" "))

    status = monitor.get_status()
    print(status.remote.value.mode, status.input.value.selected)
```

Getters return timestamped `Observation` objects. Setters return `Change` objects with the request, serial readback and ACK information. Physical verification needs an independent observation. Readbacks can become stale, and serial input or picture state can differ from the state set through local controls. See the [Python API](docs/api.md) for options, exceptions and integration details.

## Command line

```sh
sony-pvm --port /dev/ttyUSB0 status
sony-pvm --port /dev/ttyUSB0 input rgb-b
sony-pvm --port /dev/ttyUSB0 tally on
sony-pvm --port /dev/ttyUSB0 scan normal
sony-pvm --port /dev/ttyUSB0 picture get
sony-pvm --port /dev/ttyUSB0 picture set brightness -20
sony-pvm --port /dev/ttyUSB0 rgb set-a component internal
sony-pvm --port COM3 --json status
sony-pvm --json capabilities
```

Pass global options before the subcommand. Use `--verbose` for packet logs on stderr. Machine-readable success results go to stdout. Errors go to stderr and exit with a nonzero status.

## Scope and research

Brightness writes are limited to −20 through +1. Other picture and audio targets are limited to 0 through 1 in this release. RGB B writes, direct absolute picture writes, and serial geometry control remain unresolved. Other Sony PVM models require their own testing. See the [known limitations](docs/known-limitations.md), [compatibility and Sony references](docs/compatibility.md), and [research notes](docs/research-notes.md).

- [Serial framing and replies](docs/protocol.md)
- [Command reference](docs/command-reference.md)
- [Picture and audio register behavior](docs/picture-controls.md)
- [Evidence index and confidence labels](research/evidence-index.md)
- [Contributing and running offline tests](CONTRIBUTING.md)

The original library and project documentation are MIT-licensed. The [research archive](research/README.md) records the provenance and separate rights status of the supplied evidence. Sony and Trinitron are Sony trademarks. This is an independent project.
