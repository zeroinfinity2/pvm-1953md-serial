#!/usr/bin/env python3
"""PVM-1953MD guarded brightness restoration from +15 to 0. No calibration, save or reset writes."""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

BASE = bytes.fromhex('01 08 00 08 00 08 F0 00 00 08 00 00 00')
EXPECTED = BASE[:5] + bytes.fromhex('08 E0') + BASE[7:]
FLAGS = bytes.fromhex('9F 11 41 11 69 00')
SUB = bytes.fromhex('32 32 32 32')
READ = bytes.fromhex('62 01')
STEP = bytes.fromhex('47 04 0F F0')  # hardware-verified -1 menu unit
STATUS = bytes.fromhex('6D FF')

def hx(b): return b.hex(' ').upper()

def frame(cmd):
    body = bytes([len(cmd)+2, 1, 0x41]) + cmd
    return b'\x02' + body + bytes([-sum(body) & 255])

def decode(raw):
    if len(raw)<6 or raw[0]!=2 or len(raw)!=raw[1]+3 or raw[2:4]!=b'\x41\x01' or sum(raw[1:])%256:
        raise ValueError('Invalid or incomplete response')
    return raw[4], raw[5:-1]

def read_state(exchange):
    result = {}
    for cmd, reply, size in [(READ,0x72,13),(b'\x6b',0x7b,4),(STATUS,0x7d,6)]:
        code, data = exchange(cmd)
        if code != reply or len(data)!=size:
            raise ValueError(f'Unexpected inquiry response for {hx(cmd)}')
        result[hx(cmd)] = hx(data)
    return result

def baseline_state(): return {hx(READ):hx(BASE),'6B':hx(SUB),'6D FF':hx(FLAGS)}

def experiment(exchange, observe, update):
    if exchange(b'\x6e') != (0x7e,b'\x12'):
        raise ValueError('Requires REMOTE & LOCAL (0x12)')
    original = read_state(exchange)
    if original != baseline_state() or read_state(exchange) != original:
        raise ValueError('Unexpected or unstable baseline; no writes sent')
    update(baseline=original, completed_steps=0, restoration='pending')
    print('Restore serial BRIGHT +15 to 0 using fifteen verified -1 commands.')
    print('Every write requires ACK and exact readback before the next write. No retries.')
    if observe('Confirm PRESET is ON by typing ON (q cancels): ') != 'ON': return
    if observe('Record current menu BRIGHT (q cancels): ') is None: return
    if observe('Type RESTORE to proceed: ') != 'RESTORE': return
    if exchange(b'\x6e') != (0x7e,b'\x12') or read_state(exchange) != original:
        raise ValueError('State changed during confirmation; no writes sent')
    current=original
    for step in range(1,16):
        expected=dict(original)
        raw=BASE[:5]+(0x08F0-step*16).to_bytes(2,'big')+BASE[7:]
        expected['62 01']=hx(raw)
        update(attempted_step=step, write_outcome='unknown', restoration='in_progress')
        try:
            code,data=exchange(STEP)
            outcome='ACK' if (code,data)==(4,b'') else 'NAK' if code==5 else 'unknown'
            update(write_outcome=outcome)
        except BaseException:
            update(restoration='stopped_uncertain_write')
            try: update(final=read_state(exchange))
            except BaseException as exc: update(final_read_error=repr(exc))
            raise
        try:
            current=read_state(exchange)
            update(final=current)
        except BaseException:
            update(restoration='stopped_readback_error'); raise
        if outcome!='ACK' or current!=expected:
            update(restoration='stopped_unexpected_response',expected=expected)
            raise ValueError('ACK or readback mismatch; stopped without retry')
        update(completed_steps=step)
        print(f'Verified BRIGHT {15-step:+d} ({step}/15)')
    repeat=read_state(exchange)
    update(final_repeat=repeat,stable=repeat==current,restoration='verified' if repeat==current else 'unstable')
    observe('Record current menu BRIGHT and picture appearance: ')


def self_test():
    assert hx(frame(STEP))=='02 06 01 41 47 04 0F F0 6E'
    assert decode(bytes.fromhex('02 03 41 01 04 B7'))==(4,b'')
    for mode in ('success','NAK','timeout','wrong_baseline','cancel','unexpected','other_change','read_error'):
        sent=[]; state=[BASE if mode!='wrong_baseline' else EXPECTED]; result={}; writes=[0]
        answers=iter(['ON','15','RESTORE' if mode!='cancel' else 'q','0'])
        def fake(cmd):
            sent.append(cmd)
            if cmd==b'\x6e': return 0x7e,b'\x12'
            if cmd==READ:
                if mode=='read_error' and writes[0]==3: raise TimeoutError('readback timeout')
                return 0x72,state[0]
            if cmd==b'\x6b': return 0x7b,SUB if not(mode=='other_change' and writes[0]==3) else b'\x31'+SUB[1:]
            if cmd==STATUS: return 0x7d,FLAGS
            if cmd==STEP:
                writes[0]+=1
                if writes[0]==3:
                    if mode=='NAK': return 5,b'\x01'
                    if mode=='timeout': raise TimeoutError('write timeout')
                    if mode=='unexpected': return 4,b''
                state[0]=state[0][:5]+(int.from_bytes(state[0][5:7],'big')-16).to_bytes(2,'big')+state[0][7:]
                return 4,b''
            raise AssertionError(cmd)
        try: experiment(fake,lambda _:next(answers),lambda **kw:result.update(kw))
        except (ValueError,TimeoutError): assert mode not in ('success','cancel')
        assert writes[0]==(15 if mode=='success' else 0 if mode in ('wrong_baseline','cancel') else 3)
        if mode=='success':
            assert result['restoration']=='verified' and result['completed_steps']==15
            assert state[0][5:7]==b'\x08\x00'
        elif writes[0]: assert result['completed_steps']==2 and result['restoration'].startswith('stopped')
    print('Offline restoration, ACK, NAK, timeout, cancellation, baseline and readback guard tests passed.')

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port',default='<redacted-serial-port>')
    ap.add_argument('--self-test',action='store_true')
    args=ap.parse_args()
    if args.self_test: self_test(); return
    import serial
    now=datetime.now().astimezone()
    path=Path(f'pvm_brightness_restore_{now:%Y%m%d_%H%M%S}.json')
    log=dict(model='PVM-1953MD',port=args.port,started=now.isoformat(),events=[])
    def save():
        tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(log,indent=2)+'\n'); tmp.replace(path)
    def update(**kw): log.update(kw); save()
    def event(**kw): log['events'].append(kw); save()
    def observe(prompt):
        while True:
            answer=input(prompt).strip()
            if answer:
                event(prompt=prompt,observation=answer)
                return None if answer.lower()=='q' else answer
    save()
    try:
        with serial.Serial(args.port,9600,bytesize=serial.EIGHTBITS,parity=serial.PARITY_EVEN,
                           stopbits=serial.STOPBITS_ONE,timeout=.08,write_timeout=1,
                           xonxoff=False,rtscts=False,dsrdtr=False) as ser:
            ser.rts=True; time.sleep(.1)
            def exchange(cmd):
                if cmd not in (READ,b'\x6b',b'\x6e',STATUS,STEP): raise ValueError('Command not allowed')
                tx=frame(cmd); raw=bytearray(); start=time.monotonic()
                try:
                    ser.reset_input_buffer(); ser.write(tx); ser.flush()
                    deadline=time.monotonic()+1
                    while time.monotonic()<deadline:
                        b=ser.read(1)
                        if not b or (not raw and b!=b'\x02'): continue
                        raw.extend(b)
                        if len(raw)>=2 and len(raw)==raw[1]+3: break
                    code,data=decode(bytes(raw))
                    event(command=hx(cmd),tx=hx(tx),rx=hx(raw),reply=f'{code:02X}',data=hx(data),elapsed_ms=round((time.monotonic()-start)*1000,2))
                    print(f'{hx(cmd)} -> {hx(raw)}'); return code,data
                except BaseException as exc:
                    event(command=hx(cmd),tx=hx(tx),rx=hx(raw),error=repr(exc)); raise
                finally: time.sleep(.06)
            experiment(exchange,observe,update)
    except (KeyboardInterrupt,EOFError) as exc:
        update(error=repr(exc)); print('Stopped by operator.')
    except Exception as exc:
        update(error=repr(exc)); print(f'Stopped: {exc}')
    finally:
        save(); print(f'Log: {path.resolve()}')
        if 'write_outcome' in log:
            print('No automatic retries. If stopped, review the log before any further writes.')

if __name__=='__main__': main()
