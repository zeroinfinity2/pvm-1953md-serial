import serial
import time
import json
from datetime import datetime

PORT = "<redacted-serial-port>"

COMMANDS = {
    "1": ("LINE A", "21 80 00 00"),
    "2": ("LINE B", "21 80 20 00"),
    "3": ("RGB A",  "21 80 40 00"),
    "4": ("RGB B",  "21 80 60 00"),
}

QUERIES = {
    "Remote status": "6E",
    "Input status":  "60 01",
    "Full input":    "60 FF",
    "Switch status": "6D 80",
}

log = []

def make_packet(command):
    payload = bytes([0x01, 0x41]) + bytes.fromhex(command)
    body = bytes([len(payload)]) + payload
    return b"\x02" + body + bytes([(-sum(body)) & 255])

def exchange(ser, name, command):
    tx = make_packet(command)
    ser.reset_input_buffer()

    print(f"\n{name}")
    print("TX:", tx.hex(" ").upper())

    ser.write(tx)
    ser.flush()

    start = ser.read(1)
    rx = start

    if start == b"\x02":
        count = ser.read(1)
        rx += count
        if count:
            rx += ser.read(count[0] + 1)

    print("RX:", rx.hex(" ").upper() or "TIMEOUT")

    valid = (
        len(rx) >= 6
        and rx[0] == 0x02
        and len(rx) == rx[1] + 3
        and sum(rx[1:]) % 256 == 0
        and rx[2:4] == b"\x41\x01"
    )

    if valid:
        reply = rx[4]
        data = rx[5:-1]

        if reply == 0x04:
            print("ACK")
        elif reply == 0x05:
            print("NAK:", data.hex(" ").upper())
        else:
            print("Reply:", f"{reply:02X}")
            print("Data:", data.hex(" ").upper())
    else:
        print("No valid response")

    log.append({
        "name": name,
        "command": command,
        "tx": tx.hex(" ").upper(),
        "rx": rx.hex(" ").upper(),
        "valid": valid
    })

    time.sleep(0.1)

def snapshot(ser):
    for name, command in QUERIES.items():
        exchange(ser, name, command)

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

        print("=== PVM-1953MD CONTROL TEST ===")
        print("Port:", PORT)
        snapshot(ser)

        while True:
            print("""
1 - LINE A
2 - LINE B
3 - RGB A
4 - RGB B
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

                observed = input(
                    "\nDescribe actual monitor response: "
                )

                log.append({
                    "observation": observed
                })

except KeyboardInterrupt:
    print("\nInterrupted.")

finally:
    filename = (
        "pvm_control_test_"
        + datetime.now().strftime("%Y%m%d_%H%M%S")
        + ".json"
    )

    with open(filename, "w") as f:
        json.dump(log, f, indent=2)

    print("\nLog saved:", filename)
