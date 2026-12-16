#!/usr/bin/env python3
"""PVM-1953MD experimental absolute brightness command, guarded readback and relative restoration. No calibration, save or reset writes."""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

BASE = bytes.fromhex('01 08 00 08 00 08 00 00 00 08 00 00 00')
# Alternate 41 format is unverified; documented M2MD form was rejected.
FIRST = bytes.fromhex('41 04 07 F0')
RESTORE = bytes.fromhex('47 04 00 10')
TARGET = BASE[:5] + bytes.fromhex('07 F0') + BASE[7:]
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
            and state['6D FF']==hx(FLAGS))

def experiment(exchange, observe, update):
    original=read_state(exchange)
    repeat=read_state(exchange)
    update(baseline=original,baseline_repeat=repeat,restoration='not_attempted')
    if not all(expected_state(s,BASE) for s in (original,repeat)):
        raise ValueError('Unexpected baseline; no writes sent')
    if observe('Confirm PRESET ON (type ON): ')!='ON': return
    if observe('Confirm menu BRIGHT is 0 (type 0): ')!='0': return
    if observe('Type TEST to send one experimental absolute brightness -1 command: ')!='TEST': return
    if not expected_state(read_state(exchange),BASE):
        raise ValueError('State changed; no write sent')
    update(write_outcome='unknown',restoration='pending')
    code,data=exchange(FIRST)
    outcome='ACK' if (code,data)==(4,b'') else 'NAK' if code==5 else 'unknown'
    update(write_outcome=outcome)
    after=read_state(exchange); repeat=read_state(exchange)
    update(after=after,after_repeat=repeat)
    if all(expected_state(s,BASE) for s in (after,repeat)):
        update(restoration='not_needed',result='no_change')
        print(f'{outcome}; monitored registers unchanged. No further writes.')
        return
    if outcome!='ACK' or not all(expected_state(s,TARGET) for s in (after,repeat)):
        update(restoration='stopped_unexpected_change')
        raise ValueError('Unexpected result; no inverse or retry')
    update(result='target_verified_serial')
    if observe('Confirm menu BRIGHT is -1 (type -1, q to stop): ')!='-1': return
    update(result='target_verified_osd')
    if observe('Type RESTORE to send verified relative +1: ')!='RESTORE': return
    if not expected_state(read_state(exchange),TARGET):
        raise ValueError('State changed; no restoration write sent')
    update(restore_outcome='unknown')
    code,data=exchange(RESTORE)
    update(restore_outcome='ACK' if (code,data)==(4,b'') else 'NAK' if code==5 else 'unknown')
    final=read_state(exchange); repeat=read_state(exchange)
    update(final=final,final_repeat=repeat)
    if (code,data)!=(4,b'') or not all(expected_state(s,BASE) for s in (final,repeat)):
        update(restoration='stopped_unexpected_change')
        raise ValueError('Restoration not verified; no retries')
    update(restoration='verified_serial')
    osd=observe('Confirm restored menu BRIGHT (type 0): ')
    update(osd_restored=osd,restoration='verified' if osd=='0' else 'verified_serial_only')

def self_test():
    assert hx(frame(FIRST))=='02 06 01 41 41 04 07 F0 7C'
    assert hx(frame(RESTORE))=='02 06 01 41 47 04 00 10 5D'
    for mode in ('success','wrong_baseline','cancel','write_NAK','ACK_no_change','timeout','unexpected','flags_changed','cancel_restore','restore_NAK'):
        state=[TARGET if mode=='wrong_baseline' else BASE]; writes=[]; result={}
        answers=iter(['ON','0','q' if mode=='cancel' else 'TEST','-1','q' if mode=='cancel_restore' else 'RESTORE','0'])
        def fake(cmd):
            if cmd==b'\x6e': return 0x7e,b'\x12'
            if cmd==READ: return 0x72,state[0]
            if cmd==b'\x6b': return 0x7b,SUB
            if cmd==STATUS: return 0x7d,FLAGS if not(mode=='flags_changed' and writes) else FLAGS[:-1]+b'\x01'
            if cmd==FIRST:
                writes.append(cmd)
                if mode=='write_NAK': return 5,b'\x01'
                if mode=='timeout': raise TimeoutError('simulated')
                if mode=='unexpected': state[0]=BASE[:5]+b'\x07\xe0'+BASE[7:]
                elif mode!='ACK_no_change': state[0]=TARGET
                return 4,b''
            if cmd==RESTORE:
                writes.append(cmd)
                if mode=='restore_NAK': return 5,b'\x01'
                state[0]=BASE; return 4,b''
            raise AssertionError(cmd)
        try: experiment(fake,lambda _:next(answers),lambda **kw:result.update(kw))
        except (ValueError,TimeoutError): assert mode in ('wrong_baseline','timeout','unexpected','flags_changed','restore_NAK')
        assert writes==([] if mode in ('wrong_baseline','cancel') else [FIRST,RESTORE] if mode in ('success','restore_NAK') else [FIRST]), (mode,writes)
        if mode=='success': assert result['restoration']=='verified'
        if mode in ('write_NAK','ACK_no_change'): assert result['result']=='no_change'
    print('10 offline scenarios passed.')

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port',default='<redacted-serial-port>')
    ap.add_argument('--self-test',action='store_true')
    args=ap.parse_args()
    if args.self_test: self_test(); return
    import serial
    now=datetime.now().astimezone()
    path=Path(f'pvm_absolute_brightness_test_{now:%Y%m%d_%H%M%S}.json')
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
                if cmd not in (READ,b'\x6b',b'\x6e',STATUS,FIRST,RESTORE): raise ValueError('Command not allowed')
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
