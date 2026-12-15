from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

import shutil,hashlib
for name,base in [('observed76',v),('observed77',w)]:
 target=w/'tmp'/name
 if not target.exists():shutil.copytree(base/'gpu-rt',target)
 f=target/'crates/metal2vulkan/src/tests/golden_hashes.rs'
 s=(base/'gpu-rt/crates/metal2vulkan/src/tests/golden_hashes.rs').read_text()
 f.write_text(s+'''
#[test]
fn compare_actual_outputs_offline() {
    let devices = devices();
    let observed = observe(DEFAULT, &devices);
    let committed = committed(DEFAULT).expect("original table");
    let diff = diff(&committed, &observed);
    eprintln!("real rows={} profiles={} skipped={} changed={} stale={}",
               observed.table.rows.len(), devices.len(), observed.skipped.len(),
               diff.changed.len(), diff.stale.len());
    std::fs::write("F:/dada-v77-work/'''+name+'''.tsv", observed.table.render(DEFAULT)).unwrap();
}
''',encoding='utf8',newline='\n')
 assert (target/'crates/metal2vulkan/tests/golden_hashes.tsv').read_bytes()==(v/'gpu-rt/crates/metal2vulkan/tests/golden_hashes.tsv').read_bytes()
