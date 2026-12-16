#!/usr/bin/env python3
"""Read-only differential probe for the Sony PVM-1953MD."""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

QUERIES = (
    '6E', '60 01', '60 03', '60 FF', '61 04', '62 01',
    '6B', '6B 95', '6C', '6D 11', '6D 10', '6D 80', '6D FF',
)


def packet(command):
    payload = b'\x01\x41' + bytes.fromhex(command)
    body = bytes([len(payload)]) + payload
    return b'\x02' + body + bytes([(-sum(body)) & 255])


def hexstr(data):
    return data.hex(' ').upper()


def decode(rx, command):
    if not rx:
        return 'timeout', None
    if (len(rx) < 6 or rx[0] != 2 or len(rx) != rx[1] + 3
            or rx[2:4] != b'\x41\x01' or sum(rx[1:]) & 255):
        return 'invalid_frame', None
    if rx[4] == 5:
        return 'NAK', None
    if rx[4] != bytes.fromhex(command)[0] + 0x10:
        return 'unexpected_reply', None
    return 'OK', hexstr(rx[5:-1])


def read_exact(ser, n, deadline):
    buf = bytearray()
    while len(buf) < n and time.monotonic() < deadline:
        buf.extend(ser.read(n - len(buf)))
    return bytes(buf)


def exchange(ser, command):
    assert command in QUERIES
    tx = packet(command)
    ser.reset_input_buffer()
    start = time.monotonic()
    ser.write(tx)
    ser.flush()
    deadline = time.monotonic() + 0.75
    rx = read_exact(ser, 1, deadline)
    if rx == b'\x02':
        count = read_exact(ser, 1, deadline)
        rx += count
        if count:
            rx += read_exact(ser, count[0] + 1, deadline)
    status, data = decode(rx, command)
    elapsed = round((time.monotonic() - start) * 1000, 2)
    time.sleep(0.06)
    return {'tx': hexstr(tx), 'rx': hexstr(rx), 'status': status,
            'data': data, 'elapsed_ms': elapsed}


def stable(stage, cmd):
    vals = [r.get(cmd, {}).get('data') for r in stage['samples']]
    return vals[0] if vals and vals[0] is not None and all(v == vals[0] for v in vals) else None


def compare(stages, a, b, c=None):
    by_name = {s['stage']: s for s in stages}
    if not all(k in by_name for k in (a, b) + ((c,) if c else ())):
        return
    print(f'\n=== {a} -> {b}' + (f' -> {c}' if c else '') + ' ===')
    changes = 0
    for cmd in QUERIES:
        x = stable(by_name[a], cmd)
        y = stable(by_name[b], cmd)
        z = stable(by_name[c], cmd) if c else None
        if x is None or y is None or (c and z is None):
            print(f'{cmd:6} unstable / unavailable')
            continue
        if x == y and (not c or x == z):
            continue
        changes += 1
        print(f'{cmd:6} {x} -> {y}' + (f' -> {z}' if c else ''))
        xx, yy = bytes.fromhex(x), bytes.fromhex(y)
        if len(xx) == len(yy):
            for i, (v, w) in enumerate(zip(xx, yy)):
                if v != w:
                    print(f'       payload[{i}] {v:02X} -> {w:02X}')
        if c:
            print('       reversible candidate' if x != y and z == x else '       not a clean reversible match')
    print(f'{changes} stable queries differed across these stages.')


def self_test():
    assert hexstr(packet('6E')) == '02 03 01 41 6E 4D'
    assert hexstr(packet('60 01')) == '02 04 01 41 60 01 59'
    assert decode(bytes.fromhex('02 04 41 01 7E 12 2A'), '6E') == ('OK', '12')
    assert decode(bytes.fromhex('02 04 41 01 7E 12 2B'), '6E')[0] == 'invalid_frame'
    assert decode(b'', '6E')[0] == 'timeout'
    assert decode(bytes.fromhex('02 04 41 01 05 01 B4'), '60 01')[0] == 'NAK'
    print('Offline packet tests passed.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', default='<redacted-serial-port>')
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    import serial
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    path = Path(f'pvm_geometry_probe_{stamp}.json')
    record = {'model': 'PVM-1953MD', 'started': datetime.now().astimezone().isoformat(),
              'port': args.port, 'queries': QUERIES, 'stages': []}
    def save():
        path.write_text(json.dumps(record, indent=2) + '\n')
    steps = [
        ('outside_before', 'Normal picture, service menu closed. Do not adjust anything.'),
        ('menu_baseline', 'Enter service mode; navigate to normal-scan VCENTER. Do not change it. Photograph the original value.'),
        ('menu_plus_one', 'If safe and below maximum, increase ONLY VCENTER by one increment. Otherwise skip or quit.'),
        ('menu_restored', 'Restore VCENTER to its exact original displayed value NOW. Do not save.'),
        ('outside_after', 'After verifying restoration, exit service mode. Do not save or reset.'),
    ]
    record['setup'] = input('Record input, signal format, scan mode and remote mode: ').strip()
    save()
    try:
        with serial.Serial(args.port, baudrate=9600, bytesize=8, parity=serial.PARITY_EVEN,
                           stopbits=1, timeout=0.08, write_timeout=1,
                           rtscts=False, xonxoff=False, dsrdtr=False) as ser:
            ser.rts = True
            time.sleep(0.25)
            for name, instruction in steps:
                print(f'\n=== {name} ===\n{instruction}')
                answer = input('Enter observed menu item/value and notes (s=skip, q=quit): ').strip()
                if answer.lower() == 'q':
                    break
                if answer.lower() == 's':
                    continue
                stage = {'stage': name, 'observation': answer, 'samples': []}
                record['stages'].append(stage)
                save()
                for n in range(3):
                    sample = {}
                    stage['samples'].append(sample)
                    for cmd in QUERIES:
                        sample[cmd] = exchange(ser, cmd)
                        save()
                    print(f'Sample {n+1}: {sum(r["status"] == "OK" for r in sample.values())}/{len(QUERIES)} valid inquiry replies')
                    for cmd, r in sample.items():
                        print(f'  {cmd:6} {r["status"]:16} {r["data"] or ""}')
    except KeyboardInterrupt:
        print('\nInterrupted.')
    finally:
        save()
        print('\nIf a service value was changed, manually restore it now. The script cannot restore it.')
        print('Log:', path.resolve())
    compare(record['stages'], 'outside_before', 'menu_baseline')
    compare(record['stages'], 'menu_baseline', 'menu_plus_one', 'menu_restored')
    compare(record['stages'], 'outside_before', 'outside_after')


if __name__ == '__main__':
    main()
