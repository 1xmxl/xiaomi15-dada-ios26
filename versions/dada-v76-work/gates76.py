from pathlib import Path
p=Path("patch76.py")
s=p.read_text().replace('        && fb.module().half_controls()', '        && fb.module().half_controls()\n        && fb.module().allow_direct_half4')
extra="""patch('spirv/builder/module.rs',[('    half_controls: bool,','''    half_controls: bool,
    /// Opt-in from the structured compute entry, before emitting memory operations.
    pub(crate) allow_direct_half4: bool,''')])
patch('lower/emit.rs',[('    let mut mb = ModuleBuilder::new();','''    let mut mb = ModuleBuilder::new();
    // A smaller loop body can induce extra unrolling on IR3 and reduce
    // occupancy. Keep the original loads for entries with multiple loops.
    mb.allow_direct_half4 = plan.stage == Stage::Kernel
        && structured
            .tree
            .stmts()
            .filter(|(_, stmt)| matches!(stmt, crate::structurize::tree::Stmt::Loop { .. }))
            .nth(1)
            .is_none();''')])
"""
p.write_text(s.replace("Path('translator76.diff')",extra+"Path('translator76.diff')"))
