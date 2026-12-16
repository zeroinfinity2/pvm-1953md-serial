#!/usr/bin/env python3
"""Listen for unsolicited PVM RS-232 traffic during manual menu actions.
No serial data is transmitted. Requires pyserial for live capture.
"""
import argparse
import json
import threading
import time
from datetime import datetime
from pathlib import Path


def now():
    return datetime.now().astimezone().isoformat(timespec='milliseconds')


def decode_stream(raw):
    """Extract checksum-valid PVM response frames; preserve raw bytes separately."""
    frames = []
    i = 0
    while i + 3 <= len(raw):
        n = raw[i + 1] + 3
        if (raw[i] == 2 and n >= 6 and i + n <= len(raw)
                and raw[i+2:i+4] == b'\x41\x01'
                and sum(raw[i+1:i+n]) % 256 == 0):
            frames.append({'offset': i, 'hex': raw[i:i+n].hex(' ').upper()})
            i += n
        else:
            i += 1
    return frames


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port', default='<redacted-serial-port>')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        frame = bytes.fromhex('02 04 41 01 7E 12 2A')
        assert decode_stream(frame) == [{'offset': 0, 'hex': frame.hex(' ').upper()}]
        assert len(decode_stream(b'\xff' + frame + frame)) == 2
        assert not decode_stream(frame[:-1])
        assert not decode_stream(frame[:-1] + b'\x00')
        print('Four offline frame parser checks passed.')
        return
    import serial
    print('PASSIVE CAPTURE: no commands will be sent.')
    print('Use REMOTE & LOCAL, the same input and scan mode as your previous geometry test.')
    print('Stop other software that uses the serial adapter. Do not save or reset calibration.')
    if input('Type START to begin listening: ').strip() != 'START':
        return
    path = Path(f'pvm_passive_geometry_capture_{datetime.now():%Y%m%d_%H%M%S}.json')
    log = {'model': 'PVM-1953MD', 'port': args.port, 'started': now(),
           'settings': '9600 8E1, RTS asserted, no flow control',
           'transmitted_bytes': 0, 'events': []}
    lock = threading.Lock()
    stop = threading.Event()
    raw = bytearray()
    start = time.monotonic()

    def event(**data):
        with lock:
            log['events'].append({'time': now(), 'elapsed_s': round(time.monotonic()-start, 3), **data})

    def save():
        with lock:
            path.write_text(json.dumps(log, indent=2) + '\n')

    ser = serial.Serial(port=None, baudrate=9600, bytesize=serial.EIGHTBITS,
                        parity=serial.PARITY_EVEN, stopbits=serial.STOPBITS_ONE,
                        timeout=0.1, xonxoff=False, rtscts=False, dsrdtr=False)
    ser.port = args.port
    ser.rts = True
    ser.dtr = False
    ser.open()

    def reader():
        try:
            while not stop.is_set():
                data = ser.read(max(1, min(ser.in_waiting, 4096)))
                if data:
                    raw.extend(data)
                    event(kind='rx', hex=data.hex(' ').upper())
                    print('\nRX:', data.hex(' ').upper(), flush=True)
        except Exception as exc:
            event(kind='read_error', error=repr(exc))
            stop.set()

    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    def stage(name, instruction):
        if stop.is_set():
            raise RuntimeError('Capture reader stopped')
        event(kind='stage_start', stage=name)
        print('\n' + instruction)
        obs = input('Record observation, then press Enter (q to stop): ').strip()
        event(kind='stage_end', stage=name, observation=obs)
        save()
        if obs.lower() == 'q':
            raise KeyboardInterrupt
        time.sleep(1)
        return obs

    try:
        stage('idle', 'Leave monitor alone for five seconds; record input and scan mode.')
        stage('ordinary_menu', 'Open the ordinary MENU, then exit it. Do not change settings.')
        baseline = stage('service_menu', 'Enter the service menu using your previously verified procedure. Select the same VCENTER item as before. Record its exact item number and value. Do not change anything yet.')
        if input('If safe to change VCENTER by one and restore it manually, type TEST; otherwise Enter to skip: ').strip() == 'TEST':
            stage('geometry_plus_one', 'Increase the selected VCENTER value by exactly one. Record the displayed value. Do not save.')
            stage('geometry_restored', f'Return VCENTER to its original value ({baseline}). Record the restored value. Do not save.')
        stage('exit_service_menu', 'Exit the service menu using your verified procedure. Leave the monitor idle for five seconds.')
        log['completed'] = True
    except KeyboardInterrupt:
        print('\nStopped. If you changed VCENTER, restore its original value manually before exiting.')
        log['completed'] = False
    except Exception as exc:
        log['error'] = repr(exc)
        log['completed'] = False
        print('Capture stopped:', exc)
        print('If you changed VCENTER, restore its original value manually.')
    finally:
        stop.set()
        thread.join(timeout=2)
        ser.close()
        log['finished'] = now()
        log['received_bytes'] = len(raw)
        log['raw_rx'] = raw.hex(' ').upper()
        log['valid_response_frames'] = decode_stream(raw)
        save()
        print(f'\nReceived {len(raw)} bytes; sent 0 bytes. Log: {path.resolve()}')


if __name__ == '__main__':
    main()
