from pathlib import Path as P
import json,subprocess as sp,sys
w=P.cwd();base=w/'base'; xnu=base/'ios26-build/xnu-v64';obj=xnu/'obj/DEVELOPMENT_ARM64_BCM2837'
bindir=P('C:/Program Files/LLVM/bin')
clang=bindir/'clang.exe'
resource=sp.check_output([clang,'-print-resource-dir'],text=True).strip().replace('\\','/')
def conv(a):
 return a.replace('/mnt/',base.as_posix()+'/').replace('/usr/lib/llvm-21/lib/clang/21',resource).replace('/home/BUILD_USER/dada/features-r3/kernel/support/xnu-deps','G:/15系统/ios26-dada/sources/hakios-arm64e-dada/base/xnu-deps')
def unit(file,output):
 cpp=file.suffix=='.cpp'
 rec=json.loads((obj/('iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo.json' if cpp else 'bsd/DEVELOPMENT/hakios_dada_dpu.o.json')).read_text().strip().rstrip(','))
 args=rec['arguments'][1:]
 args[args.index(rec['file'])]=file.resolve().as_posix()
 args[args.index('-o')+1]=output.resolve().as_posix()
 hdr=P('../dada-port96c/newinc').resolve().as_posix()
 args=[conv(a) for a in args if not a.startswith('--ld-path=')]
 args[0:0]=['-I',hdr,'-I',hdr+'/dev','-iquote',str(xnu/'src'/('iokit/Kernel' if cpp else 'bsd/dev'))]
 args+=['-ferror-limit=4']
 r=sp.run([clang,*args],cwd=conv(rec['directory']),stdout=sp.PIPE,stderr=sp.STDOUT)
 text=r.stdout.decode(errors='replace')
 output.with_suffix('.log').write_text(text)
 if r.returncode:print('\n'.join(l for l in text.splitlines() if 'error:' in l)[:1200] or text[-500:])
 else:print('compiled',output,output.stat().st_size)
 return r.returncode
if __name__=='__main__':
 ok=True
 for f in sys.argv[1:]:
  file=P(f)
  ok &= unit(file,w/(file.stem+('.cpo' if file.suffix=='.cpp' else '.o')))==0
 sys.exit(0 if ok else 1)
