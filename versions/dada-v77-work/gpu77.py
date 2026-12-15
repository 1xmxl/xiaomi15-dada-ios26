from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

import difflib,shutil
for folder in ['gpu-rt','gpu-bridge']:
 if not (w/folder).exists():shutil.copytree(v/folder,w/folder)
base=Path('gpu-rt/crates/metal2vulkan/src')
patch=''
def edit(name,old,new):
 global patch
 path=base/name;s=(v/path).read_text();assert s.count(old)==1
 t=s.replace(old,new)
 (w/path).write_text(t,encoding='utf8',newline='\n')
 patch+=''.join(difflib.unified_diff(s.splitlines(True),t.splitlines(True),'a/'+path.as_posix(),'b/'+path.as_posix()))
edit('cache/mod.rs','SEMANTICS_VERSION: u32 = 2303','SEMANTICS_VERSION: u32 = 2304')
anchor='pub fn serialize(m: TypedModule) -> BResult<RelocatableModule> {'
edit('spirv/serialize/mod.rs',anchor,'''fn prefer_driver_unrolling(m: &TypedModule) -> bool {
    // An AIR full-unroll hint on nested image filters can replicate the
    // fetch/convert body thousands of times on A8xx. Leave the choice to
    // the backend on heavily unrolled compute kernels. Preserve explicit
    // disable, counted unrolling, sparse fetches and helpers.
    if m.entry.model != ExecModel::GLCompute
        || m.functions.len() != 1
        || m.loops.len() < 8
        || !m.loops.iter().all(|l| l.unrolling == Unrolling::Unroll)
    {
        return false;
    }
    let mut fetches = 0;
    let mut stores = 0;
    for block in &m.blocks {
        for node in &block.insts {
            match &node.inst {
                Inst::ImageFetch { sparse: true, .. } => return false,
                Inst::ImageFetch { sparse: false, .. } => fetches += 1,
                Inst::ImageWrite { .. } => stores += 1,
                _ => {}
            }
        }
    }
    fetches >= 2 && stores == 1
}

'''+anchor)
s=(w/base/'spirv/serialize/mod.rs').read_text()
# Keep the serializer's own documentation attached to the public API.
a=s.index('fn prefer_driver_unrolling')
b=s.index(anchor)
k=s.rfind('\n\n',0,a)+2
s=s[:k]+s[a:b]+s[k:a]+s[b:]
s=s.replace('    let mut controls: Vec<(BlockId, Unrolling)> = m','    let driver_loops = prefer_driver_unrolling(&m);\n    let mut controls: Vec<(BlockId, Unrolling)> = m',1)
s=s.replace('.filter(|l| l.unrolling != Unrolling::Driver)', '.filter(|l| !driver_loops && l.unrolling != Unrolling::Driver)',1)
path=base/'spirv/serialize/mod.rs'
(w/path).write_text(s,newline='\n')
patch=patch[:patch.index('--- a/'+path.as_posix())]+''.join(difflib.unified_diff((v/path).read_text().splitlines(True),s.splitlines(True),'a/'+path.as_posix(),'b/'+path.as_posix()))
(w/'translator77.diff').write_text(patch,newline='\n')
for old,new in [('rust76.ps1','rust77.ps1'),('env-rust.ps1','env-rust.ps1')]:
 s=(v/old).read_text(encoding='utf-8-sig').replace('dada-v76-work','dada-v77-work').replace(' | python - ',' | python.exe -B - ')
 (w/new).write_text(s,encoding='utf-8-sig')
s=(w/'link.ps1').read_text(encoding='utf-8-sig').replace('$v76Work = \'F:\\dada-v76-work\'','$v76Work = $PSScriptRoot')
(w/'link77.ps1').write_text(s,encoding='utf-8-sig')
