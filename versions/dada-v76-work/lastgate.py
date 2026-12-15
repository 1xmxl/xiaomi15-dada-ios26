from pathlib import Path
p=Path('patch76.py')
s=p.read_text()
x=s.index('    // A smaller loop body')
y=s.index(".is_none();",x)+len(".is_none();")
s=s[:x]+"""    // The win on IR3 is repeated vector loads. In straight-line pack code
    // the unpack may already fold away. Multiple loops can trigger further
    // unrolling and increase register pressure when the body gets smaller.
    mb.allow_direct_half4 = plan.stage == Stage::Kernel
        && structured
            .tree
            .stmts()
            .filter(|(_, stmt)| matches!(stmt, crate::structurize::tree::Stmt::Loop { .. }))
            .take(2)
            .count()
            == 1;"""+s[y:]
p.write_text(s)
