from pathlib import Path
import sys,os,json,re,struct,runpy
b80=Path('F:/dada-v80-work');w=b80.parent/'dada-port81';p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v80-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

b79=w.parent/'dada-v79-work'
src=Path('G:/15系统/ios26-dada/sources')
import difflib,shutil
z=w.parent/'dada-port83';z.mkdir(exist_ok=True)
for folder in ['gpu-rt','gpu-bridge']:
 if not (z/folder).exists():shutil.copytree(b77/folder,z/folder)
patch=''
def edit(name,a):
 global patch
 path=z/name; old=(b77/name).read_text(encoding='utf8')
 assert a!=old
 path.write_bytes(a.encode())
 patch+=''.join(difflib.unified_diff(old.splitlines(True),a.splitlines(True),'a/'+name,'b/'+name))
d=Path('rm/patches/gpu2/t125-metal2vulkan-nx789j.patch').read_text()
rt='gpu-rt/crates/'
air=rt+'metal2vulkan-air/src/'
mt=rt+'metal2vulkan/src/'
f=air+'lib.rs'
edit(f,(b77/f).read_text()+r'''
/// Restrict NX789J t125's single-function fallback to the icon renderer.
pub fn icon_renderbox() -> bool {
    static MODE: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *MODE.get_or_init(|| {
        #[cfg(target_os = "ios")]
        {
            unsafe extern "C" { fn getprogname() -> *const std::ffi::c_char; }
            // SAFETY: libSystem owns this NUL-terminated process name.
            let p = unsafe { getprogname() };
            !p.is_null() && unsafe { std::ffi::CStr::from_ptr(p) }.to_bytes() == b"iconservicesagent"
        }
        #[cfg(not(target_os = "ios"))]
        { std::env::current_exe().ok().and_then(|p| p.file_stem().map(|n| n == "iconservicesagent")).unwrap_or(false) }
    })
}
''')
f=air+'canon/link.rs';s=(b77/f).read_text()
o=(v/f).read_text();a=o[o.index('        let by_name = linked'):o.index('        let wanted:',o.index('        let by_name = linked'))]
assert all('+'+l in d for l in a.splitlines() if l.strip())
s=s.replace('        let wanted: &[u8] = &symbol.0;', '        let icon_fallback = if crate::icon_renderbox() {\n'+''.join('    '+i+'\n' for i in a.splitlines())+'            !by_name && only_one\n        } else { false };\n        let wanted: &[u8] = &symbol.0;',1)
s=s.replace('f.resolves_references && *f.name == *wanted','f.resolves_references && (*f.name == *wanted || icon_fallback)',1)
edit(f,s)
f=mt+'pipeline/compile.rs';s=(b77/f).read_text()
a=d.index('+    // NX789J/dada: fallback when RenderBox');b=d.index('     while let Some(reach)',a)
ins=''.join(x[1:] for x in d[a:b].splitlines(True) if x.startswith('+'))
assert 'if resolving.len() == 1' in ins
s=s.replace('    // Older RenderBox descriptors',ins.replace('    {\n','    let icon = air::icon_renderbox();\n    if icon {\n',1)+'    // Older RenderBox descriptors',1).replace('let effect_alias = matches!(linked','let effect_alias = !icon && matches!(linked',1)
edit(f,s)
f=mt+'tests/engine_specialized_name.rs';s=(b77/f).read_text()
i=s.index('fn v77_private_effect_alias_is_confined_to_renderbox()');j=s.index('    assert!(names(&abi',i)
s+= '\n#[test]\nfn port83_icon_renderbox_route() {'+s[s.index('{',i)+1:j]+r'''    abi.entries[0].stage = A::Fragment { early_fragment_tests: false };
    abi.entries[0].name = DiagName::new("custom_effect_fragment");
    let icon = crate::air::icon_renderbox();
    let expected = if icon { "base_fn" } else { "custom_fn" };
    assert_eq!(names(&abi, std::slice::from_ref(&s)), vec![Box::<[u8]>::from(expected.as_bytes())]);
    s.key.specialized_name = Some("unrelated");
    let resolved = names(&abi, std::slice::from_ref(&s));
    assert_eq!(resolved.len(), usize::from(icon));
    if icon { assert_eq!(&*resolved[0], b"unrelated"); }
    s.key.specialized_name = Some("custom_fn");
    assert_eq!(names(&abi, std::slice::from_ref(&s)),vec![Box::<[u8]>::from(&b"custom_fn"[..])]);
    println!("icon={icon} exact and unmatched RenderBox cases passed");
}
'''
edit(f,s)
f='gpu-bridge/frontend/NativeMetalArchive.rs';s=(b77/f).read_text()
s=s.replace('format!("runtime-{}", env!("NMB_RUNTIME_ID"))','format!("runtime-{}", if metal2vulkan::uses_icon_renderbox() { env!("NMB_RUNTIME_ID") } else { "49ce52ac896a7a20322a5366d6616978" })')
edit(f,s)
f=mt+'lib.rs';edit(f,(b77/f).read_text()+'\n/// Cache namespace selection for the NX789J icon renderer port.\npub use metal2vulkan_air::icon_renderbox as uses_icon_renderbox;\n')
f='gpu-bridge/frontend/NativeMetalObjects.rs';s=(b77/f).read_text()
s=s.replace('    concat!(env!("NMB_RUNTIME_ID"), "\\0").as_ptr().cast()','    if metal2vulkan::uses_icon_renderbox() { concat!(env!("NMB_RUNTIME_ID"), "\\0").as_ptr().cast() } else { c"49ce52ac896a7a20322a5366d6616978".as_ptr() }')
edit(f,s)
(z/'icon83.patch').write_bytes(patch.encode())
for f in ['env-rust.ps1','rust77.ps1']:
 (z/f).write_bytes((b77/f).read_bytes().replace(b'dada-v77-work',b'dada-port83'))
for f in ['NativeBridgeMetalFrontend.mm',*[f.name for f in w.glob('*.hpp')]]:shutil.copy2(w/f,z/f)
(z/'link83.ps1').write_bytes((w/'link81.ps1').read_bytes().replace(b'dada-v77-work',b'dada-port83').replace(b'dada-port81/metal',b'dada-port81/metal83').replace(b'PORT81',b'PORT83'))
print('ready',len(patch))
