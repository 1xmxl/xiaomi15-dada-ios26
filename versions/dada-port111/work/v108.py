"""Dada V108 overlay applied after V107. Every anchor must match exactly."""
from pathlib import Path
import shutil
work=Path(__file__).resolve().parent
def replace(p,a,b,n=1):
    t=p.read_text(encoding='utf8')
    if t.count(a)!=n: raise ValueError((p,a,t.count(a),n))
    p.write_text(t.replace(a,b),encoding='utf8',newline='\n')

def stage(src, base):
    rels=['osfmk/arm/pmap/pmap.c','osfmk/arm/pmap/pmap_data.c','osfmk/arm/arm_init.c',
          'osfmk/arm64/arm_vm_init.c','osfmk/arm/caches.c','bsd/miscfs/ramfs/ramfs.c']
    for rel in rels+['osfmk/arm/pmap/pmap.h','osfmk/arm/pmap/pmap_data.h']:
        (src/rel).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(base/rel,src/rel)
    for p in ('dada_vm.inc','dada_memory.h','dada_ranges.h'):
        shutil.copyfile(work/p,src/p)
    pm,pd,ai,vm,cache,ram=[src/r for r in rels]
    replace(ram,'trunc_page(max_mem / 4)','trunc_page(MIN(max_mem / 4, 1984ULL << 20))')
    replace(pm.with_suffix('.h'),'ARM_PGBYTES * 20','ARM_PGBYTES * 32')
    ph=pd.with_suffix('.h')
    replace(ph,'extern pmap_paddr_t vm_first_phys, vm_last_phys;', '''extern pmap_paddr_t vm_first_phys, vm_last_phys;
#include "dada_memory.h"
static inline pmap_paddr_t pai_to_pa(unsigned int pai)
{
    return dada_inverse(pai, vm_first_phys, vm_last_phys);
}''')
    replace(ph,'(pa >= vm_first_phys) && (pa < vm_last_phys);','(pa - vm_first_phys < vm_last_phys - vm_first_phys) || dada_lookup(pa) != NULL;')
    replace(ph,'(unsigned int)atop(pa - vm_first_phys);','dada_index(pa, vm_first_phys, vm_last_phys);')
    replace(pm,'vm_first_phys + (pmap_paddr_t)ptoa(pai)','pai_to_pa(pai)',2)
    replace(pm,'pa_index(vm_last_phys)','(unsigned int)atop(vm_last_phys - vm_first_phys + pmap_extra_ram_bytes)',2)
    replace(pm,'_vm_object_allocate(mem_size, pmap_object','_vm_object_allocate(mem_size + pmap_extra_ram_bytes, pmap_object')
    replace(pm,'if (ptoa(first) >= vm_last_phys) {','''if (first > last) return FALSE;
    for (unsigned i = 0; i < pmap_extra_count; ++i) {
        const struct dada_managed *r = &pmap_extra_ram[i];
        if (ptoa(first) < r->pa + r->len && ptoa(last) >= r->pa) return TRUE;
    }
    if (ptoa(first) >= vm_last_phys) {''')
    replace(pm,'is_dram_addr(', 'arm_is_physmem(',9)
    replace(pd,'(uint32_t)(mem_size / ((PAGE_SIZE','(uint32_t)((mem_size + pmap_extra_ram_bytes) / ((PAGE_SIZE')
    replace(pd,'atop(mem_size);','atop(mem_size + pmap_extra_ram_bytes);')
    replace(pd,'(pmap_paddr_t)ptoa(pai) + vm_first_phys','pai_to_pa(pai)')
    replace(pd,'((ptoa(VM_PAGE_GET_PHYS_PAGE(mem))) - gPhysBase)', 'ptoa((uint64_t)pa_index(ptoa(VM_PAGE_GET_PHYS_PAGE(mem))))')
    replace(pd,'vm_page_lookup(pmap_object, (pa - gPhysBase))','vm_page_lookup(pmap_object, (vm_object_offset_t)ptoa((uint64_t)pa_index(pa)))')
    a='if (!(ranges[i].wimg & PMAP_IO_RANGE_NOT_IO) &&'
    replace(pd,a,'''bool hits_extra = false;
        for (unsigned k = 0; k < pmap_extra_count; ++k) {
            const struct dada_managed *r = &pmap_extra_ram[k];
            if (ranges[i].addr < r->pa + r->len && rgn_end > r->pa) hits_extra = true;
        }
        '''+a)
    replace(pd,'!(ranges[i].addr >= avail_end || rgn_end <= gPhysBase)) {','(hits_extra || !(ranges[i].addr >= avail_end || rgn_end <= gPhysBase))) {')
    a=next(l for l in cache.read_text().splitlines() if l.startswith('#include') and 'cache' in l)
    replace(cache,'isphysmem(paddr)','arm_is_physmem(paddr)',7)
    replace(cache,a,a+'\n#include "dada_memory.h"')
    replace(ai,'gDramBase = *dram_base;', '''if (*dram_base > args->physBase || !*dram_size ||
        *dram_size > ~0UL - *dram_base) panic("dada: bad DRAM envelope");
    gDramBase = *dram_base;''')
    replace(vm,'#define PTOV_TABLE_SIZE 8','#define PTOV_TABLE_SIZE 24')
    a='SECURITY_READ_ONLY_LATE(static unsigned int) ptov_index = 0;'
    replace(vm,a,a+'\n#include <vm/vm_page.h>\n#include "dada_vm.inc"')
    a='assert((temp_ptov_table[ptov_index - 1].va + temp_ptov_table[ptov_index - 1].len) <= physmap_end);'
    t=vm.read_text();i=t.rindex(a);vm.write_text(t[:i]+'arm_vm_map_extra_physmap_range(temp_ptov_table);\n\t'+t[i:],newline='\n')
    replace(vm,'mem_actual = args->memSizeActual ? args->memSizeActual : mem_size;', '''if (!memory_size) arm_vm_parse_extra_ram();
    mem_actual = (args->memSizeActual ? args->memSizeActual : mem_size) + pmap_extra_ram_bytes;''')
    replace(vm,'real_phys_size + ARM64_PHYSMAP_SLIDE_RANGE','real_phys_size + pmap_extra_ram_bytes + (PTOV_TABLE_SIZE * ARM_TT_TWIG_SIZE) + ARM64_PHYSMAP_SLIDE_RANGE')
    replace(vm,'physmap_base + real_phys_size;', 'physmap_base + real_phys_size + pmap_extra_ram_bytes + (PTOV_TABLE_SIZE * ARM_TT_TWIG_SIZE);',2)
    for tok in ('mem_size','real_phys_size'):
        a='physmap_base + '+tok+' + (PTOV_TABLE_SIZE'
        replace(vm,a,a.replace(' + (',' + pmap_extra_ram_bytes + ('))
    replace(vm,'pages_used > BOOTSTRAP_TABLE_SIZE','pages_used > BOOTSTRAP_TABLE_SIZE / ARM_PGBYTES')
    replace(vm,'sane_size = mem_size -','sane_size = mem_size + pmap_extra_ram_bytes -')
    replace(vm,'max_mem = mem_size;', 'max_mem = mem_size + pmap_extra_ram_bytes;')
    replace(vm,'flush_mmu_tlb();\n}\n\n/*\n * Initialize and enter blank','flush_mmu_tlb();\n\tdada_release_extra_pages();\n}\n\n/*\n * Initialize and enter blank')
    md=src/'bsd/dev/hakios_nx789j_modem.c'
    replace(md,'struct phys_range sys_regions[10];','struct phys_range sys_regions[14];')
    a='sys_regions[nsys++] = (struct phys_range){ "xnu_ram", ba->physBase, ram_sz };'
    replace(md,a,a+'''
        for (unsigned i = 0; i < pmap_extra_count; ++i)
            sys_regions[nsys++] = (struct phys_range){ "extra_ram", pmap_extra_ram[i].pa, pmap_extra_ram[i].len };''')
    replace(md,'static void\nstep1_check_memory_layout','#include "dada_memory.h"\nstatic void\nstep1_check_memory_layout')
    drivers(src)
    return [(r,Path(r).stem+'.o',Path(r).stem+'.o') for r in rels]

def drivers(src):
    apfs=src/'bsd/miscfs/apfs/apfs_vfsops.c'
    a='if (!cc_jobs[i].override && lk != ENOENT) {'
    replace(apfs,a,'''/* Only shadow an existing System job already refused by kern_exec. */
        if (cc_jobs[i].override == 2) {
            char deny[128] = {0};
            if (lk || dt != DT_REG || strcmp(cc_jobs[i].name, "com.apple.analyticsd.plist") ||
                !PE_parse_boot_argn("exec_deny", deny, sizeof(deny))) continue;
            deny[sizeof(deny)-1] = 0;
            bool found = false;
            for (const char *p = deny; *p;) {
                const char *end = p;
                while (*end && *end != ',') ++end;
                if (end-p == sizeof("analyticsd")-1 && !memcmp(p,"analyticsd",sizeof("analyticsd")-1)) found = true;
                p = *end ? end+1 : end;
            }
            if (!found) continue;
        }
        '''+a)
    cpu,adsp,wifi=[src/'bsd/dev'/x for x in ('hakios_dada_cpu.c','redwood_adsp.c','hakios_dada_wifi.c')]
    shutil.copyfile(work/'dada_perf.h',src/'dada_perf.h')
    a='static LCK_MTX_DECLARE(battmgr_lock, &adsp_lock_group);'
    replace(adsp,a,a+'''
#include "dada_perf.h"
static struct dada_sample d108_sample;
void dada_perf_snapshot(struct dada_sample *dst)
{
    lck_mtx_lock(&battmgr_lock);
    *dst = d108_sample;
    lck_mtx_unlock(&battmgr_lock);
}''')
    a='battmgr.raw_batt_deci_c = d97_mca_temperature(battmgr.raw_batt_deci_c, temperature, deg);'
    replace(adsp,a,a+'''
		/* Keep the last completed pair visible while the gauge and charger are queried. */
		struct dada_sample perf = { .mca = battmgr.raw_batt_deci_c, .mca_ok = good };''')
    a='bool have_temp = gauge && hakios_dada_gauge_temperature(&gauge_deci);'
    replace(adsp,a,a+'''
				perf.bq = gauge_deci;
				perf.bq_ok = have_temp;''')
    a='\t\t\t}\n\t\t\thakios_dada_mca_report(&b);\n\t\t}'
    replace(adsp,a,'''			} else {
				perf.bq_ok = gauge && hakios_dada_gauge_temperature(&perf.bq);
			}
		}
		/* Both success and failure publish once, after the USB recheck. */
		perf.usb = good && b.external;
		lck_mtx_lock(&battmgr_lock);
		perf.stamp = mach_absolute_time();
		d108_sample = perf;
		lck_mtx_unlock(&battmgr_lock);
		if (good) {
			hakios_dada_mca_report(&b);
		}''')
    replace(cpu,'struct gov_burst_f21 {','#include "dada_perf.h"\nstruct gov_burst_f21 {')
    a='int32_t batt_dc = -2730;'
    replace(cpu,a,a+'''
    struct dada_sample ds = {0};
    struct dada_therm_smooth_state_w66 cpu_st = {0};
    unsigned dsrc = 1, why = 0, cpu_tier = 0;
    int32_t cpu_dc = -2730;
    uint64_t age108 = 0, changed108[4] = {0};
    uint32_t lost108[4][5] = {{0}}, fw108[4][4] = {{0}}, cb108[5] = {0};
    (void)PE_parse_boot_argn("dadabatt_src", &dsrc, sizeof(dsrc));''')
    a='g_batt_cap_c = cap_c;'
    replace(cpu,a,a+'''
                    dada_perf_snapshot(&ds);
                    age108 = ~0ULL;
                    uint64_t sampled108 = mach_absolute_time();
                    if (sampled108 >= ds.stamp) absolutetime_to_nanoseconds(sampled108 - ds.stamp, &age108);
                    age108 /= NSEC_PER_MSEC;
                    cpu_dc = dada_cpu_temp(ds, age108, cur_batt_dc, dsrc, &why);''')
    a='uint32_t next_tier = dada_batt_therm_tier_w66(&therm_w66_st,'
    replace(cpu,a,'''cpu_tier = dada_batt_therm_tier_w66(&cpu_st, g_batt_therm_en != 0,
                            __atomic_load_n(&g_game_pace_w73, __ATOMIC_ACQUIRE) != 0,
                            g_cpu_profile, fan_duty_now, cpu_dc, therm_uptime_s, cpu_tier);
                        '''+a)
    a='if (therm_slew_outer_w66) {'
    replace(cpu,a,'''struct dada_batt_therm_caps cpu_caps;
            dada_batt_therm_caps_w66(g_batt_therm_en ? cpu_tier : 0u, use_w73,
                g_cpu_profile, fan_duty_now, gpu_sustained, &cpu_caps);
            bcaps.perf_max_khz = cpu_caps.perf_max_khz;
            bcaps.prime_max_khz = cpu_caps.prime_max_khz;
            '''+a)
    for field in ('slew_p0_lvl','slew_p1_lvl'):
        replace(cpu,'therm_w66_st.'+field,'cpu_st.'+field,5)
    replace(cpu,'emerg_w66, 0u, dom[','(g_batt_therm_en && cpu_tier >= DADA_THERM_W66_MAX_TIER), 0u, dom[',2)
    a='uint32_t eff_cap[4] = { 0 };'
    replace(cpu,a,a+'''
        const uint32_t cpu_blvl = use_w66_caps ? dada_batt_therm_ios_lvl_w66(cpu_tier) : batt_therm_lvl;''')
    a=cpu.read_text(encoding='utf8'); t=a[a.index('prime_t, batt_dc,'):a.index('if (cpu_saved_w73 &&')]
    replace(cpu,t,t.replace(' batt_dc,',' cpu_dc,').replace('knee_w30(batt_dc)','knee_w30(cpu_dc)').replace('? batt_therm_lvl :','? cpu_blvl :'))
    replace(cpu,'bool held_f21 = govern_held_f21(', 'bool held_f21 = short_sample ? gburst_f21[d].held : govern_held_f21(')
    replace(cpu,'if (boot_hot && d <= 1u) {','''uint32_t pre_batt108 = eff_cap[d];
            uint32_t batt108 = pre_batt108;
            if (boot_hot && b_khz && !short_sample)
                batt108 = dada_cpu_level_for_max_khz(dom[d].khz, dom[d].levels,
                    dom[d].top_sustained, b_khz);
            if (boot_hot && d <= 1u) {''')
    replace(cpu,'if (d == 1u && pr_resting) {','if (!boot_hot) batt108 = eff_cap[d];\n            if (d == 1u && pr_resting) {')
    replace(cpu,'if (d <= 1u && !panel_dark && g_cpu_profile != 2) {','''uint32_t pre_f21 = eff_cap[d];
            if (d <= 1u && !panel_dark && g_cpu_profile != 2) {''')
    replace(cpu,'if (eff_cap[d] < pre_dark_cap && want > eff_cap[d]) {','''if (!short_sample) {
                /* Requested OPP steps lost per completed sample, not measured cycles. */
                uint32_t requested = want;
                while (requested < dom[d].hw_sustained && dom[d].khz[requested] < want_khz) ++requested;
                uint32_t prof = MIN(requested, dom_top);
                uint32_t base = MIN(prof, pre_batt108);
                lost108[d][0] += requested - prof;
                lost108[d][1] += prof - base;
                lost108[d][2] += base - MIN(base, batt108);
                lost108[d][3] += MIN(want, pre_f21) - MIN(want, eff_cap[d]);
            }
            if (panel_dark && eff_cap[d] < pre_dark_cap && want > eff_cap[d]) {''')
    replace(cpu,'if (capped < want) {\n\t\t\t\t\twant = capped;', '''if (capped < want) {
                    if (!short_sample) lost108[d][4] += want - capped;
                    want = capped;''')
    for key in ('if (set_level(d, want)) {','if (level[d] != dom[d].hw_sustained && set_level(d, dom[d].hw_sustained)) {'):
        replace(cpu,key,key+'\n                    changed108[d] = mach_absolute_time();')
    a='g_stat_compute_burst = compute_burst ? 1u : 0u;'
    replace(cpu,a,a+'''
            if (!short_sample) {
                unsigned reason = compute_burst ? 0 : (panel_dark || eff_mode <= 0) ? 1 :
                    cburst_st.base.hi_ms ? 2 :
                    (p0_b >= DADA_CBURST_PERF_HI_W46 || p1_b >= DADA_CBURST_PRIME_HI_W46) ? 3 : 4;
                cb108[reason]++;
            }''')
    a='say("D96 ms=%u top=%u,%u batt=%d\\n",span96,high96[0],high96[1],batt_dc);'
    replace(cpu,a,r'''uint64_t stable = 0;
                        if (changed108[d] && now > changed108[d])
                            absolutetime_to_nanoseconds(now-changed108[d], &stable);
                        fw108[d][got < 0 || stable < 40000000 ? 3 :
                            (uint32_t)got < level[d] ? 0 : (uint32_t)got == level[d] ? 1 : 2]++;
                        uint32_t *ls = lost108[d], *fw = fw108[d];
                        uint64_t ns108;
                        absolutetime_to_nanoseconds(now, &ns108);
                        say("D108 at_us=%llu d=%u opp_loss profile=%u base_therm=%u w73=%u f21=%u w46_soft=%u\n",
                            ns108/1000,d,ls[0],ls[1],ls[2],ls[3],ls[4]);
                        say("D108 d=%u fw_lt_eq_gt_skip=%u/%u/%u/%u cb_hit_off_arm_opp_load=%u/%u/%u/%u/%u\n",
                            d,fw[0],fw[1],fw[2],fw[3],
                            cb108[0],cb108[1],cb108[2],cb108[3],cb108[4]);
                        say("D108 src=%u reason=%u mca=%d/%u bq=%d/%u age_ms=%llu usb=%u diff=%d cpu=%d tier=%u\n",
                            dsrc,why,ds.mca,ds.mca_ok,ds.bq,ds.bq_ok,age108,ds.usb,ds.mca-ds.bq,cpu_dc,cpu_tier);
                        '''+a)
    smooth(src,wifi)

def smooth(src,wifi):
    with (src/'osfmk/kern/sched_prim.c').open('a',encoding='utf8',newline='\n') as f:
        f.write("""
void dada_wifi_yield(void);
void dada_wifi_yield(void)
{
    (void)thread_block_reason(THREAD_CONTINUE_NULL, NULL, AST_YIELD);
}
""")
    replace(wifi,'#include <kern/clock.h>', '''#include <kern/clock.h>
extern void dada_wifi_yield(void);
#include "dada_perf.h"''')
    a='for (uint32_t i = 0, quiet = 0; ; i++) {'
    replace(wifi,a,'''uint64_t active108 = 0, budget108, longest108 = 0, total108 = 0;
    unsigned turns108 = 0, yields108 = 0;
    nanoseconds_to_absolutetime(1500000, &budget108);
    '''+a)
    replace(wifi,'int moved = nw_wifi_step();','uint64_t begin108 = mach_absolute_time();\n        int moved = nw_wifi_step();')
    a='if (!moved) {\n\t\t\t/* boot-arg dadawifi'
    replace(wifi,a,r'''uint64_t end108 = mach_absolute_time();
        uint64_t cost108 = end108 - begin108;
        total108 += cost108;
        if (cost108 > longest108) longest108 = cost108;
        if (!turns108) active108 = begin108;
        if (moved && dada_wifi_budget(end108 - active108, ++turns108, budget108)) {
            ++yields108;
            turns108 = 0;
            dada_wifi_yield();
        }
        if ((i & 32767u) == 32767u) {
            uint64_t peak_ns, total_ns;
            absolutetime_to_nanoseconds(longest108, &peak_ns);
            absolutetime_to_nanoseconds(total108, &total_ns);
            uint64_t tick108;
            absolutetime_to_nanoseconds(end108, &tick108);
            say("D108 wifi steps=32768 driver_us=%llu peak_us=%llu yields=%u at_us=%llu\n",
                total_ns/1000, peak_ns/1000, yields108, tick108/1000);
            longest108 = total108 = yields108 = 0;
        }
        if (!moved) {
            turns108 = 0;
            /* boot-arg dadawifi''')
    fb=src/'iokit/Kernel/MiniIOMobileFramebuffer.cpp'
    gpu=src/'iokit/Kernel/RedwoodGPU.cpp'
    replace(fb,'if ((gFBTrace || gDadaCamTest >= 3) && nanos >= 18) {','''static uint64_t last108 = 0;
                if (((gFBTrace || gDadaCamTest >= 3) && nanos >= 18) ||
                    (nanos >= 35 && micros(began-last108) >= 250000)) {
                    last108 = began;''')
    replace(fb,r'gpu=%llu beat=%llu\n',r'gpu=%llu beat=%llu at_us=%llu\n')
    replace(fb,'micros(began-ready));','micros(began-ready), micros(began));')
    replace(fb,'if (cut <= start) {','if (cut <= start && start <= traceStale && traceStale <= ready && ready <= began) {')
    replace(gpu,'if (!gWaitLines) {\n\t\treturn;\n\t}',r'''if (!gWaitLines) {
        /* SM8750 19.2 MHz architectural counter. Limit diagnostics to four per second. */
        if (now - began >= 19200ull * 12) {
            static uint64_t logged;
            uint64_t prior = __atomic_load_n(&logged, __ATOMIC_RELAXED);
            if (now > prior && now - prior >= 4800000ull &&
                __atomic_compare_exchange_n(&logged, &prior, now, false, __ATOMIC_RELAXED, __ATOMIC_RELAXED)) {
                absolutetime_to_nanoseconds(now - began, &ns);
                absolutetime_to_nanoseconds(now, &at);
                IOLog("D108 gpu_wait=%s us=%llu at_us=%llu\n", kind, ns/1000, at/1000);
            }
        }
        return;
    }''')
