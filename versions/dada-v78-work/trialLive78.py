from pathlib import Path
w=Path(__file__).resolve().parent
setup=(w/'trial78.py').read_text().split('try:\n compile_so(a)')[0]
exec(setup)
needle='''      if (is_only_nonscheduled_use(src, instr))
         freed_live += new_regs(src);'''
assert a.count(needle)==1
dedup=a.replace(needle,'''      /* A repeated operand only frees its producer once. */
      bool counted = false;
      for (unsigned j = 0; j < n; ++j) {
         if (ssa(instr->srcs[j]) && instr->srcs[j]->def->instr == src) {
            counted = true;
            break;
         }
      }
      if (!counted && is_only_nonscheduled_use(src, instr))
         freed_live += new_regs(src);''')
early=a.replace('   return choose_instr_inc(ctx, notes, defer, true);','''   /* Try the second pass for a freeing instruction before growing
    * a large independent set of memory operations. */
   if (defer && ctx->remaining_tex >= 32)
      return NULL;
   return choose_instr_inc(ctx, notes, defer, true);''')
assert early!=a
try:
 for label,b in [('dedup',dedup),('early',early)]:
  (w/('candidate-'+label+'.diff')).write_text(''.join(difflib.unified_diff(a.splitlines(True),b.splitlines(True),'a/ir3_sched.c','b/ir3_sched.c')))
  compile_so(b);measure(label)
finally:compile_so(a)
print('baseline restored')