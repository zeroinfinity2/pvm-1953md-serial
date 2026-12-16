#!/usr/bin/env python3
"""Experimental PVM-1953MD relative brightness (47h), no calibration/save/reset writes."""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

BASE = bytes.fromhex('01 08 00 08 00 08 00 00 00 08 00 00 00')
SUB = bytes.fromhex('32 32 32 32')
READ = bytes.fromhex('62 01')
DOWN = bytes.fromhex('47 04 00 F8')  # signed -8
UP = bytes.fromhex('47 04 00 08')    # signed +8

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
    for cmd, reply, size in [(READ,0x72,13),(b'\x6b',0x7b,4)]:
        code, data = exchange(cmd)
        if code != reply or len(data)!=size:
            raise ValueError(f'Unexpected inquiry response for {hx(cmd)}')
        result[hx(cmd)] = hx(data)
    return result

def baseline_state(): return {hx(READ):hx(BASE),'6B':hx(SUB)}

def experiment(exchange, observe, update):
    """Only inverse an acknowledged relative write. Never retry a relative write."""
    if exchange(b'\x6e') != (0x7e,b'\x12'):
        raise ValueError('Requires REMOTE & LOCAL (0x12)')
    original = read_state(exchange)
    if original != baseline_state() or read_state(exchange)!=original:
        raise ValueError('Unexpected or unstable baseline; no writes sent')
    update(baseline=original)
    if observe('Baseline picture and PRESET setting (must be ON; q cancels): ') is None:
        return
    if observe('Type TEST to send one relative brightness decrement: ') != 'TEST':
        return
    outcome = 'unknown'
    update(write_outcome=outcome, restoration='pending')
    try:
        code, data = exchange(DOWN)
        if code == 4 and not data:
            outcome = 'ACK'
        elif code == 5:
            outcome = 'NAK'
        update(write_outcome=outcome)
        changed = read_state(exchange)
        update(after_test=changed)
        if outcome == 'ACK':
            print('Inspect the picture and PRESET ADJUST brightness. Do not change any settings.')
            observe('What changed physically? (q proceeds to restoration): ')
        elif outcome == 'NAK':
            print('Write rejected. No inverse command will be sent.')
        else:
            print('Unrecognized write response; no inverse command will be sent.')
    finally:
        if outcome == 'ACK':
            try:
                code,data = exchange(UP)
                update(inverse_ack=(code==4 and not data))
            except BaseException as exc:
                update(inverse_error=repr(exc))
        try:
            final = read_state(exchange)
            same = final == original
            update(final=final, registers_match_baseline=same,
                   restoration=('readback_matches' if same else 'readback_differs'))
            print('Final registers match baseline.' if same else 'WARNING: final registers differ from baseline.')
        except BaseException as exc:
            update(restoration='unverified', final_read_error=repr(exc))
        if outcome == 'unknown':
            print('WARNING: write outcome uncertain; no automatic inverse attempted. Inspect settings before further tests.')
    observe('Confirm physical picture and PRESET ADJUST brightness match baseline, or describe differences: ')

def self_test():
    assert hx(frame(DOWN)) == '02 06 01 41 47 04 00 F8 75'
    assert hx(frame(UP)) == '02 06 01 41 47 04 00 08 65'
    assert decode(bytes.fromhex('02 03 41 01 04 B7'))==(4,b'')
    assert decode(bytes.fromhex('02 04 41 01 05 01 B4'))==(5,b'\x01')
    for mode in ('ACK','NAK','timeout'):
        sent=[]; state=[BASE]; result={}; answers=iter(['normal, ON','TEST','observed','restored'])
        def fake(cmd):
            sent.append(cmd)
            if cmd==b'\x6e': return 0x7e,b'\x12'
            if cmd==READ: return 0x72,state[0]
            if cmd==b'\x6b': return 0x7b,SUB
            if cmd==DOWN:
                if mode=='NAK': return 5,b'\x01'
                if mode=='timeout': raise TimeoutError('simulated')
                state[0]=BASE[:5]+b'\x07\xf8'+BASE[7:]; return 4,b''
            if cmd==UP: state[0]=BASE; return 4,b''
            raise AssertionError(cmd)
        try: experiment(fake,lambda _:next(answers),lambda **kw:result.update(kw))
        except TimeoutError: assert mode=='timeout'
        assert sent.count(DOWN)==1 and sent.count(UP)==(mode=='ACK')
        assert result['registers_match_baseline']
        assert sent[-2:]==[READ,b'\x6b']
    print('Offline packet and simulated ACK/NAK/timeout restoration tests passed.')

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port',default='<redacted-serial-port>')
    ap.add_argument('--self-test',action='store_true')
    args=ap.parse_args()
    if args.self_test: self_test(); return
    import serial
    now=datetime.now().astimezone()
    path=Path(f'pvm_relative_brightness_test_{now:%Y%m%d_%H%M%S}.json')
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
                if cmd not in (READ,b'\x6b',b'\x6e',DOWN,UP): raise ValueError('Command not allowed')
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
        if log.get('write_outcome')=='unknown' or log.get('restoration') in ('pending','unverified','readback_differs') or (log.get('write_outcome')=='ACK' and not log.get('inverse_ack')):
            print('WARNING: restoration not fully verified. Do not repeat test; inspect physical settings.')

if __name__=='__main__': main()
