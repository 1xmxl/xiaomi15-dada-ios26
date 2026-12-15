from pathlib import Path
s=Path('../dada-port85/build85.py').read_text()
exec(s[:s.index('hdr=')])
exec(s[s.index('def link('):s.index("link('display'")].replace("target=='cell'","target=='merged'").replace("+'85-kernel'","+'88-kernel'").replace("if f.name not in names","if f.name.removeprefix('port85-') not in names"))
v87=root/'dada-port87';rm=root/'dada-port86/rm/patches/xnu-12377'
base=list(map(Path,(v87/'gpu.filelist').read_text().splitlines()))
fb=unit('MiniIOMobileFramebuffer.cpp',Path('fb88.cpp').read_text())
psci=(v87/'psci_smp.c').read_text()
psci=re.sub('^#define hakios_fb_touch_kick .+$','extern void hakios_fb_touch_kick(void) __attribute__((weak));',psci,flags=re.M)
assert 'extern void hakios_fb_touch_kick' in psci
p=Path(cc(('osfmk/DEVELOPMENT/psci_smp.o','osfmk/arm64/psci_smp.c',psci,['-I',str(v87/'donor')]))[1])
assert '_hakios_fb_touch_kick' in sp.check_output(['llvm-nm','-u',p],text=True)
link('merged',[fb,p])

