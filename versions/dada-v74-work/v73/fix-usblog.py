from pathlib import Path
import os,runpy,difflib,subprocess,shlex,shutil
w=Path(__file__).resolve().parent
base=w.parent/'dada-v73'
v=runpy.run_path(str(w.parent/'build-v71-kernel.py'))
cc=v['compile_unit']
cc.__globals__['WORK']=w
shutil.copy2(base/'redwood_gpu_zpool.inc',w)
s=orig=(base/'RedwoodGPU.cpp').read_text()
for prefix in ('v73 gpu us=', 'RedwoodGPU: pid %d gemNew rejected size'):
    a='IOLog("'+prefix
    assert s.count(a)==1
    s=s.replace(a,'redwood_tl("'+prefix)
a='ret = gemNew(&r.gemNew);'
assert s.count(a)==1
s=s.replace(a,a+r'''
		if (ret != kIOReturnSuccess) {
			static uint32_t v73Failures;
			if (__atomic_fetch_add(&v73Failures, 1u, __ATOMIC_RELAXED) < 32) {
				uint64_t at;
				absolutetime_to_nanoseconds(mach_absolute_time(), &at);
				redwood_tl("v73 gemfail us=%llu pid=%d bytes=%llu ret=%#x\n",
				    at / 1000, proc_selfpid(), (unsigned long long)r.gemNew.size, (unsigned)ret);
			}
		}''')
(w/'v73-usblog.diff').write_text(''.join(difflib.unified_diff(orig.splitlines(True),s.splitlines(True),'a/RedwoodGPU.cpp','b/RedwoodGPU.cpp')))
_,gpu=cc(('iokit/DEVELOPMENT/RedwoodGPU.cpo','iokit/Kernel/RedwoodGPU.cpp',s,[]))
obj=v['XNU_OBJ']
libs=v['LIBS']
files=(base/'link.filelist').read_text().splitlines()
i,=[i for i,p in enumerate(files) if Path(p).name=='RedwoodGPU.cpo']
files[i]=gpu
ls=w/'link.filelist'
ls.write_text('\n'.join(files)+'\n')
out=w/'dada-v73-usblog-kernel'
flags=shlex.split((obj/'.LDFLAGS').read_text().strip('\0\n'))
subprocess.run([*flags,f'-Wl,-filelist,{ls}',str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a'),'-o',str(out)],cwd=obj,check=True)
assert b'v73 gemfail us=' in out.read_bytes()
print(out,out.stat().st_size)