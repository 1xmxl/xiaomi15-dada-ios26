from pathlib import Path
import difflib
base=Path('F:/dada-v75-work')
root=Path('gpu-rt/crates/metal2vulkan/src')
diff=[]
def patch(path,pairs):
 p=root/path
 orig=s=(base/p).read_text()
 for a,b in pairs:
  assert s.count(a)==1,(a,s.count(a))
  s=s.replace(a,b)
 p.write_text(s)
 diff.extend(difflib.unified_diff(orig.splitlines(True),s.splitlines(True),'a/'+p.as_posix(),'b/'+p.as_posix()))
patch('memory/leaf.rs', [('''    fn whole(&self) -> bool {
        false
    }''','''    fn whole(&self) -> bool {
        false
    }
    /// Whether this read-only physical view accepts a naturally aligned half4.
    /// Fixed-layout views and memory with stronger ordering keep word accesses.
    fn direct_half4(&self) -> bool {
        false
    }'''),('''    let mut words = Vec::with_capacity(leaf.words() as usize);
    for (at, n) in pieces(leaf.words()) {''','''    // On Adreno, unpacking a uvec2 into half lanes survives NIR as shifts,
    // conversions and moves. Read precisely the same eight bytes into a half4
    // and use the existing widening operation. No change to access checks,
    // arithmetic precision, memory operands, or the shape of any store.
    if align == 8
        && leaf.bytes == 8
        && leaf.form.lanes == 4
        && matches!(leaf.form.held, Held::Float(FloatFmt::Half))
        && !leaf.chunked()
        && mem.direct_half4()
        && fb.module().half_controls()
        && fb.module().allow_direct_half4
    {
        let ty = ops::float_ty(fb, 4, 16)?;
        let half = mem.read_whole(fb, off, 0, ty, align)?;
        let wide = ops::ty(fb, leaf.form)?;
        return fb.convert(ConvOp::FConvert, half, wide);
    }
    let mut words = Vec::with_capacity(leaf.words() as usize);
    for (at, n) in pieces(leaf.words()) {''')])
patch('lower/access/psb.rs',[('''    fn whole(&self) -> bool {
        true
    }''','''    fn whole(&self) -> bool {
        true
    }

    fn direct_half4(&self) -> bool {
        self.reach == Reach::Direct
            && self.read_only
            && self.units.u16
            && self.ops == WordOps::default()
    }''')])
patch('lower/access/emit.rs',[('''    fn whole(&self) -> bool {
        match self {''','''    fn direct_half4(&self) -> bool {
        matches!(self, Mem::Psb(m) if m.direct_half4())
    }

    fn whole(&self) -> bool {
        match self {''')])
patch('spirv/builder/module.rs',[('    half_controls: bool,','''    half_controls: bool,
    /// Opt-in from the structured compute entry, before emitting memory operations.
    pub(crate) allow_direct_half4: bool,''')])
patch('lower/emit.rs',[('    let mut mb = ModuleBuilder::new();','''    let mut mb = ModuleBuilder::new();
    // The win on IR3 is repeated vector loads. In straight-line pack code
    // the unpack may already fold away. Multiple loops can trigger further
    // unrolling and increase register pressure when the body gets smaller.
    mb.allow_direct_half4 = plan.stage == Stage::Kernel
        && structured
            .tree
            .stmts()
            .filter(|(_, stmt)| matches!(stmt, crate::structurize::tree::Stmt::Loop { .. }))
            .take(2)
            .count()
            == 1;''')])
patch('cache/mod.rs',[('pub const SEMANTICS_VERSION: u32 = 2302;', 'pub const SEMANTICS_VERSION: u32 = 2303;')])
patch('env_vars.rs',[
('No variable here changes what the library compiles.', 'The PSB bounds override is cached when first read by the translator.'),
('pub const REGISTRY: &[EnvVar] = &[','''pub const REGISTRY: &[EnvVar] = &[
    EnvVar {
        name: "METAL2VULKAN_PSB_BOUNDS_CHECK",
        default: "0 on iOS runtime builds, 1 elsewhere",
        effect: "force compute buffer bounds checks (1) or trust in-bounds accesses (0)",
    },'''),
('/// Multi-line `--help` block listing every registry var.','''/// Read the existing buffer check override. The caller caches the choice.
pub(crate) fn psb_bounds_check() -> Option<bool> {
    match std::env::var("METAL2VULKAN_PSB_BOUNDS_CHECK").as_deref() {
        Ok("1") => Some(true),
        Ok("0") => Some(false),
        _ => None,
    }
}

/// Multi-line `--help` block listing every registry var.''')])
patch('lower/access/mod.rs',[('''    *ENABLED.get_or_init(|| match std::env::var("METAL2VULKAN_PSB_BOUNDS_CHECK") {
        Ok(v) if v == "1" => false,
        Ok(v) if v == "0" => true,
        _ => cfg!(all(target_os = "ios", not(test))),
    })''','''    *ENABLED.get_or_init(|| {
        crate::env_vars::psb_bounds_check()
            .map(|checked| !checked)
            .unwrap_or(cfg!(all(target_os = "ios", not(test))))
    })''')])
Path('translator76.diff').write_text(''.join(diff))
build=Path('F:/dada-v68-work/build-redwood-metal-v68.ps1').read_text().replace('dada-v68-work','dada-v76-work')
build=build[:build.index('if ($LASTEXITCODE) { throw "cargo build failed')]+'''if ($LASTEXITCODE) { throw "cargo build failed ($LASTEXITCODE)" }
[IO.File]::WriteAllText("$work/runtime-id.txt", $env:NMB_RUNTIME_ID)
'''
Path('rust76.ps1').write_text(build.replace('build --release --offline -j4','build --locked --release --offline -j4'))
Path('env-rust.ps1').write_text((base/'env-rust.ps1').read_text().replace('dada-v75-work','dada-v76-work'))
Path('link.ps1').write_text((base/'link.ps1').read_text().replace('dada-v68-work','dada-v76-work').replace('v68Work','v76Work').replace('v75-metal','v76-metal').replace('V75_OK','V76_OK'))
