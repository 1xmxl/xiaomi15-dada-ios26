from pathlib import Path as P
import re
def get(n):return (P('orig')/n).read_text(encoding='utf8')
def write(n,b):P(n).write_text(b,encoding='utf8',newline='\n')
n='redwood_image.c'
s=get(n)
s=s.replace('#include <kern/kalloc.h>','#include <pexpert/pexpert.h>\n#include <kern/kalloc.h>')
for f in ['info','iter']:
 p=re.search('int redwood_modem_fat_'+f+r'\(.*?;',s).group()
 s=s.replace(p,p+'\n'+p.replace('modem','mpss'),1)
start=s.index('static bool     fat_probed')
a=s.index('\n\n',start)
b=s.index('/*\n * ---- UFS bluetooth',a)
decl=s[start:a]
v='struct d96_volume {\n'+decl.replace('static ','\t')+'\n};\nstatic struct d96_volume common96, radio96;\n'
m=s[a:b]
m=re.sub(r'\b('+'|'.join(re.findall('fat_\\w+',decl))+r')\b',r'vol->\1',m)
for f in ['fat_read_chain','fat_init_locked','fat_part_is_modem_ro','fat_ensure_ready']:
 m=m.replace(f+'(',f+'(vol, ').replace(f+'(vol, )',f+'(vol)').replace('\n'+f+'(vol, ','\n'+f+'(struct d96_volume *vol, ').replace('struct d96_volume *vol, void)','struct d96_volume *vol)')
m=m.replace('static const char *const candidates[] = { "modem_b", "modem_a" };','''/* The launcher obtains the running slot from fastboot. No cross-slot reads. */
	uint32_t slot = 0;
	static const char *const common[] = { "modem_a", "modem_b" };
	static const char *const radio[] = { "modemfirmware_a", "modemfirmware_b" };
	const char *const *candidates = vol == &radio96 ? radio : common;''')
m=m.replace('for (unsigned c = 0; c < sizeof(candidates) / sizeof(candidates[0]); c++) {','''if (!PE_parse_boot_argn("dada_slot", &slot, sizeof(slot)) || slot < 1 || slot > 2) return;
	for (unsigned c = slot - 1; c < slot; c++) {''')
m=m.replace('if (!is_dir && pos < cap)', 'if (pos < cap)').replace('spc == 0 || res','spc == 0 || (spc & (spc - 1)) != 0 || bps * spc > 65536U || res')
m=m.replace('(strcmp(vol->fat_part_name, "modem_b")', '''(vol == &radio96 ?
	        (strcmp(vol->fat_part_name, "modemfirmware_b") == 0 ||
	         strcmp(vol->fat_part_name, "modemfirmware_a") == 0) :
	        (strcmp(vol->fat_part_name, "modem_b")''').replace('"modem_a") == 0);','"modem_a") == 0));')
def inject(f,txt):
 global m
 k=m.index('\n{\n',m.index('\n'+f+'('))+3
 m=m[:k]+txt+'\n'+m[k:]
inject('ufs_modem_fat_file','\tstruct d96_volume *vol = &common96;')
m=m.replace('struct redwood_fat_stream {','''static struct d96_volume *
d96_stream_volume(const char *name)
{
	return name && (!strncmp(name, "modem.", 6) || !strncmp(name, "modem_dtb.", 10))
	    ? &radio96 : &common96;
}

struct redwood_fat_stream {
	struct d96_volume *vol;''')
for f in ['info','iter']:
 name='redwood_modem_fat_'+f
 a1=m.index('int\n'+name)
 b1=m.index('\n}',a1)+2
 func=m[a1:b1]
 args=func.split('\n')[1].split('(',1)[1][:-1]
 call='cb, ctx' if f=='iter' else 'part_out, part_cap, bps_out, csz_out, entries_out'
 code='static '+func.replace(name+'(', 'd96_fat_'+f+'(struct d96_volume *vol, ')
 for which,vol in [('modem','common96'),('mpss','radio96')]:
  code+='\n\nint\nredwood_'+which+'_fat_'+f+'('+args+')\n{\n\treturn d96_fat_'+f+'(&'+vol+', '+call+');\n}'
 m=m[:a1]+code+m[b1:]
for f in ['stat','open']:inject('redwood_modem_fat_'+f,'\tstruct d96_volume *vol = d96_stream_volume(name);')
m=m.replace('s->first_clus = clus;', 's->vol = vol;\n\ts->first_clus = clus;')
assert 's->vol = vol;' in m
m=m.replace('if (!fat_part_is_modem_ro(vol))', 'struct d96_volume *vol = s->vol;\n\tif (!fat_part_is_modem_ro(vol))')
write(n,s[:start]+v+m+s[b:])
for n in ['hakios_nx789j_tftp.c','hakios_nx789j_modem.c']:
 s=get(n)
 s=re.sub(r'\bmodem_([ab])\b',r'modemfirmware_\1',s)
 for f in ['info','iter']:s=s.replace('redwood_modem_fat_'+f,'redwood_mpss_fat_'+f)
 if 'tftp' in n:write(n,s);continue
 s=s.replace('mdt[4] != 1)', 'mdt[4] != 1 || mdt[5] != 1)').replace('if (phentsize !=','if (phoff < 52 || phentsize !=')
 s=s.replace('bool fits = (span > 0 && span <= region_size);','bool fits = (span > 0 && span <= region_size && (reloc || lowest == region_base));',1)
 s=s.replace('/* Stream-verify every','uint32_t previous_ok = *ok_out;\n\t/* Stream-verify every',1)
 a=s.index('uint32_t previous_ok')
 k=s.index('\n\tkfree_data(mdt,',a)
 s=s[:a]+s[a:k].replace('if (err != 0 || ssize < ph.p_filesz)', 'if (err != 0 || ssize < ph.p_filesz || ph.p_filesz > ph.p_memsz)')+'\n\tif (previous_ok == *ok_out) (*fail_out)++;\n'+s[k:]
 s=s.replace('elapsed_ms = now_ms() - t0;\n\tkfree_data(bounce, MPSS_L1_STREAM_CHUNK);','''verify_mdt_stream("ipa_fws", MPSS_IPA_GSI_BASE, MPSS_IPA_GSI_SIZE, bounce, &ok_segs, &fail_segs, &total_stream_bytes, &fnv);
	elapsed_ms = now_ms() - t0;
	kfree_data(bounce, MPSS_L1_STREAM_CHUNK);''',1)
 k=s.index('\n}',s.index('\nstep2_scan_modem_firmware(void)'))+2
 s=s[:k]+r'''

/* Called by one boot worker only, mutually exclusive with mpss_probe. */
int hakios_dada_fw_check(void);
int
hakios_dada_fw_check(void)
{
	const struct hakios_soc_facts *soc = hakios_soc_facts();
	if (!soc || !hakios_soc_is_sm8750()) return ENODEV;
	step1_check_memory_layout(soc);
	step2_scan_modem_firmware();
	say("D96d MPSS layout=%u part=%s ok=%u failed=%u bytes=%llu\n",
	    l1_stats.mem_conflicts, l1_stats.part, l1_stats.mdt_segs_ok,
	    l1_stats.mdt_segs_fail, (unsigned long long)l1_stats.stream_bytes);
	return !l1_stats.mem_conflicts && !l1_stats.mdt_segs_fail &&
	    l1_stats.mdt_segs_ok >= 3 && l1_stats.modem_files && l1_stats.dtb_files ? 0 : EIO;
}
'''+s[k:]
 write(n,s)
n='redwood_input.c'
s=get(n).replace('Standalone metadata inspection.', 'Read-only GPT and firmware checks.').replace('loader_log_line(line);\n\tthread_terminate(current_thread());',r'''loader_log_line(line);
	if (rc == 0) {
		extern int hakios_dada_fw_check(void);
		rc = hakios_dada_fw_check();
		snprintf(line,sizeof(line),"D96d firmware read check rc=%d\n",rc);
		loader_log_line(line);
	}
	thread_terminate(current_thread());''',1)
assert 'D96d' in s
write(n,s)
