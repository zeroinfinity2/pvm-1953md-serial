#!/usr/bin/env python3
"""PVM-1953MD single-step negative brightness encoding probe. No automatic inverse, calibration, save or reset writes."""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

BASE = bytes.fromhex('01 08 00 08 00 09 00 00 00 08 00 00 00')
EXPECTED = BASE[:5] + bytes.fromhex('08 F0') + BASE[7:]
FLAGS = bytes.fromhex('9F 11 41 11 69 00')
SUB = bytes.fromhex('32 32 32 32')
READ = bytes.fromhex('62 01')
STEP = bytes.fromhex('47 04 0F F0')  # hypothesis: signed 12-bit packed -1 menu unit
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
    if original != baseline_state() or read_state(exchange)!=original:
        raise ValueError('Unexpected or unstable baseline; no writes sent')
    update(baseline=original)
    print('Expected serial brightness +16; predicted +15 after one write.')
    print('WARNING: negative encoding is unverified. If unsigned, this could cause a large brightness jump.')
    print('If the picture becomes excessively bright, switch to local control or turn off the monitor immediately.')
    print('No automatic restoration or retries. This test sends exactly one experimental write.')
    if observe('Confirm PRESET is ON by typing ON (q cancels): ') != 'ON': return
    if observe('Record current menu BRIGHT and picture appearance (q cancels): ') is None: return
    if observe('Type TEST to allow one write and leave the resulting value in place: ') != 'TEST': return
    outcome='unknown'
    update(write_outcome=outcome)
    try:
        code,data=exchange(STEP)
        outcome='ACK' if (code,data)==(4,b'') else 'NAK' if code==5 else 'unknown'
        update(write_outcome=outcome)
    finally:
        try:
            final=read_state(exchange)
            second=read_state(exchange)
            before=bytes.fromhex(original['62 01'])
            after=bytes.fromhex(final['62 01'])
            delta=(int.from_bytes(after[5:7],'big')-int.from_bytes(before[5:7],'big'))/16
            other_unchanged=(before[:5]+before[7:]==after[:5]+after[7:] and all(final[k]==original[k] for k in ('6B','6D FF')))
            update(final=final,final_repeat=second,stable=(final==second),
                   brightness_before=int.from_bytes(before[5:7],'big')/16-128,
                   brightness_after=int.from_bytes(after[5:7],'big')/16-128,
                   brightness_delta=delta,other_registers_unchanged=other_unchanged,
                   prediction_matches=(after==EXPECTED and other_unchanged and final==second),
                   restoration='not_attempted')
            print(f'Observed brightness delta: {delta:+g}; other monitored registers unchanged: {other_unchanged}')
        except BaseException as exc:
            update(final_read_error=repr(exc))
    observe('Record current menu BRIGHT and any visible change. Do not adjust it: ')

def self_test():
    assert hx(frame(STEP))=='02 06 01 41 47 04 0F F0 6E'
    assert decode(bytes.fromhex('02 03 41 01 04 B7'))==(4,b'')
    for mode in ('ACK','NAK','timeout','wrong_baseline','cancel','unexpected'):
        sent=[]; state=[BASE if mode!='wrong_baseline' else EXPECTED]; result={}
        answers=iter(['ON','16','TEST' if mode!='cancel' else 'q','15'])
        def fake(cmd):
            sent.append(cmd)
            if cmd==b'\x6e': return 0x7e,b'\x12'
            if cmd==READ: return 0x72,state[0]
            if cmd==b'\x6b': return 0x7b,SUB
            if cmd==STATUS: return 0x7d,FLAGS
            if cmd==STEP:
                if mode=='NAK': return 5,b'\x01'
                if mode=='timeout': raise TimeoutError('simulated')
                state[0]=BASE[:5]+bytes.fromhex('0F F0')+BASE[7:] if mode=='unexpected' else EXPECTED; return 4,b''
            raise AssertionError(cmd)
        try: experiment(fake,lambda _:next(answers),lambda **kw:result.update(kw))
        except TimeoutError: assert mode=='timeout'
        except ValueError: assert mode=='wrong_baseline'
        assert sent.count(STEP)==(0 if mode in ('wrong_baseline','cancel') else 1)
        if mode not in ('wrong_baseline','cancel'):
            assert result['stable'] and result['other_registers_unchanged']
            assert result['prediction_matches']==(mode=='ACK')
            assert sent[-3:]==[READ,b'\x6b',STATUS]
    print('Offline packet, ACK, NAK, timeout, cancellation, unexpected-result and baseline guard tests passed.')

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port',default='<redacted-serial-port>')
    ap.add_argument('--self-test',action='store_true')
    args=ap.parse_args()
    if args.self_test: self_test(); return
    import serial
    now=datetime.now().astimezone()
    path=Path(f'pvm_brightness_negative_test_{now:%Y%m%d_%H%M%S}.json')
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
            print('No inverse sent. Do not repeat the test until the log is reviewed.')

if __name__=='__main__': main()
