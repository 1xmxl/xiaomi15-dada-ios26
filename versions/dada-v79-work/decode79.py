from pathlib import Path
import subprocess,hashlib,json,re,collections,os
w=Path(__file__).resolve().parent
root=w.parent;base=root/'dada-v78'
items=(w/'link.filelist').read_text().splitlines()
baseline=(base/'link.filelist').read_text().splitlines()
before=json.loads((base/'inputs78.json').read_text())
after=json.loads((w/'inputs79.json').read_text())
assert len(items)==len(baseline)==1137
delta=[a for a,b in zip(items,baseline) if a!=b]
assert len(delta)==4
assert all(Path(a).name==Path(b).name for a,b in zip(items,baseline))
for f,k in after.items():
 assert hashlib.sha256(Path(f).read_bytes()).hexdigest()==k
 if f in before:assert k==before[f]
assert len(set(after)&set(before))==1135 and len(after)==1140
def decode(path):
 cmd=['llvm-objdump','--mattr=+v8.5a,+pauth,+lse,+rcpc,+crypto,+fp16fml,+fullfp16,+aes,+sha3,+crc,+dotprod','-d',str(path)]
 proc=subprocess.Popen(cmd,stdout=subprocess.PIPE)
 cnt=collections.Counter();unknown=collections.Counter()
 for line in proc.stdout:
  m=re.match(rb'^\s*[a-f0-9]+:\s+([a-f0-9]{8}|[a-f0-9]{2}(?: [a-f0-9]{2}){3})\s+(\S+)',line)
  if not m:continue
  op=m[2].decode();cnt[op]+=1
  if op=='<unknown>':unknown[m[1].decode()]+=1
 assert proc.wait()==0 and cnt
 print(path.name,sum(cnt.values()),cnt['<unknown>'],flush=True)
 return dict(count=sum(cnt.values()),ops=cnt,unknown=unknown)
res={Path(f).name:decode(Path(f)) for f in [*delta,w/'dada-v79-kernel',base/'dada-v78-kernel',w/'RedwoodMetal',w/'RedwoodMetal.unsigned',w/'NativeBridgeMetalFrontend.o']}
assert res['dada-v79-kernel']['unknown']==res['dada-v78-kernel']['unknown']
assert res['RedwoodMetal']==res['RedwoodMetal.unsigned']
(w/'decoded79.json').write_text(json.dumps(res,indent=2))
print('1133 objects and two libraries unchanged. All 1140 hashes OK. Kernel unknown word histograms match; signed and unsigned Metal opcode histograms match.')
