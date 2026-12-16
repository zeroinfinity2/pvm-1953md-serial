#!/usr/bin/env python3
"""PVM-1953MD guarded volume +1 to 0 restoration. No calibration, save or reset writes."""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

BASE = bytes.fromhex('01 08 00 08 00 08 00 00 00 08 00 00 00')
# Volume +1 observed in prior log. Negative step is experimental for volume.
FIRST = bytes.fromhex('47 80 0F F0')
START = BASE[:-2] + bytes.fromhex('00 10')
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
    for cmd, reply, size in [(b'\x6e',0x7e,1),(READ,0x72,13),(b'\x6b',0x7b,4)]:
        code,data=exchange(cmd)
        if code!=reply or len(data)!=size:
            raise ValueError(f'Unexpected inquiry: {hx(cmd)}')
        result[hx(cmd)]=hx(data)
    # 6D FF is supplemental: a valid NAK is logged, not mistaken for a failed write.
    code,data=exchange(STATUS)
    if code==0x7d and len(data)==6:
        result['6D FF']=hx(data)
    elif code==5 and len(data)==1:
        result['6D FF']=f'NAK {hx(data)}'
    else:
        raise ValueError('Unexpected status reply')
    return result

def expected_state(state, preset):
    return (state['6E']=='12' and state['62 01']==hx(preset)
            and state['6B']==hx(SUB)
            and (state['6D FF']==hx(FLAGS) or state['6D FF'].startswith('NAK ')))

def experiment(exchange, observe, update):
    original=read_state(exchange)
    repeat=read_state(exchange)
    update(baseline=original,baseline_repeat=repeat,restoration='not_attempted')
    if not all(expected_state(s,START) for s in (original,repeat)):
        raise ValueError('Unexpected baseline; no writes sent')
    if observe('Confirm PRESET ON (type ON): ')!='ON': return
    if observe('Confirm menu VOLUME is +1 (type 1): ')!='1': return
    if observe('Type RESTORE to send one experimental volume -1 command: ')!='RESTORE': return
    if not expected_state(read_state(exchange),START):
        raise ValueError('State changed; no write sent')
    update(write_outcome='unknown',restoration='pending')
    code,data=exchange(FIRST)
    outcome='ACK' if (code,data)==(4,b'') else 'NAK' if code==5 else 'unknown'
    update(write_outcome=outcome)
    final=read_state(exchange)
    update(final=final)
    repeat=read_state(exchange)
    update(final_repeat=repeat)
    if outcome!='ACK' or not all(expected_state(s,BASE) for s in (final,repeat)):
        update(restoration='stopped_unexpected_change')
        raise ValueError('Unexpected result; no retries')
    update(restoration='verified_serial',
           flags_verified=all(s['6D FF']==hx(FLAGS) for s in (original,final,repeat)))
    osd=observe('Confirm restored menu VOLUME (type 0): ')
    update(osd_restored=osd,restoration='verified' if osd=='0' else 'verified_serial_only')

def self_test():
    assert hx(frame(FIRST))=='02 06 01 41 47 80 0F F0 F2'
    for mode in ('success','status_NAK','wrong_baseline','cancel','write_NAK','timeout','unexpected','flags_changed'):
        state=[BASE if mode=='wrong_baseline' else START]; writes=[]; result={}
        answers=iter(['ON','1','q' if mode=='cancel' else 'RESTORE','0'])
        def fake(cmd):
            if cmd==b'\x6e': return 0x7e,b'\x12'
            if cmd==READ: return 0x72,state[0]
            if cmd==b'\x6b': return 0x7b,SUB
            if cmd==STATUS:
                if mode=='status_NAK': return 5,b'\x00'
                return 0x7d,FLAGS if not(mode=='flags_changed' and writes) else FLAGS[:-1]+b'\x01'
            if cmd==FIRST:
                writes.append(cmd)
                if mode=='write_NAK': return 5,b'\x01'
                if mode=='timeout': raise TimeoutError('simulated')
                if mode!='unexpected': state[0]=BASE
                return 4,b''
            raise AssertionError(cmd)
        try: experiment(fake,lambda _:next(answers),lambda **kw:result.update(kw))
        except (ValueError,TimeoutError): assert mode not in ('success','status_NAK','cancel')
        assert writes==([] if mode in ('wrong_baseline','cancel') else [FIRST]), (mode,writes)
        if mode in ('success','status_NAK'):
            assert result['restoration']=='verified'
            assert result['flags_verified']==(mode=='success')
    print('8 offline scenarios passed.')

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port',default='<redacted-serial-port>')
    ap.add_argument('--self-test',action='store_true')
    args=ap.parse_args()
    if args.self_test: self_test(); return
    import serial
    now=datetime.now().astimezone()
    path=Path(f'pvm_volume_restore_{now:%Y%m%d_%H%M%S}.json')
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
                if cmd not in (READ,b'\x6b',b'\x6e',STATUS,FIRST): raise ValueError('Command not allowed')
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
