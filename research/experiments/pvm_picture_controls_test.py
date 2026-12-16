#!/usr/bin/env python3
"""Guarded PVM-1953MD picture tests: restore contrast, then map selectors.
Only normal picture adjustments; no service, save, reset, or automatic retries.
"""
import argparse, json, time
from datetime import datetime
from pathlib import Path

BASE=bytes.fromhex('01 08 00 08 00 08 00 00 00 08 00 00 00')
SUB=bytes.fromhex('32 32 32 32')
FLAGS=bytes.fromhex('9F 11 41 11 69 00')
READ=b'\x62\x01'
QUERIES=((READ,0x72,13),(b'\x6b',0x7b,4),(b'\x6d\xff',0x7d,6))
CONTROLS=(('CHROMA',1),('PHASE',2),('APERTURE',8),('VOLUME',0x80))

def hx(b): return b.hex(' ').upper()
def frame(cmd):
    body=bytes([len(cmd)+2,1,0x41])+cmd
    return b'\x02'+body+bytes([-sum(body)&255])
def decode(raw):
    if len(raw)<6 or raw[0]!=2 or len(raw)!=raw[1]+3 or raw[2:4]!=b'\x41\x01' or sum(raw[1:])%256:
        raise ValueError('Invalid response framing/checksum')
    return raw[4],raw[5:-1]
def command(selector,delta):
    if selector not in (1,2,8,0x10,0x80) or delta not in (-1,1): raise ValueError('Write not allowed')
    return bytes([0x47,selector])+((delta*16)&0xfff).to_bytes(2,'big')
def replace_field(data,offset,value):
    return data[:offset]+value.to_bytes(2,'big')+data[offset+2:]
def snapshot(data=BASE): return {'62 01':hx(data),'6B':hx(SUB),'6D FF':hx(FLAGS)}
def state(exchange):
    result={}
    for cmd,reply,size in QUERIES:
        code,data=exchange(cmd)
        if code!=reply or len(data)!=size: raise ValueError('Unexpected inquiry: '+hx(cmd))
        result[hx(cmd)]=hx(data)
    return result

def experiment(exchange,ask,update):
    results=[]
    def record(**kw): update(results=results,**kw)
    def guard(expected):
        if exchange(b'\x6e')!=(0x7e,b'\x12') or state(exchange)!=expected:
            raise ValueError('Mode or baseline changed; no further writes')
    def stable():
        a=state(exchange)
        if state(exchange)!=a: raise ValueError('Unstable readback; no further writes')
        return a
    def write(selector,delta):
        cmd=command(selector,delta)
        record(pending_write=hx(cmd),write_outcome='unknown')
        try: reply=exchange(cmd)
        except BaseException:
            record(write_outcome='uncertain_no_retry')
            try: record(final=state(exchange))
            except Exception: pass
            raise
        record(write_outcome='ACK' if reply==(4,b'') else 'rejected_or_unexpected')
        actual=stable(); record(final=actual)
        if reply!=(4,b''): raise ValueError('Write not acknowledged; no retry')
        return actual
    original=stable(); record(baseline=original)
    neutral=snapshot(); contrast=snapshot(replace_field(BASE,9,0x0810))
    if original not in (neutral,contrast): raise ValueError('Unexpected baseline; no writes')
    guard(original)
    if ask('Confirm PRESET ON (type ON): ')!='ON': return
    if original==contrast:
        if ask('Confirm menu CONTRAST is +1 (type 1, or q to stop): ') not in ('1','+1'): return
        if ask('Type RESTORE to return contrast to 0: ')!='RESTORE': return
        guard(contrast)
        if write(0x10,-1)!=neutral: raise ValueError('Contrast restoration mismatch; no retry')
        obs=ask('Confirm menu CONTRAST is 0 (type 0): ')
        results.append(dict(control='CONTRAST',selector='10',offset=9,restored=True,osd_after=obs))
        record(contrast_restoration='verified_serial')
        if obs!='0': raise ValueError('Contrast menu restoration not confirmed; stopping')
    else:
        record(contrast_restoration='already_neutral')
    for name,selector in CONTROLS:
        guard(neutral)
        before=ask(f'{name}: enter current numeric menu value, s to skip, q to stop: ')
        if before is None: return
        if before.lower()=='s':
            results.append(dict(control=name,status='skipped')); record(); continue
        try: before_num=int(before)
        except ValueError: raise ValueError('Expected numeric menu value; no write')
        if ask(f'Type TEST to allow {name} +1: ')!='TEST': return
        guard(neutral)
        actual=write(selector,1)
        a=bytes.fromhex(neutral['62 01']); b=bytes.fromhex(actual['62 01'])
        changes=[i for i in range(1,13,2) if a[i:i+2]!=b[i:i+2]]
        entry=dict(control=name,selector=f'{selector:02X}',before=before_num,changed_offsets=changes,readback=actual,restored=False)
        results.append(entry); record()
        if actual['6B']!=neutral['6B'] or actual['6D FF']!=neutral['6D FF'] or b[0]!=a[0] or len(changes)!=1:
            raise ValueError('Unexpected change or no change; no inverse sent')
        offset=changes[0]; old=int.from_bytes(a[offset:offset+2],'big'); new=int.from_bytes(b[offset:offset+2],'big')
        entry.update(offset=offset,raw_before=f'{old:04X}',raw_after=f'{new:04X}'); record()
        if offset in (5,9) or any(r is not entry and r.get('offset')==offset for r in results) or new-old!=16:
            raise ValueError('Unexpected field or delta; no inverse sent')
        print(f'{name}: field offset {offset}, {old:04X} -> {new:04X}')
        after=ask(f'Enter menu {name} after adjustment (q to stop): ')
        entry['osd_after']=after; record()
        if after is None: return
        try: confirmed=int(after)==before_num+1
        except ValueError: confirmed=False
        if not confirmed: raise ValueError('OSD change not confirmed; no inverse sent')
        if ask(f'Type RESTORE to return {name} to its baseline: ')!='RESTORE': return
        guard(actual)
        if write(selector,-1)!=neutral: raise ValueError('Restoration mismatch; no retry')
        entry['restored']=True; record()
        restored=ask(f'Enter restored menu {name}: ')
        entry['osd_restored']=restored; record()
        if restored is None: return
        try: confirmed=int(restored)==before_num
        except ValueError: confirmed=False
        if not confirmed: raise ValueError('Restored menu value not confirmed; stopping')
        entry['status']='verified'; record()
    record(final=stable(),complete=True)

def self_test():
    assert hx(frame(command(0x10,-1)))=='02 06 01 41 47 10 0F F0 62'
    assert decode(bytes.fromhex('02 03 41 01 04 B7'))==(4,b'')
    for mode in ('success','neutral','wrong_baseline','cancel','nak','timeout','wrong_field','other_change','no_change','osd_mismatch','inverse_nak','skip'):
        current=[BASE if mode=='neutral' else replace_field(BASE,9,0x0810)]
        if mode=='wrong_baseline': current[0]=replace_field(BASE,5,0x0810)
        writes=[]; result={}; offsets={0x10:9,1:1,2:3,8:7,0x80:11}
        answers=['ON']+([] if mode=='neutral' else ['1','RESTORE','0'])
        for name,sel in CONTROLS:
            answers+=['s'] if mode=='skip' else ['0','TEST','2' if mode=='osd_mismatch' else '1','RESTORE','0']
        if mode=='cancel': answers=['q']
        it=iter(answers)
        def fake(cmd):
            if cmd==b'\x6e': return 0x7e,b'\x12'
            if cmd==READ: return 0x72,current[0]
            if cmd==b'\x6b': return 0x7b,SUB if not(mode=='other_change' and len(writes)>1) else b'\x31'+SUB[1:]
            if cmd==b'\x6d\xff': return 0x7d,FLAGS
            writes.append(cmd); sel=cmd[1]; delta=1 if cmd[2:]==b'\x00\x10' else -1
            if sel!=0x10:
                if mode=='nak' or (mode=='inverse_nak' and delta==-1): return 5,b'\x01'
                if mode=='timeout': raise TimeoutError('simulated')
                if mode=='no_change': return 4,b''
            off=5 if mode=='wrong_field' and sel!=0x10 else offsets[sel]
            old=int.from_bytes(current[0][off:off+2],'big'); current[0]=replace_field(current[0],off,old+16*delta)
            return 4,b''
        try: experiment(fake,lambda _:next(it),lambda **kw:result.update(kw))
        except (ValueError,TimeoutError): assert mode not in ('success','neutral','skip','cancel'),mode
        if mode in ('success','neutral','skip'): assert result['complete'] and current[0]==BASE
        if mode in ('wrong_baseline','cancel'): assert not writes
        if mode in ('nak','timeout','wrong_field','other_change','no_change','osd_mismatch'): assert len(writes)==2,(mode,writes)
        if mode=='inverse_nak': assert len(writes)==3
    print('12 offline scenarios passed.')

def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--port',default='<redacted-serial-port>'); ap.add_argument('--self-test',action='store_true'); args=ap.parse_args()
    if args.self_test: self_test(); return
    import serial
    now=datetime.now().astimezone(); path=Path(f'pvm_picture_controls_test_{now:%Y%m%d_%H%M%S}.json')
    log=dict(model='PVM-1953MD',port=args.port,started=now.isoformat(),events=[])
    def save():
        tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(log,indent=2)+'\n'); tmp.replace(path)
    def update(**kw): log.update(kw); save()
    def event(**kw): log['events'].append(kw); save()
    def ask(prompt):
        while True:
            a=input(prompt).strip()
            if a:
                event(prompt=prompt,observation=a); return None if a.lower()=='q' else a
    save()
    try:
        with serial.Serial(args.port,9600,bytesize=serial.EIGHTBITS,parity=serial.PARITY_EVEN,stopbits=serial.STOPBITS_ONE,timeout=.08,write_timeout=1,xonxoff=False,rtscts=False,dsrdtr=False) as ser:
            ser.rts=True; time.sleep(.1)
            allowed={c for c,_,_ in QUERIES}|{b'\x6e'}|{command(s,d) for s in (1,2,8,0x10,0x80) for d in (-1,1)}
            def exchange(cmd):
                if cmd not in allowed: raise ValueError('Command not allowed')
                tx=frame(cmd); raw=bytearray(); start=time.monotonic()
                try:
                    ser.reset_input_buffer(); ser.write(tx); ser.flush(); deadline=time.monotonic()+1
                    while time.monotonic()<deadline:
                        b=ser.read(1)
                        if not b or (not raw and b!=b'\x02'): continue
                        raw.extend(b)
                        if len(raw)>=2 and len(raw)==raw[1]+3: break
                    code,data=decode(bytes(raw)); event(command=hx(cmd),tx=hx(tx),rx=hx(raw),reply=f'{code:02X}',data=hx(data),elapsed_ms=round((time.monotonic()-start)*1000,2)); print(f'{hx(cmd)} -> {hx(raw)}'); return code,data
                except BaseException as exc:
                    event(command=hx(cmd),tx=hx(tx),rx=hx(raw),error=repr(exc)); raise
                finally: time.sleep(.06)
            experiment(exchange,ask,update)
    except (Exception,KeyboardInterrupt) as exc:
        update(error=repr(exc)); print('Stopped:',exc)
    finally:
        save(); print('Log:',path.resolve()); print('No automatic retries; review log before further writes.')
if __name__=='__main__': main()
