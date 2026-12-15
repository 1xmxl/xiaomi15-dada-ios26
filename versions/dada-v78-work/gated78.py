from pathlib import Path
w=Path(__file__).resolve().parent
exec((w/'trial78.py').read_text().split("if not Path('verify-stat.c')")[0])
base=src.parent
for p in d.glob('gated-original-*'):
 q=src.parent/p.name.removeprefix('gated-original-')
 assert q.parent==src.parent and q.is_file()
 q.write_bytes(p.read_bytes())
assert src.read_text()==a
orig={};changed={}
def edit(name,x,y):
 p=base/name
 if name not in orig:orig[name]=changed[name]=p.read_text()
 t=changed[name];assert t.count(x)==1,(name,x)
 changed[name]=t.replace(x,y)
edit('ir3_shader.h','   struct ir3_disasm_info disasm_info;','''   struct ir3_disasm_info disasm_info;
   bool prefer_freeing; /* per variant, not serialized */''')
edit('ir3.h','int ir3_sched(struct ir3 *ir);','int ir3_sched(struct ir3 *ir, bool prefer_freeing);')
edit('ir3_compiler_nir.c','ret = ir3_sched(ir);','ret = ir3_sched(ir, so->prefer_freeing);')
edit('ir3_sched.c','   int remaining_tex;', '   int remaining_tex;\n   bool prefer_freeing;')
edit('ir3_sched.c','ir3_sched(struct ir3 *ir)','ir3_sched(struct ir3 *ir, bool prefer_freeing)')
edit('ir3_sched.c','   ctx->compiler = ir->compiler;', '   ctx->compiler = ir->compiler;\n   ctx->prefer_freeing = prefer_freeing;')
edit('ir3_sched.c','   return choose_instr_inc(ctx, notes, defer, true);','''   if (ctx->prefer_freeing && defer && ctx->remaining_tex >= 32)
      return NULL;
   return choose_instr_inc(ctx, notes, defer, true);''')
edit('ir3_shader.c','   ir3_disk_cache_store(shader, v);','''   /* Only reconsider spill-heavy, loop-free Adreno 830 compute shaders.
    * Reuse the finalized NIR but build independent IR, RA and constants.
    * Never let a candidate replace the ordinary cache entry on failure. */
   const struct ir3_info *old = &v->info;
   if (v->type == MESA_SHADER_COMPUTE && shader->compiler->dev_id &&
       shader->compiler->dev_id->chip_id == 0x44050001ULL &&
       !v->has_barrier && !old->loops && old->stp_count >= 32 &&
       old->ldp_count && old->instrs_count >= 512 && old->instrs_count < 16384) {
      struct ir3_shader_variant *alt = alloc_variant(shader, key, NULL, mem_ctx);
      if (alt) {
         alt->prefer_freeing = true;
         alt->disasm_info.write_disasm = write_disasm;
         alt->cs.force_linear_dispatch = shader->cs.force_linear_dispatch;
         alt->cs.round_robin_mode =
            shader->nir->info.occupancy_bounded_workgroup_fairness;
         memcpy(alt->local_size, shader->nir->info.workgroup_size, sizeof(alt->local_size));
         alt->local_size_variable = shader->nir->info.workgroup_size_variable;
         ir3_const_state_mut(alt)->num_app_ubos = MAX2(1, shader->nir->info.num_ubos);
         if (compile_variant(shader, alt)) {
            const struct ir3_info *q = &alt->info;
            if (!q->loops && !q->stp_count && !q->ldp_count &&
                q->instrs_count * 100u <= old->instrs_count * 95u &&
                q->sizedwords <= old->sizedwords && q->max_waves >= old->max_waves &&
                q->subgroup_size == old->subgroup_size &&
                q->double_threadsize == old->double_threadsize &&
                q->sstall <= old->sstall && q->systall <= old->systall &&
                alt->pvtmem_size <= v->pvtmem_size) {
               if (v->disasm_info.nir) {
                  ralloc_steal(alt, v->disasm_info.nir);
                  alt->disasm_info.nir = v->disasm_info.nir;
               }
               struct ir3_shader_variant *discard = v;
               v = alt;
               alt = discard;
            }
         }
         ralloc_free(alt);
      }
   }

   ir3_disk_cache_store(shader, v);'''.replace('         memcpy(alt->local_size, shader->nir->info.workgroup_size, sizeof(alt->local_size));','         for (unsigned j = 0; j < 3; ++j)\n            alt->local_size[j] = shader->nir->info.workgroup_size[j];'))
patch=''
for name,t in changed.items():
 p=base/name
 patch+=''.join(difflib.unified_diff(orig[name].splitlines(True),t.splitlines(True),'a/'+str(p.relative_to('mesa')),'b/'+str(p.relative_to('mesa'))))
(w/'candidate-ir3-gated.diff').write_text(patch)
for name in orig:
 backup=d/('gated-original-'+name);assert not backup.exists() or backup.read_text()==orig[name]
 backup.write_text(orig[name])
 (base/name).write_text(changed[name])
compile_so(changed['ir3_sched.c'])
measure('gated')
print('candidate built in isolated offline compiler only')
