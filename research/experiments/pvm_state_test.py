import serial
import time
import json
from datetime import datetime

PORT = "<redacted-serial-port>"

QUERIES = {
    "input_01": (0x60, 0x01),
    "input_FF": (0x60, 0xFF),
    "status_FF": (0x6D, 0xFF),
    "switch_status": (0x6D, 0x80),
    "rgb_mode": (0x6D, 0x10),
    "remote_status": (0x6E,),
}


def packet(cmd):
    payload = bytes([0x01, 0x41, *cmd])
    body = bytes([len(payload)]) + payload
    return b'\x02' + body + bytes([(-sum(body)) & 255])


def query(ser, cmd):
    ser.reset_input_buffer()
    ser.write(packet(cmd))
    ser.flush()

    start = ser.read(1)
    if start != b'\x02':
        return None

    count = ser.read(1)
    if not count:
        return None

    rx = start + count + ser.read(count[0] + 1)

    if (
        len(rx) != count[0] + 3
        or sum(rx[1:]) % 256
        or len(rx) < 6
        or rx[2:4] != b'\x41\x01'
        or rx[4] != cmd[0] + 0x10
    ):
        print("Unexpected reply:", rx.hex(" ").upper())
        return None

    return list(rx[5:-1])


def snapshot(ser):
    result = {}
    for name, cmd in QUERIES.items():
        result[name] = query(ser, cmd)
        time.sleep(0.05)
    return result


def fmt(value):
    if value is None:
        return "NO VALID REPLY"
    return bytes(value).hex(" ").upper()


steps = [
    "Baseline - leave monitor as it is",
    "Select LINE A",
    "Select LINE B",
    "Select RGB A",
    "Select RGB B",
    "Enable overscan",
    "Disable overscan",
    "Restore original input and scan mode",
]


def main():
    results = []
    try:
        with serial.Serial(
            PORT, baudrate=9600, bytesize=8,
            parity=serial.PARITY_EVEN, stopbits=1,
            timeout=0.75, write_timeout=1,
            rtscts=False, xonxoff=False, dsrdtr=False,
        ) as ser:
            ser.rts = True
            time.sleep(0.25)
            previous = None
            for step in steps:
                print("\n===", step, "===")
                choice = input(
                    "Perform action, then Enter (s = skip, q = finish); optional observation: "
                ).strip()
                if choice.lower() == "q":
                    break
                if choice.lower() == "s":
                    continue
                time.sleep(0.5)
                current = snapshot(ser)
                for name, value in current.items():
                    print(f"{name:18} {fmt(value)}")
                    if previous is not None:
                        old = previous.get(name)
                        if old != value:
                            print("  BEFORE:", fmt(old))
                            print("  AFTER: ", fmt(value))
                            if old is not None and value is not None:
                                for i, (a, b) in enumerate(zip(old, value)):
                                    if a != b:
                                        print(f"  Byte {i}: {a:02X} -> {b:02X} (XOR {a ^ b:02X})")
                results.append({"step": step, "data": current, "observation": choice})
                previous = current
    except (KeyboardInterrupt, EOFError):
        print("\nTest interrupted.")
    finally:
        filename = "pvm_state_test_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".json"
        with open(filename, "w") as f:
            json.dump(results, f, indent=2)
        print("\nLog saved:", filename)


if __name__ == "__main__":
    main()
