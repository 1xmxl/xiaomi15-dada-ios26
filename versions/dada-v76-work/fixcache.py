from pathlib import Path
p=Path('patch76.py')
s=p.read_text()
x="""patch('cache/mod.rs',[('pub const SEMANTICS_VERSION: u32 = 2302;', 'pub const SEMANTICS_VERSION: u32 = 2303;')])
patch('env_vars.rs',[
('No variable here changes what the library compiles.', 'The PSB bounds override is cached when first read by the translator.'),
('pub const REGISTRY: &[EnvVar] = &[','''pub const REGISTRY: &[EnvVar] = &[
    EnvVar {
        name: "METAL2VULKAN_PSB_BOUNDS_CHECK",
        default: "0 on iOS runtime builds, 1 elsewhere",
        effect: "force compute buffer bounds checks (1) or trust in-bounds accesses (0)",
    },'''),
('/// Multi-line \u0060--help\u0060 block listing every registry var.','''/// Read the existing buffer check override. The caller caches the choice.
pub(crate) fn psb_bounds_check() -> Option<bool> {
    match std::env::var("METAL2VULKAN_PSB_BOUNDS_CHECK").as_deref() {
        Ok("1") => Some(true),
        Ok("0") => Some(false),
        _ => None,
    }
}

/// Multi-line \u0060--help\u0060 block listing every registry var.''')])
patch('lower/access/mod.rs',[('''    *ENABLED.get_or_init(|| match std::env::var("METAL2VULKAN_PSB_BOUNDS_CHECK") {
        Ok(v) if v == "1" => false,
        Ok(v) if v == "0" => true,
        _ => cfg!(all(target_os = "ios", not(test))),
    })''','''    *ENABLED.get_or_init(|| {
        crate::env_vars::psb_bounds_check()
            .map(|checked| !checked)
            .unwrap_or(cfg!(all(target_os = "ios", not(test))))
    })''')])
"""
s=s.replace("Path('translator76.diff')",x+"Path('translator76.diff')")
p.write_text(s)
