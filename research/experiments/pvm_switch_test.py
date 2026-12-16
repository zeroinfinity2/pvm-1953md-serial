import serial
import time
import json
from datetime import datetime

PORT = "<redacted-serial-port>"

COMMANDS = {
    "1": ("Tally ON",       "29 35"),
    "2": ("Tally OFF",      "2A 35"),
    "3": ("Overscan ON",    "29 36"),
    "4": ("Overscan OFF",   "2A 36"),
    "5": ("Underscan ON",   "29 33"),
    "6": ("Underscan OFF",  "2A 33"),
}

log = []

def packet(command):
    payload = b"\x01\x41" + bytes.fromhex(command)
    body = bytes([len(payload)]) + payload
    return b"\x02" + body + bytes([(-sum(body)) & 255])

def exchange(ser, name, command):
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

    valid = (
        len(rx) >= 6
        and rx[0] == 2
        and len(rx) == rx[1] + 3
        and sum(rx[1:]) % 256 == 0
        and rx[2:4] == b"\x41\x01"
    )

    print(f"\n{name}")
    print("TX:", tx.hex(" ").upper())
    print("RX:", rx.hex(" ").upper() or "TIMEOUT")
    print("Valid:", valid)

    result = {
        "name": name,
        "command": command,
        "tx": tx.hex(" ").upper(),
        "rx": rx.hex(" ").upper(),
        "valid": valid
    }

    if valid:
        reply = rx[4]
        data = rx[5:-1]

        result["reply"] = f"{reply:02X}"
        result["data"] = data.hex(" ").upper()

        if reply == 4:
            print("ACK")
        elif reply == 5:
            print("NAK")
        else:
            print("Data:", result["data"])

    log.append(result)
    time.sleep(0.1)
    return result

def snapshot(ser):
    exchange(ser, "Remote status", "6E")
    exchange(ser, "Input status", "60 01")
    r = exchange(ser, "Switch status", "6D 80")
    exchange(ser, "Extended status", "6D FF")

    if r.get("reply") == "7D":
        data = bytes.fromhex(r["data"])
        if len(data) == 2 and data[0] == 0x80:
            print(f"Switch bits: {data[1]:08b}")

try:
    with serial.Serial(
        PORT,
        baudrate=9600,
        bytesize=8,
        parity=serial.PARITY_EVEN,
        stopbits=1,
        timeout=0.75,
        write_timeout=1,
        rtscts=False,
        xonxoff=False,
        dsrdtr=False
    ) as ser:

        ser.rts = True
        time.sleep(0.25)

        print("=== PVM SWITCH TEST ===")
        snapshot(ser)

        while True:
            print("""
1 - Tally ON
2 - Tally OFF
3 - Overscan ON
4 - Overscan OFF
5 - Underscan ON
6 - Underscan OFF
s - Read status
q - Quit
""")
            choice = input("Command: ").strip().lower()

            if choice == "q":
                break

            if choice == "s":
                snapshot(ser)
                continue

            if choice in COMMANDS:
                name, command = COMMANDS[choice]
                exchange(ser, name, command)
                time.sleep(0.5)
                snapshot(ser)

                observation = input(
                    "Physical monitor response: "
                )
                log.append({
                    "action": name,
                    "observation": observation
                })

except KeyboardInterrupt:
    print("\nInterrupted.")

finally:
    filename = (
        "pvm_switch_test_"
        + datetime.now().strftime("%Y%m%d_%H%M%S")
        + ".json"
    )

    with open(filename, "w") as f:
        json.dump(log, f, indent=2)

    print("\nLog saved:", filename)
