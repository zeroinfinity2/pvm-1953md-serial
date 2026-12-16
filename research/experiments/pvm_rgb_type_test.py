#!/usr/bin/env python3
"""PVM-1953MD experimental RGB A signal-type write/readback test."""
import json
import time
from datetime import datetime
from pathlib import Path

PORT = "<redacted-serial-port>"
BASELINE = 0x69
TEST = 0x65
log = {"model": "PVM-1953MD", "port": PORT, "events": []}

def packet(command):
    payload = b"\x01\x41" + bytes.fromhex(command)
    body = bytes([len(payload)]) + payload
    return b"\x02" + body + bytes([(-sum(body)) & 255])

def exchange(ser, command):
    tx = packet(command)
    ser.reset_input_buffer()
    ser.write(tx)
    ser.flush()
    rx = ser.read(1)
    if rx == b"\x02":
        count = ser.read(1)
        rx += count
        if count:
            rx += ser.read(count[0] + 1)
    valid = (len(rx) >= 6 and rx[0] == 2 and len(rx) == rx[1] + 3
             and rx[2:4] == b"\x41\x01" and sum(rx[1:]) % 256 == 0)
    event = {"command": command, "tx": tx.hex(" ").upper(),
             "rx": rx.hex(" ").upper(), "valid": valid}
    log["events"].append(event)
    print("TX:", event["tx"], " RX:", event["rx"] or "TIMEOUT")
    time.sleep(0.1)
    if not valid:
        raise RuntimeError("Invalid or missing response")
    return rx[4], rx[5:-1]

def sense(ser, command, reply, length):
    code, data = exchange(ser, command)
    if code != reply or len(data) != length:
        raise RuntimeError(f"Unexpected reply {code:02X}: {data.hex()}")
    return data

def config(ser):
    data = sense(ser, "6D 10", 0x7D, 2)
    if data[0] != 0x10:
        raise RuntimeError("Unexpected RGB selector")
    print(f"RGB configuration: 0x{data[1]:02X}")
    return data[1]

def write_config(ser, value):
    code, data = exchange(ser, f"2F {value:02X}")
    print("ACK" if code == 4 and not data else f"Unexpected reply: {code:02X}")
    return code == 4 and not data

def observation(prompt):
    log["events"].append({"observation": input(prompt)})

def main():
    import serial
    log["started"] = datetime.now().astimezone().isoformat()
    try:
        with serial.Serial(PORT, baudrate=9600, bytesize=8,
                           parity=serial.PARITY_EVEN, stopbits=1,
                           timeout=0.75, write_timeout=1, rtscts=False,
                           xonxoff=False, dsrdtr=False) as ser:
            ser.rts = True
            time.sleep(0.25)
            remote = sense(ser, "6E", 0x7E, 1)
            original = config(ser)
            if remote != b"\x12" or original != BASELINE:
                print("Unexpected baseline or remote mode. No writes sent.")
                return
            print("Expected physical baseline: A COMP/INT, B RGB/EXT.")
            observation("Record actual menu settings and active input: ")
            if input("Type TEST only if A is COMP/INT, B is RGB/EXT, and RGB B is physically selected: ") != "TEST":
                print("Cancelled. No writes sent.")
                return
            print("Changing only RGB A from Component to RGB; both sync fields and RGB B are unchanged.")
            try:
                ack = write_config(ser, TEST)
                time.sleep(0.5)
                actual = config(ser)
                print("Expected 0x65:", actual == TEST, "ACK:", ack)
                observation("Record actual A and B menu settings (expected A RGB/INT, B RGB/EXT): ")
            finally:
                print("Restoring original serial configuration 0x69...")
                try:
                    # Restore even if the test write or readback failed.
                    restore_ack = write_config(ser, original)
                    log["restore_ack"] = restore_ack
                    time.sleep(0.5)
                    restored = config(ser)
                    log["restored"] = restored == original
                    if not log["restored"]:
                        print("RESTORATION NOT VERIFIED. Restore A COMP/INT manually.")
                    print("Serial restoration verified:", log["restored"])
                except (Exception, KeyboardInterrupt) as exc:
                    log["restored"] = False
                    log["restore_error"] = str(exc)
                    print("RESTORATION NOT VERIFIED. Check the monitor manually.")
            observation("Record restored physical A and B settings (restore manually if needed): ")
    except (Exception, KeyboardInterrupt) as exc:
        log["error"] = repr(exc)
        print("Test stopped:", repr(exc))
    finally:
        path = Path(f"pvm_rgb_type_test_{datetime.now():%Y%m%d_%H%M%S}.json")
        path.write_text(json.dumps(log, indent=2))
        print("Log saved:", path)

if __name__ == "__main__":
    main()
