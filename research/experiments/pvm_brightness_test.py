#!/usr/bin/env python3
"""PVM-1953MD experimental volatile brightness preset test (41h / 62h).
No NVRAM save, reset, or sub-control writes. Requires pyserial for hardware.
"""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

BASE = bytes.fromhex('01 08 00 08 00 08 00 00 00 08 00 00 00')
TEST = BASE[:5] + bytes.fromhex('07 80') + BASE[7:]
READ = bytes.fromhex('62 01')

def frame(cmd):
    body = bytes([len(cmd)+2, 1, 0x41]) + cmd
    return b'\x02' + body + bytes([-sum(body) & 255])

def decode(raw):
    if (len(raw) < 6 or raw[0] != 2 or len(raw) != raw[1]+3
            or raw[2:4] != b'\x41\x01' or sum(raw[1:]) & 255):
        raise ValueError('Invalid response frame')
    return raw[4], raw[5:-1]

def write_brightness(value):
    if len(value) != 2 or value not in (BASE[5:7], TEST[5:7]):
        raise ValueError('Unexpected brightness value')
    return bytes.fromhex('41 01 04') + value

def hx(b): return b.hex(' ').upper()

def self_test():
    assert hx(frame(bytes.fromhex('6E'))) == '02 03 01 41 6E 4D'
    assert hx(frame(READ)) == '02 04 01 41 62 01 57'
    assert decode(bytes.fromhex('02 03 41 01 04 B7')) == (4, b'')
    assert decode(bytes.fromhex('02 04 41 01 7E 12 2A')) == (0x7e, b'\x12')
    assert hx(write_brightness(BASE[5:7])) == '41 01 04 08 00'
    assert hx(write_brightness(TEST[5:7])) == '41 01 04 07 80'
    assert len(TEST) == len(BASE) == 13 and TEST[:5] == BASE[:5] and TEST[7:] == BASE[7:]
    for cmd in (READ, write_brightness(BASE[5:7]), write_brightness(TEST[5:7])):
        tx = frame(cmd)
        assert len(tx) == tx[1]+3 and sum(tx[1:]) % 256 == 0
    try: decode(bytes.fromhex('02 03 41 01 04 B6'))
    except ValueError: pass
    else: raise AssertionError('Bad checksum accepted')
    print('Offline framing, command and restoration-payload tests passed.')

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port', default='<redacted-serial-port>')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        self_test(); return
    import serial
    now = datetime.now().astimezone()
    path = Path(f'pvm_brightness_test_{now:%Y%m%d_%H%M%S}.json')
    log = dict(model='PVM-1953MD', port=args.port, started=now.isoformat(),
               events=[], restore_required=False, restored=None)
    def save():
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(log, indent=2)+'\n')
        tmp.replace(path)
    def event(**kw):
        log['events'].append(kw); save()
    def observe(prompt):
        while True:
            answer = input(prompt).strip()
            if answer.lower() == 'q': raise KeyboardInterrupt
            if answer:
                event(observation=answer); return
            print('Please enter what you actually observe (or q to stop).')
    save()
    try:
        with serial.Serial(args.port, 9600, bytesize=serial.EIGHTBITS,
                           parity=serial.PARITY_EVEN, stopbits=serial.STOPBITS_ONE,
                           timeout=.08, write_timeout=1, xonxoff=False,
                           rtscts=False, dsrdtr=False) as ser:
            ser.rts = True
            time.sleep(.1)
            def exchange(cmd, expected):
                tx = frame(cmd); raw = bytearray(); t = time.monotonic()
                try:
                    ser.reset_input_buffer()
                    ser.write(tx); ser.flush()
                    deadline = time.monotonic()+1
                    while time.monotonic() < deadline:
                        b = ser.read(1)
                        if not b: continue
                        if not raw and b != b'\x02': continue
                        raw.extend(b)
                        if len(raw) >= 2 and len(raw) == raw[1]+3: break
                    code, data = decode(bytes(raw))
                    if code != expected or (expected == 4 and data):
                        raise ValueError(f'Unexpected response {code:02X}, data {hx(data)}')
                    event(command=hx(cmd), tx=hx(tx), rx=hx(raw), status='OK', data=hx(data), elapsed_ms=round((time.monotonic()-t)*1000,2))
                    print(f'{hx(cmd)} -> {hx(raw)}')
                    return data
                except BaseException as exc:
                    event(command=hx(cmd), tx=hx(tx), rx=hx(raw), status='error', error=str(exc))
                    raise
                finally: time.sleep(.06)
            def read_preset():
                data = exchange(READ, 0x72)
                if len(data) != 13 or data[0] != 1:
                    raise ValueError('Unexpected preset reply layout')
                return data
            if exchange(b'\x6e',0x7e) != b'\x12':
                raise ValueError('Requires REMOTE & LOCAL (0x12)')
            baseline = read_preset()
            if baseline != BASE or read_preset() != baseline:
                raise ValueError('Preset baseline differs from previously observed values; no writes sent')
            sub = exchange(b'\x6b',0x7b)
            if len(sub) != 4: raise ValueError('Unexpected sub-control layout')
            log['baseline'] = hx(baseline); log['sub_control_baseline'] = hx(sub); save()
            print('Use a stable RGB picture or grayscale test pattern. Do not change any controls during the test.')
            observe('Describe the baseline picture (q to stop): ')
            if input('Type TEST to temporarily lower brightness: ').strip() != 'TEST':
                print('Cancelled; no writes sent.'); return
            log['restore_required'] = True; log['restore_payload'] = hx(write_brightness(baseline[5:7])); save()
            try:
                exchange(write_brightness(TEST[5:7]),4)
                changed = read_preset()
                log['expected_change'] = changed == TEST; save()
                if changed != TEST:
                    raise ValueError('Unexpected preset readback; restoring now')
                if exchange(b'\x6b',0x7b) != sub:
                    raise ValueError('Sub-control changed unexpectedly; restoring preset now')
                observe('Did the picture become darker, brighter, or stay the same? Describe (q restores): ')
            finally:
                print('Restoring original brightness...')
                try:
                    exchange(write_brightness(baseline[5:7]),4)
                    log['restored'] = read_preset() == baseline
                    log['sub_control_unchanged'] = exchange(b'\x6b',0x7b) == sub
                    log['restore_required'] = not log['restored']
                except BaseException as exc:
                    log['restore_error'] = str(exc)
                save()
                if not log['restored'] or not log.get('sub_control_unchanged'):
                    print('WARNING: full restoration not verified. Stop testing and inspect settings.')
                else:
                    print('Original preset readback restored; sub-control unchanged.')
            if log['restored']:
                observe('Describe the picture after restoration: ')
    except KeyboardInterrupt:
        print('\nStopped by operator.')
    except Exception as exc:
        log['error'] = str(exc); print(f'Stopped: {exc}')
    finally:
        save(); print(f'Log: {path.resolve()}')
        if log['restore_required']:
            print('WARNING: restoration not verified. Original brightness payload: 41 01 04 08 00. Do not continue testing.')

if __name__ == '__main__': main()
