#!/usr/bin/env python3
"""PVM-1953MD guarded experimental brightness -20/+20 test. No calibration, save or reset writes."""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

BASE = bytes.fromhex('01 08 00 08 00 08 00 00 00 08 00 00 00')
# Multi-unit encoding is a hypothesis; +/-1 is hardware verified.
FIRST = bytes.fromhex('47 04 0E C0')
SECOND = bytes.fromhex('47 04 01 40')
EXPECTED = BASE[:5] + bytes.fromhex('06 C0') + BASE[7:]
FLAGS = bytes.fromhex('9F 11 41 11 69 00')
SUB = bytes.fromhex('32 32 32 32')
READ = bytes.fromhex('62 01')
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
    expected = dict(original, **{'62 01':hx(EXPECTED)})
    update(baseline=original, expected=expected, restoration='not_attempted')
    print('Experimental brightness 0 -> -20 -> 0; only restore if the expected change is verified.')
    print('Stay at the monitor. If the picture becomes excessively bright, turn it off.')
    print('No automatic retries or inverse on unexpected readback.')
    if observe('Confirm PRESET is ON by typing ON (q cancels): ') != 'ON': return
    if observe('Record current menu BRIGHT (q cancels): ') is None: return
    if observe('Type TEST to allow one -20 brightness write: ') != 'TEST': return
    if exchange(b'\x6e') != (0x7e,b'\x12') or read_state(exchange) != original:
        raise ValueError('State changed during confirmation; no writes sent')

    def write_and_read(cmd, phase):
        update(phase=phase, write_outcome='unknown')
        try:
            code,data=exchange(cmd)
            outcome='ACK' if (code,data)==(4,b'') else 'NAK' if code==5 else 'unknown'
            update(write_outcome=outcome, **{phase+'_outcome':outcome})
        except BaseException:
            update(restoration='stopped_uncertain_write')
            try: update(final=read_state(exchange))
            except BaseException as exc: update(final_read_error=repr(exc))
            raise
        try:
            state=read_state(exchange)
            update(final=state, **{phase+'_readback':state})
        except BaseException:
            update(restoration='stopped_readback_error'); raise
        return outcome,state

    outcome,changed=write_and_read(FIRST,'decrease')
    if outcome!='ACK' or changed!=expected:
        update(restoration='not_needed' if changed==original else 'stopped_unexpected_change')
        raise ValueError('Decrease ACK or readback mismatch; no inverse sent')
    repeat = read_state(exchange)
    update(decrease_repeat=repeat)
    if repeat != changed:
        update(restoration='stopped_unstable_readback')
        raise ValueError('Unstable decrease readback; no inverse sent')
    update(restoration='pending',decrease_verified=True)
    print('Expected brightness register 0x06C0 verified (-20); all other monitored bytes unchanged.')
    if observe('Record menu BRIGHT and visible change (q leaves adjustment in place): ') is None:
        update(restoration='operator_stopped'); return
    if observe('Type RESTORE to allow one experimental +20 brightness write: ') != 'RESTORE':
        update(restoration='operator_stopped'); return
    if exchange(b'\x6e') != (0x7e,b'\x12') or read_state(exchange)!=changed:
        update(restoration='stopped_state_changed'); raise ValueError('State changed; no inverse sent')
    outcome,final=write_and_read(SECOND,'increase')
    if outcome!='ACK' or final!=original:
        update(restoration='stopped_unexpected_change'); raise ValueError('Inverse ACK or readback mismatch; no retry')
    repeat=read_state(exchange)
    update(final_repeat=repeat,stable=repeat==final,restoration='verified' if repeat==final else 'unstable')
    observe('Record restored menu BRIGHT and picture appearance: ')


def self_test():
    assert hx(frame(FIRST))=='02 06 01 41 47 04 0E C0 9F'
    assert hx(frame(SECOND))=='02 06 01 41 47 04 01 40 2C'
    assert decode(bytes.fromhex('02 03 41 01 04 B7'))==(4,b'')
    for mode in ('success','NAK','timeout','wrong_baseline','cancel','unexpected','other_change','read_error','inverse_NAK','inverse_timeout','inverse_unexpected','cancel_restore'):
        sent=[]; state=[BASE if mode!='wrong_baseline' else EXPECTED]; result={}; writes=[]
        answers=iter(['ON','0','q' if mode=='cancel' else 'TEST','-20','q' if mode=='cancel_restore' else 'RESTORE','0'])
        def fake(cmd):
            sent.append(cmd)
            if cmd==b'\x6e': return 0x7e,b'\x12'
            if cmd==READ:
                if mode=='read_error' and writes: raise TimeoutError('readback timeout')
                return 0x72,state[0]
            if cmd==b'\x6b': return 0x7b,SUB if not(mode=='other_change' and writes) else b'\x31'+SUB[1:]
            if cmd==STATUS: return 0x7d,FLAGS
            if cmd in (FIRST,SECOND):
                writes.append(cmd)
                if mode==('NAK' if cmd==FIRST else 'inverse_NAK'): return 5,b'\x01'
                if mode==('timeout' if cmd==FIRST else 'inverse_timeout'): raise TimeoutError('write timeout')
                if mode==('unexpected' if cmd==FIRST else 'inverse_unexpected'): return 4,b''
                state[0]=EXPECTED if cmd==FIRST else BASE
                return 4,b''
            raise AssertionError(cmd)
        try: experiment(fake,lambda _:next(answers),lambda **kw:result.update(kw))
        except (ValueError,TimeoutError): assert mode not in ('success','cancel','cancel_restore')
        assert writes==([] if mode in ('wrong_baseline','cancel') else [FIRST,SECOND] if mode=='success' or mode.startswith('inverse_') else [FIRST]), (mode,writes)
        if mode=='success': assert result['restoration']=='verified' and state[0]==BASE
    print('Offline brightness ACK, NAK, timeout, cancellation, baseline and readback guard tests passed.')

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port',default='<redacted-serial-port>')
    ap.add_argument('--self-test',action='store_true')
    args=ap.parse_args()
    if args.self_test: self_test(); return
    import serial
    now=datetime.now().astimezone()
    path=Path(f'pvm_brightness_large_step_test_{now:%Y%m%d_%H%M%S}.json')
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
                if cmd not in (READ,b'\x6b',b'\x6e',STATUS,FIRST,SECOND): raise ValueError('Command not allowed')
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
