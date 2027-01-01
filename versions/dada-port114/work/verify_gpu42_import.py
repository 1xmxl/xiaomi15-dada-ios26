"""Exercise GPU42's actual import decision on the host without a phone."""
from collections import Counter
from pathlib import Path
import argparse, struct, time, hashlib, random
from test_gpu106 import corpus, import_engine, g

def main(seconds):
    original=Path('F:/dada106/new-libvulkan_freedreno.dylib').read_bytes()
    candidate=g.patch_turnip(original)
    print('Start', time.ctime(), 'unrelocated driver',hashlib.sha256(candidate).hexdigest(),flush=True)
    run,flush=import_engine(candidate)
    records=corpus()
    rng=random.Random(107)
    count=Counter()
    start=time.monotonic()
    report=start+300
    while True:
        rng.shuffle(records)
        for record in records:
            p=bytearray(record)
            stage=struct.unpack_from('<I',p,260)[0]
            binary=struct.unpack_from('<I',p,268)[0]
            assert stage in (0,4,5) and not any(p[424:428])
            # Reference lengths follow GPU42's serialized fields. Check the
            # secondary program independently of the import instructions.
            pos=268+1652+binary+1440
            if stage==0:
                assert p[180]&56==0 and not any(p[pos+156:pos+160])
                assert pos+1652+struct.unpack_from('<I',p,pos)[0]+1==len(p)
            else:
                assert pos+1+16*(stage==4)==len(p)
            length=rng.randrange(len(p)+96,4194305)
            key,kind=(32 if stage==5 else 33),0
            case=rng.randrange(12)
            if case==0:
                kind=rng.choice([-1,1,2])
            elif case==1:
                length=rng.randrange(4194305,1<<26)
            elif case==2:
                key=rng.choice([16,20,32,34,64])
            elif case==3:
                struct.pack_into('<I',p,424,rng.randrange(1,16385))
            elif case==4 and stage==0:
                struct.pack_into('<I',p,pos+156,rng.randrange(1,16385))
            elif case==5:
                p[-17 if stage==4 else -1]=1
            elif case==6 and stage==0:
                p[180]|=rng.choice([8,16,32])
            elif case==7:
                p.extend(bytes(rng.randrange(1,1025)))
                length=max(length,len(p)+96)
            elif case==8:
                # A complete supported program may vary in length.
                n=rng.randrange(1,81)*128
                p[1920:1920+binary]=bytes(n)
                struct.pack_into('<I',p,268,n)
                length=max(length,len(p)+96)
            elif case==9 and stage==0:
                n=rng.randrange(1,36)*128
                p[pos+1652:-1]=bytes(n)
                struct.pack_into('<I',p,pos,n)
                length=max(length,len(p)+96)
            accepted=stage in (0,4) and len(p)<=12288 and (case>=8 or (stage==4 and case in (4,6)))
            assert run(bytes(p),kind,key,length)==accepted,(case,stage,len(p),count)
            count['eager' if accepted else 'deferred']+=1
        # The Windows Unicorn build accumulates code translations across
        # emu_start calls. Discard host translations between corpus blocks.
        flush()
        now=time.monotonic()
        if now>=report or now-start>=seconds:
            print(time.ctime(),int(now-start),'seconds',dict(count),flush=True)
            report=now+300
        if now-start>=seconds:
            break
    print('PASS',sum(count.values()),'cache decisions')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--seconds',type=int,default=0)
    main(parser.parse_args().seconds)
