from pathlib import Path
import re,runpy,hashlib,json,subprocess as sp,difflib,shlex
w=Path.cwd()
root=w.parent
v=runpy.run_path(str(root/'build-v71-kernel.py'))
src=v['XNU_SRC'];obj=v['XNU_OBJ'];libs=v['LIBS']
cc=v['compile_unit'];cc.__globals__['WORK']=w
rm=w/'rm/patches/xnu-12377'
p=w/'p82'
def diff(name,a,b):
 (w/(name+'.patch')).write_text(''.join(difflib.unified_diff(a.splitlines(True),b.splitlines(True),'a/'+name,'b/'+name)))
def unit(name,txt):
 cpp=name.endswith('.cpp')
 target=('iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo' if cpp else 'bsd/DEVELOPMENT/hakios_dada_dpu.o')
 f=Path(cc((target,('iokit/Kernel/' if cpp else 'bsd/dev/')+name,txt,['-I',str(rm/'added/bsd'),'-I',str(rm/'added/bsd/dev')]))[1])
 dest=w/('port85-'+Path(name).stem+f.suffix);f.replace(dest)
 dis=sp.check_output(['llvm-objdump','-d',dest],text=True)
 assert not re.findall(r'\t(fadd|fsub|fmul|fdiv|scvtf|ucvtf|fcvtz|fmadd|fmsub|fcmp)\b',dis)
 return dest
hdr='MiniFramebufferIsland.h'
kernel=src/'iokit/Kernel'
orig=(kernel/hdr).read_text()
hh=(p/hdr).read_text()
hh=hh[:hh.index('static inline void\nfb_island_row(')]+orig[orig.index('static inline void\nfb_island_row_zc('):]
assert 'to[x] = black;' in hh and 'to[x] &= alpha' not in hh
assert 'H -34 V 140 H 34' in (w/'config.xml').read_text()
# Align the lower edge to the bottom of the 140px cutout reservation. Keep the 2622 layout intact.
hh=hh.replace('s->island = fb_island_capsule_of','const int32_t top = H == 2670u ? 140 - FB_ISLAND_HEIGHT : FB_ISLAND_TOP;\n\ts->island = fb_island_capsule_of').replace('(int64_t) FB_ISLAND_TOP *','(int64_t) top *').replace('(FB_ISLAND_TOP + FB_ISLAND_HEIGHT)','(top + FB_ISLAND_HEIGHT)')
(w/hdr).write_text(hh);diff(hdr,orig,hh)
dcs='MiniFramebufferDCS.inc'
(w/dcs).write_bytes((p/dcs).read_bytes())
fb='MiniIOMobileFramebuffer.cpp'
f0=(kernel/fb).read_text()
f=f0[:f0.index('/*\n * Xiaomi 15 resting')]+'''/* K90 geometry on the logical canvas. Dada zero-copy stores. */
static TUNABLE(uint32_t, gFBIsland, "fb_island", 1);
'''+f0[f0.index('#define SWAP_QUEUE'):]
f=f[:f.index('fb_island_shape_for_params(')]+'fb_island_shape_for_display(fWidth, fHeight, &shape) ||\n\t    '+f[f.index('!fb_island_box('):]
def sub(a,b):
 global f
 assert f.count(a)==1,a
 f=f.replace(a,b)
sub('if (fIsland.h != 0 && s->pixels() != NULL &&','''if (fIsland.h != 0 && s->pixels() != NULL &&
		    s->info.height >= (uint32_t)(fIsland.y0 + fIsland.h) &&
		    s->info.width >= (uint32_t)(fIsland.x0 + fIsland.w) &&''')
sub('static void\nsetNumber(', '#include "MiniFramebufferDCS.inc"\n\nstatic void\nsetNumber(')
sub('publishAccelerator(provider);','publishAccelerator(provider);\n\t\tdcs_start(provider);')
assert f==(root/'dada-port84'/fb).read_text()
(w/'v84.cpp').write_text(f)
f=sp.check_output(['patch','--batch','-l','--fuzz=0','-o','-','-s','v84.cpp','retire.diff'],text=True)
diff(fb,f0,f)
dp='hakios_dada_dpu.c'
d0=(src/'bsd/dev'/dp).read_text();d=(p/dp).read_text();d=d0+d[d.index('\n/* INTF1 is DSI0 on dada.'):]
diff(dp,d0,d)
std=[unit(fb,f),unit(dp,d),unit('MiniAppleARMBacklight.cpp',(p/'MiniAppleARMBacklight.cpp').read_text())]
asm='osfmk/arm64/caches_asm.s'
pt=(rm/'arm64-perf-w51.patch').read_text().split('--- a/'+asm)[1].split('diff --git')[0]
Path('W51-cache.patch').write_text('--- a/'+asm+pt)
delta=sp.check_output(['patch','--fuzz=0','--batch','-s','-o','-',str(src/asm),'W51-cache.patch'],text=True)
std.append(Path(cc(('osfmk/DEVELOPMENT/caches_asm.o',asm,delta,[]))[1]))
base=[Path(i) for i in (root/'dada-v71/link.filelist').read_text().splitlines()]
gpu=[i for i in map(Path,(root/'dada-v66/link.filelist').read_text().splitlines()) if i.name in ('RedwoodGPU.cpo','hakios_dada_gpu.o')]
assert len(gpu)==2
g='RedwoodGPU.cpp'
g0=(kernel/g).read_text()
gt=g0.replace('"gpu_fence_uptime", 0','"gpu_fence_uptime", 1').replace('GPU_BUFFER_MAX          (256u << 20)','GPU_BUFFER_MAX          (512u << 20)')
assert 'GPU_BUFFER_MAX          (512u << 20)' in gt and '"gpu_fence_uptime", 1' in gt
diff(g,g0,gt)
std+=[i for i in gpu if i.name=='hakios_dada_gpu.o']+[unit(g,gt)]
for name in ['machine_cpuid','cpuid']:
 source='osfmk/arm/'+name+'.c'
 code=(w/source).read_text()
 if name=='cpuid':
  code=code.replace('static SECURITY_READ_ONLY_LATE(arm_cpu_info_t) cpuid_cpu_info;', '#define ID_AA64MMFR2_EL1_CCIDX_MASK (0xfull << 20)\nstatic SECURITY_READ_ONLY_LATE(arm_cpu_info_t) cpuid_cpu_info;')
 std.append(Path(cc(('osfmk/DEVELOPMENT/'+name+'.o',source,code,['-I',str(w/'osfmk')]))[1]))
def link(target,added):
 names={i.name.removeprefix('port85-') for i in added}
 assert len(names)==len(added)
 files=[f for f in base if f.name not in names]+added
 assert len(files)==len(set(files)) and all(i.is_file() for i in files)
 ls=w/(target+'.filelist');ls.write_text(''.join(str(i)+'\n' for i in files))
 out=w/(target+'85-kernel')
 flags=shlex.split((obj/'.LDFLAGS').read_text().strip('\0\n'))
 sp.run([*flags,f'-Wl,-filelist,{ls}',str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a'),'-o',str(out)],cwd=obj,check=True)
 syms=sp.check_output(['llvm-nm',out],text=True)
 for n in ['MiniAppleARMBacklightStart','dada_o3_scan_ready','dcs_run','hakios_dada_panel_set_brightness','RedwoodGPUUserClient6submit']:
  assert n in syms,n
 for n in ['_hakios_nx789j_modem_init','_hakios_ipa_hw_start']:assert (n in syms)==(target=='cell')
 h=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
 (w/(target+'.json')).write_text(json.dumps({str(f):h(f) for f in [*files,out]},indent=2))
 print(target,h(out),len(files),flush=True)
link('display',std)
cell=[unit(i.name,i.read_text()) for i in sorted(p.iterdir()) if i.suffix in ('.cpp','.c') and i.name not in (fb,dp,'MiniAppleARMBacklight.cpp','blcheck.c')]
assert len(cell)==12,cell
link('cell',std+cell)

