#!/usr/bin/env python3
"""Read-only RGB configuration differential test for Sony PVM-1953MD."""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

QUERIES = ('6E', '60 01', '6D 10', '6D FF')
STAGES = (
    ('baseline', 'Record original RGB A and RGB B SYSTEM settings.'),
    ('a_sync_changed', 'Change only RGB A sync (INT <-> EXT); record the new setting.'),
    ('a_sync_restored', 'Restore RGB A to its exact original setting; record it.'),
)

def packet(command):
    body = bytes.fromhex('01 41 ' + command)
    body = bytes([len(body)]) + body
    return b'\x02' + body + bytes([-sum(body) & 255])

def query(ser, cmd):
    tx = packet(cmd)
    ser.reset_input_buffer()
    t = time.monotonic()
    ser.write(tx)
    ser.flush()
    rx = ser.read(1)
    if rx == b'\x02':
        n = ser.read(1)
        rx += n
        if n:
            rx += ser.read(n[0]+1)
    valid = (len(rx)>=6 and rx[0]==2 and len(rx)==rx[1]+3 and
             rx[2:4]==b'\x41\x01' and sum(rx[1:])%256==0)
    ok = valid and rx[4]==int(cmd[:2],16)+16
    return dict(tx=tx.hex(' ').upper(), rx=rx.hex(' ').upper(),
                status='OK' if ok else 'UNEXPECTED' if valid else 'INVALID_OR_TIMEOUT',
                data=rx[5:-1].hex(' ').upper() if valid else None,
                elapsed_ms=round((time.monotonic()-t)*1000,2))

def main():
    import serial
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port', default='<redacted-serial-port>')
    args=ap.parse_args()
    now=datetime.now().astimezone()
    path=Path('pvm_rgb_config_probe_'+now.strftime('%Y%m%d_%H%M%S')+'.json')
    log=dict(model='PVM-1953MD', started=now.isoformat(),port=args.port,stages=[])
    def save():
        path.write_text(json.dumps(log,indent=2)+'\n')
    print('Keep RGB B selected, LOCAL mode, and relay controls released. No serial writes to settings.')
    print('If interrupted, manually restore the original RGB A SYSTEM setting.')
    try:
        with serial.Serial(args.port,9600,bytesize=8,parity='E',stopbits=1,timeout=.75,write_timeout=1,rtscts=False,xonxoff=False,dsrdtr=False) as ser:
            ser.rts=True
            time.sleep(.25)
            for stage,prompt in STAGES:
                note=input(f'\n{stage}: {prompt}\nType observation (q to quit): ').strip()
                if note.lower()=='q': break
                if not note:
                    print('No observation recorded.')
                entry=dict(stage=stage,observation=note,samples=[])
                log['stages'].append(entry)
                time.sleep(.4)
                for _ in range(3):
                    sample={}
                    entry['samples'].append(sample)
                    for cmd in QUERIES:
                        sample[cmd]=query(ser,cmd)
                        print(cmd, sample[cmd]['status'], sample[cmd]['data'])
                        time.sleep(.08)
                    save()
    except KeyboardInterrupt:
        print('\nInterrupted; restore RGB A SYSTEM manually.')
    finally:
        save()
        print('Saved:',path)

if __name__=='__main__':
    main()
