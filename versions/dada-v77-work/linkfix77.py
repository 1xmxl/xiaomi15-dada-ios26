from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

import difflib,shutil
base=Path('gpu-rt/crates')
rel='metal2vulkan/src/'
diff=''
def save(path,s):
 global diff
 f=base/path; t=(v/f).read_text(encoding='utf8')
 (w/f).write_text(s,encoding='utf8',newline='\n')
 diff+=''.join(difflib.unified_diff(t.splitlines(True),s.splitlines(True),'a/'+f.as_posix(),'b/'+f.as_posix()))
def read(path):return (v/base/path).read_text(encoding='utf8')
# Restore the serializer completely. Use a unique cache version, separate from the discarded unroll candidate.
shutil.copy2(v/base/rel/'spirv/serialize/mod.rs',w/base/rel/'spirv/serialize/mod.rs')
save(rel+'cache/mod.rs',read(rel+'cache/mod.rs').replace('SEMANTICS_VERSION: u32 = 2303','SEMANTICS_VERSION: u32 = 2305'))
f='metal2vulkan-air/src/canon/link.rs'
s=read(f);a=s.index('        let by_name = linked');b=s.index('        let wanted:',a)
s=s[:a]+s[b:];s=s.replace('f.resolves_references && (*f.name == *wanted || (!by_name && only_one))','f.resolves_references && *f.name == *wanted')
assert 'only_one' not in s
save(f,s)
f=rel+'pipeline/compile.rs'
s=read(f);a=s.index('    // NX789J/dada: fallback');b=s.index('    while let Some(reach)',a)
s=s[:a]+'''    // Older RenderBox descriptors could lose specializedName on the way to
    // the bridge. Restrict the compatibility alias to that fragment and its
    // one private effect. Never infer a target for a compute or nested stub.
    let effect_alias = matches!(linked, [s] if s.key.list == LinkedList::PrivateFunctions
        && s.key.specialized_name.is_none() && s.key.name != "custom_fn")
        && !tables
        && matches!(abi.entries.as_slice(), [entry]
            if matches!(entry.stage, AbiStage::Fragment { .. })
            && entry.name == DiagName::new("custom_effect_fragment"))
        && queue.len() == 1
        && matches!(queue.front(), Some(Reach::Name(n)) if &**n == b"custom_fn");
'''+s[b:]
s=s.replace('            let key = &s.key;\n            let reached = match &reach {','''            let key = &s.key;
            let link_name = if effect_alias { "custom_fn" } else { key.link_name() };
            let reached = match &reach {''',1)
s=s.replace('key.list.resolves_references() && key.link_name().as_bytes() == &**name','key.list.resolves_references() && link_name.as_bytes() == &**name',1)
s=s.replace('            let link_name = key.link_name();\n','',1)
assert 'only_one' not in s and 'let link_name = if effect_alias' in s
save(f,s)
f=rel+'tests/engine_specialized_name.rs'
s=read(f)+r'''
#[test]
fn v77_private_effect_alias_is_confined_to_renderbox() {
    use crate::air::abi::Stage as A;
    use crate::pipeline::LinkedList;
    let (caller, functions) = fixtures().expect("llvm-as is required for this regression test");
    let mut abi = crate::air::decode(&caller, &mut meter()).unwrap().abi;
    abi.entries.truncate(1);
    abi.visible_function_refs.retain(|r| &*r.symbol.0 == b"custom_fn");
    assert_eq!(abi.visible_function_stubs().count(), 1);
    let fc = FunctionConstantValues::defaults();
    let mut s = LinkedSource::new("base_fn", &functions, &fc);
    s.key.list = LinkedList::PrivateFunctions;
    let names = |abi: &crate::air::abi::AirAbi, s: &[LinkedSource<'_>]| {
        crate::pipeline::compile::linked_modules(abi, s, &mut meter()).unwrap()
            .into_iter().flat_map(|m| m.functions.into_iter().map(|f| f.name)).collect::<Vec<_>>()
    };
    let one = std::slice::from_ref;
    assert!(names(&abi, one(&s)).is_empty());
    abi.entries[0].name = DiagName::new("custom_effect_fragment");
    assert!(names(&abi, one(&s)).is_empty());
    abi.entries[0].stage = A::Fragment { early_fragment_tests: false };
    assert_eq!(names(&abi, one(&s)), vec![Box::<[u8]>::from(&b"custom_fn"[..])]);
    s.key.specialized_name = Some("unrelated");
    assert!(names(&abi, one(&s)).is_empty());
    s.key.specialized_name = None;
    s.key.list = LinkedList::Functions;
    assert!(names(&abi, one(&s)).is_empty());
    s.key.list = LinkedList::PrivateFunctions;
    abi.entries[0].name = DiagName::new("other");
    assert!(names(&abi, one(&s)).is_empty());
    s.key.specialized_name = Some("custom_fn");
    assert_eq!(names(&abi, one(&s)).len(), 1);
}
'''
s=s.replace('    let one = std::slice::from_ref;\n','').replace('one(&s)','std::slice::from_ref(&s)')
save(f,s)
(w/'linkfix77.diff').write_text(diff,encoding='utf8',newline='\n')
