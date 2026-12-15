import runpy,subprocess as sp, pathlib,shutil, re
from pathlib import Path
w=Path.cwd()/'p82'; root=w.parent.parent
v=runpy.run_path(str(root/'build-v71-kernel.py')); cc=v['compile_unit'];cc.__globals__['WORK']=w
rm=w/'rm/patches/xnu-12377/added';kk=w/'kk/xnu/files/iokit/Kernel'
def build(name,s,cpp=False):
 src='iokit/Kernel/'+name+'.cpp' if cpp else 'bsd/dev/'+name+'.c'
 try:
  f=Path(cc(('iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo' if cpp else 'bsd/DEVELOPMENT/hakios_dada_dpu.o',src,s,['-I',str(rm/'bsd'),'-I',str(rm/'bsd/dev')]))[1])
  dest=w/(name+('.cpo' if cpp else '.o'));f.replace(dest)
  print(dest.name,dest.stat().st_size)
 except sp.CalledProcessError:print('FAIL',name)
if __name__=='__main__':
 for f in ('hakios_bb_qmux','hakios_ipa_v55','hakios_bb_efs','hakios_nx789j_tftp','hakios_nx789j_modem','HakiosBaseband'):
  cpp=f=='HakiosBaseband'
  src=rm/('iokit/Kernel/'+f+'.cpp' if cpp else 'bsd/dev/'+f+'.c')
  build(f,src.read_text(),cpp)
