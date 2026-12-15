from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

import difflib
base=Path('gpu-rt/crates/metal2vulkan/src/lower/raytracing')
patch=''
for f,old,new in [
 ('emit.rs','    Ok((word, cull_all, ccw))','''    // A constant ray flag mask must be legal even in a statically
    // unreachable traversal block. The independent cull_all predicate
    // already suppresses that traversal and returns a miss.
    let word = fb.select(all_skipped, zero, word)?;
    Ok((word, cull_all, ccw))'''),
 ('emit/tests.rs','''                            if cull_all {
                                continue;''','''                            // Validate dead traversal operands too: spirv-val
                            // inspects constant masks even in unreachable blocks.
                            assert_ne!(got[0] & (SKIP_TRIANGLES | SKIP_AABBS),
                                       SKIP_TRIANGLES | SKIP_AABBS, "{case}");
                            if cull_all {
                                continue;''')]:
 path=base/f
 s=(v/path).read_text()
 assert s.count(old)==1
 t=s.replace(old,new);(w/path).write_text(t,encoding='utf8',newline='\n')
 patch+=''.join(difflib.unified_diff(s.splitlines(True),t.splitlines(True),'a/'+path.as_posix(),'b/'+path.as_posix()))
(w/'ray77.diff').write_text(patch,encoding='utf8',newline='\n')
