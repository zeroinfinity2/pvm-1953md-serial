#!/usr/bin/env python3
"""Read-only PVM-1953MD recovery check after rejected brightness writes."""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

BASE = bytes.fromhex('01 08 00 08 00 08 00 00 00 08 00 00 00')
SUB = bytes.fromhex('32 32 32 32')
QUERIES = {'6E':0x7E, '62 01':0x72, '6B':0x7B, '6D FF':0x7D}

def frame(cmd):
    body = bytes([len(cmd)+2, 1, 0x41]) + cmd
    return b'\x02' + body + bytes([-sum(body) & 255])

def decode(raw):
    if (len(raw)<6 or raw[0]!=2 or len(raw)!=raw[1]+3
            or raw[2:4]!=b'\x41\x01' or sum(raw[1:]) & 255):
        raise ValueError('Invalid response frame')
    return raw[4], raw[5:-1]

def hx(data): return data.hex(' ').upper()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port', default='<redacted-serial-port>')
    ap.add_argument('--self-test', action='store_true')
    args=ap.parse_args()
    if args.self_test:
        assert hx(frame(bytes.fromhex('62 01'))) == '02 04 01 41 62 01 57'
        assert decode(bytes.fromhex('02 10 41 01 72 01 08 00 08 00 08 00 00 00 08 00 00 00 1B')) == (0x72, BASE)
        assert decode(bytes.fromhex('02 07 41 01 7B 32 32 32 32 74')) == (0x7B, SUB)
        assert decode(bytes.fromhex('02 04 41 01 05 01 B4')) == (5, b'\x01')
        for q in QUERIES:
            f=frame(bytes.fromhex(q)); assert len(f)==f[1]+3 and sum(f[1:])%256==0
        print('Offline packet tests passed.'); return
    import serial
    now=datetime.now().astimezone()
    path=Path(f'pvm_brightness_recheck_{now:%Y%m%d_%H%M%S}.json')
    log={'model':'PVM-1953MD','started':now.isoformat(),'port':args.port,'events':[]}
    def save():
        tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(log,indent=2)+'\n'); tmp.replace(path)
    save()
    try:
        with serial.Serial(args.port,9600,bytesize=serial.EIGHTBITS,parity=serial.PARITY_EVEN,
                           stopbits=serial.STOPBITS_ONE,timeout=.08,write_timeout=1,
                           xonxoff=False,rtscts=False,dsrdtr=False) as ser:
            ser.rts=True; time.sleep(.1)
            samples=[]
            for i in range(3):
                sample={}
                for q, expected in QUERIES.items():
                    tx=frame(bytes.fromhex(q)); raw=bytearray(); t=time.monotonic()
                    e={'sample':i+1,'command':q,'tx':hx(tx)}
                    try:
                        ser.reset_input_buffer(); ser.write(tx); ser.flush()
                        deadline=time.monotonic()+1
                        while time.monotonic()<deadline:
                            b=ser.read(1)
                            if not b: continue
                            if not raw and b!=b'\x02': continue
                            raw.extend(b)
                            if len(raw)>=2 and len(raw)==raw[1]+3: break
                        code,data=decode(bytes(raw))
                        if code!=expected: raise ValueError(f'Unexpected reply {code:02X}: {hx(data)}')
                        e.update(status='OK',data=hx(data)); sample[q]=data
                    except Exception as exc:
                        e.update(status='error',error=str(exc)); sample[q]=None
                    finally:
                        e.update(rx=hx(raw),elapsed_ms=round((time.monotonic()-t)*1000,2))
                        log['events'].append(e); save(); print(q,'->',e['rx']); time.sleep(.06)
                samples.append(sample)
            log['preset_matches_previous']=all(s.get('62 01')==BASE for s in samples)
            log['sub_control_matches_previous']=all(s.get('6B')==SUB for s in samples)
            save()
            print('Preset matches previous baseline:',log['preset_matches_previous'])
            print('Sub-control matches previous baseline:',log['sub_control_matches_previous'])
        print('Inspect the normal PRESET menu; do not change any setting.')
        log['preset_menu']=input('Is PRESET currently ON or OFF? ').strip(); save()
        log['picture_observation']=input('Does the picture look unchanged? Describe: ').strip(); save()
    except KeyboardInterrupt:
        print('\nStopped by operator.')
    except Exception as exc:
        log['error']=str(exc); print('Error:',exc)
    finally:
        save(); print('Log:',path.resolve())

if __name__=='__main__': main()
