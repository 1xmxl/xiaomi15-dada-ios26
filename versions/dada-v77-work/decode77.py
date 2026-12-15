from pathlib import Path
import os,sys,hashlib,subprocess,re,json,collections,concurrent.futures as cf
w=Path(__file__).resolve().parent
linux=os.name!='nt'
root=w.parent
def sha(d):return hashlib.sha256(d).hexdigest()
def source(b):
 exts='.c .h .hpp .cpp .cc .m .mm .rs .s .S .inc .metal .cl .py .sh .glsl .hlsl .def .in .cxx .asm .inl .ps1'.split()
 for p in b.rglob('*'):
  if p.suffix not in exts or not p.is_file() or set(p.parts)&{'.git','target','ios-target','target-control','__pycache__','builddir'}:continue
  d=p.read_bytes()
  yield [str(p),sha(d),d.count(b'\n'),*[len(re.findall(regex,d)) for regex in (rb'\b(?:memcpy|memmove|bcopy|copyin|copyout|memset)\s*\(',rb'\b\w*(?:[Ll]ock|[Ww]ait|[Ss]leep|barrier|atomic)\w*\s*\(',rb'\b(?:IOLog|say|printf|NBLOG|kprintf)\s*\(')]]
def obj(p):
 p=Path(p)
 name=str(p.relative_to(root)) if p.is_relative_to(root) else str(p)
 blob=p.read_bytes()
 key=sha(blob)
 args=['llvm-objdump','--mattr=+v8.5a,+pauth,+lse,+rcpc,+crypto,+fp16fml,+fullfp16,+aes,+sha3,+crc,+dotprod','-d','--no-show-raw-insn',str(p)]
 txt=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True).stdout
 stats=collections.Counter()
 for m in re.finditer(rb'^\s*[0-9a-f]+:\s+(\S+)',txt,re.M):stats[m[1].decode()]+=1
 return dict(name=name,file_hash=key,disasm_hash=sha(txt),insns=sum(stats.values()),unknown=stats['<unknown>'],ops=dict(stats))
if linux:
 roots=[root/'xnu-v64/src',root/'dada-v76/mesa/src',w]
 roots.extend([root/f'dada-v{i}' for i in (68,71,73,74,75)])
 roots.extend([root/'dada-v73-usblog',root/'dada-v69-performance'])
 lists={v:(root/v/'link.filelist').read_text().splitlines() for v in ('dada-v73-usblog','dada-v74','dada-v75','dada-v77') if (root/v/'link.filelist').exists()}
 targets=sorted(set(i for ls in lists.values() for i in ls))
 targets+=list(w.glob('*-kernel'))+[root/'dada-v73-usblog/dada-v73-usblog-kernel',root/'dada-v74/dada-v74-kernel',root/'dada-v75/dada-v75-kernel',root/'v76-metal/RedwoodMetal.unsigned',root/'v77-metal/RedwoodMetal.unsigned']
 targets+=sorted(f for f in (w/'boot').rglob('*') if f.is_file())
 with cf.ThreadPoolExecutor(max_workers=4) as pool: res=list(pool.map(obj,targets))
 (w/'decoded.json').write_text(json.dumps(dict(lists=lists,objects=res)))
 print('objects',len(res),'instructions incl. duplicates',sum(x['insns'] for x in res),flush=True)
else:
 roots=[Path('G:/15系统/ios26-dada/sources/hakios-arm64e-dada'),root/'dada-v76-work/gpu-bridge',root/'dada-v76-work/gpu-rt']
for b in roots:assert b.is_dir(),b
res=[r for b in roots for r in source(b)]
print('sources',len(res),sum(x[2] for x in res))
(w/('linux-sources.json' if linux else 'win-sources.json')).write_text(json.dumps(res))
