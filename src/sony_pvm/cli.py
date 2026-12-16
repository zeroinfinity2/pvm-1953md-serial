"""Command-line interface for supported controls and read-only diagnostics."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import fields, is_dataclass
from datetime import datetime
from enum import Enum
from pprint import pprint

from .client import PVM1953MD
from .diagnostics import ExperimentalInquiry, inquire
from .exceptions import PVMError
from .models import Input, PictureControl, ScanMode, SignalType, SwitchStatus, SyncMode


def _name(value: Enum) -> str:
    return value.name.lower().replace("_", "-")


def _enums(enum: type[Enum]) -> dict[str, Enum]:
    return {_name(value): value for value in enum}


def _serialize(value):
    if is_dataclass(value):
        data = {field.name: _serialize(getattr(value, field.name)) for field in fields(value)}
        if isinstance(value, SwitchStatus):
            data.update(tally=value.tally, overscan=value.overscan, underscan=value.underscan,
                        scan_mode=_serialize(value.scan_mode))
        return data
    if isinstance(value, Enum):
        return _name(value)
    if isinstance(value, bytes):
        return value.hex(" ").upper()
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (tuple, list)):
        return [_serialize(item) for item in value]
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Control a Sony PVM-1953MD")
    parser.add_argument("--port", help="Serial device, for example COM3 or /dev/ttyUSB0")
    parser.add_argument("--timeout", type=float, default=1.0, help="Reply timeout in seconds")
    parser.add_argument("--write-timeout", type=float, default=1.0, help="Write timeout in seconds")
    parser.add_argument("--json", action="store_true", help="Emit JSON")
    parser.add_argument("--verbose", action="store_true", help="Log hexadecimal packets to stderr")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("status", "capabilities"):
        sub.add_parser(command)
    sub.add_parser("input").add_argument("input", choices=("get", *_enums(Input)))
    sub.add_parser("tally").add_argument("tally", choices=("on", "off"))
    sub.add_parser("scan").add_argument("scan", choices=("get", *_enums(ScanMode)))
    picture = sub.add_parser("picture").add_subparsers(dest="picture", required=True)
    picture.add_parser("get")
    change = picture.add_parser("set")
    change.add_argument("control", choices=_enums(PictureControl))
    change.add_argument("target", type=int)
    rgb = sub.add_parser("rgb").add_subparsers(dest="rgb", required=True)
    rgb.add_parser("get")
    rgb_a = rgb.add_parser("set-a")
    rgb_a.add_argument("signal", choices=_enums(SignalType))
    rgb_a.add_argument("sync", choices=_enums(SyncMode))
    diagnostic = sub.add_parser("diagnostic", help="Experimental, read-only research inquiries")
    diagnostic.add_argument("inquiry", choices=_enums(ExperimentalInquiry))
    return parser


def _execute(monitor: PVM1953MD, args: argparse.Namespace):
    match args.command:
        case "status":
            return monitor.get_status()
        case "input":
            return monitor.get_input() if args.input == "get" else monitor.set_input(_enums(Input)[args.input])
        case "tally":
            return monitor.set_tally(args.tally == "on")
        case "scan":
            return monitor.get_switches() if args.scan == "get" else monitor.set_scan_mode(ScanMode(args.scan))
        case "picture":
            if args.picture == "get":
                return monitor.get_picture_settings()
            return monitor.set_picture(PictureControl(args.control), args.target)
        case "rgb":
            if args.rgb == "get":
                return monitor.get_rgb_configuration()
            return monitor.set_rgb_a_configuration(
                _enums(SignalType)[args.signal], _enums(SyncMode)[args.sync],
            )
        case "diagnostic":
            return inquire(monitor, _enums(ExperimentalInquiry)[args.inquiry])
    raise AssertionError(f"Unrecognized subcommand {args.command}")


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.verbose:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(
            "%(levelname)s %(message)s %(packet_hex)s", defaults={"packet_hex": ""},
        ))
        logging.basicConfig(level=logging.DEBUG, handlers=[handler])
    try:
        if args.command == "capabilities":
            result = PVM1953MD.capabilities
        else:
            if args.port is None:
                parser.error("--port is required for monitor operations")
            with PVM1953MD(args.port, timeout=args.timeout, write_timeout=args.write_timeout) as monitor:
                result = _execute(monitor, args)
    except (PVMError, ValueError) as exc:
        error = {"type": type(exc).__name__, "message": str(exc)}
        if isinstance(exc, PVMError) and hasattr(exc, "observed"):
            error["observed"] = _serialize(exc.observed)
        print(json.dumps({"error": error}) if args.json else f"sony-pvm: {exc}", file=sys.stderr)
        return 1
    output = _serialize(result)
    if args.json:
        print(json.dumps(output))
    else:
        pprint(output, sort_dicts=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
