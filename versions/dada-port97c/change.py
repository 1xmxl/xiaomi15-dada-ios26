from pathlib import Path as P
import json,shutil,difflib
prev=P('../dada-port97b');ap=P('../dada-port96d/next/out')
P('orig').mkdir(exist_ok=True)
shutil.copyfile(ap/'jobs.h','jobs.h')
name=(b'redwood'+bytes(41)).hex().upper()
root=json.loads(P('../dada-port96k/verified96k.json').read_bytes())['firmware_path']
assert root=='/'+name+'/usr/local/standalone/firmware/Baseband/Mav25'
def start(n,src=ap):
 global f,s,o
 f=n
 shutil.copyfile(src/f,P('orig')/f)
 s=o=(src/f).read_text()
def sub(a,b):
 global s
 assert s.count(a)==1 or (a.strip().startswith("link = os_atomic") and s.count(a)==2),a
 s=s.replace(a,b,1)
def end():
 P(f).write_text(s)
 P(f+'.patch').write_text(''.join(difflib.unified_diff(o.splitlines(True),s.splitlines(True),'a/'+f,'b/'+f)))
shared='''#include "jobs.h"
/* Stage0 DSU leaves the immutable boot image on /redwood. Keep the
 * complete 96-byte component out of the 96-byte synthetic name slot. */
#define D97C_LINK (D96_CC_BASE + D96_CC_COUNT)
#define D97C_NAME "'''+name+'''"
#define D97C_TARGET "/redwood/" D97C_NAME
static inline const char *
d97c_name(const struct apfs_synth *sy)
{
	return sy->id == D97C_LINK ? D97C_NAME : sy->name;
}'''
start('apfs_vfsops.c')
sub('#include "jobs.h"',shared)
sub('''			if (job) {''','''			if (obj_id == D97C_LINK) {
				ino.mode = APFS_S_IFLNK | 0777;
				ino.nchildren = 1;
				ino.size = ino.alloced_size = size = sizeof(D97C_TARGET) - 1U;
			} else if (job) {''')
sub('strlen(am->am_synth[i].name) == len &&\n\t\t    memcmp(am->am_synth[i].name, name, len)','strlen(d97c_name(&am->am_synth[i])) == len &&\n\t\t    memcmp(d97c_name(&am->am_synth[i]), name, len)')
sub('/* While mounting, before this volume is published.',r'''/* Called once on the unpublished System volume, after the four stock jobs. */
static void
d97c_preboot(struct apfs_mount *am)
{
	uint32_t bridge = 0, probe = 0;
	uint64_t priv = 0, pre = 0, id = 0;
	uint8_t dt = 0;
	struct apfs_inode existing;
	extern void loader_log_line(const char *);
	if (!PE_parse_boot_argn("bb", &bridge, sizeof(bridge)) || bridge != 1 ||
	    !PE_parse_boot_argn("mpss_probe", &probe, sizeof(probe)) || probe != 5 ||
	    !am->am_synth || am->am_nsynth != D96_CC_COUNT || am->am_nsynth >= APFS_SYNTH_MAX)
		return;
	if (apfs_lookup(&am->am_vol, APFS_ROOT_DIR_INO_NUM, "private", 7, &priv, &dt) || dt != DT_DIR ||
	    apfs_lookup(&am->am_vol, priv, "preboot", 7, &pre, &dt) || dt != DT_DIR ||
	    apfs_lookup(&am->am_vol, pre, D97C_NAME, sizeof(D97C_NAME)-1U, &id, &dt) != ENOENT ||
	    apfs_inode_get(&am->am_vol, D97C_LINK, &existing) != ENOENT ||
	    apfs_synth_find(am, pre, D97C_NAME, sizeof(D97C_NAME)-1U)) {
		loader_log_line("D97c preboot link skipped\n");
		return;
	}
	struct apfs_synth *sy = &am->am_synth[am->am_nsynth];
	sy->parent = pre;
	sy->id = D97C_LINK;
	am->am_nsynth++;
	loader_log_line("D97c preboot link installed\n");
}

/* While mounting, before this volume is published.''')
sub('am->am_nsynth=D96_CC_COUNT;', 'am->am_nsynth=D96_CC_COUNT;\n\td97c_preboot(am);')
end()
start('apfs_vnops.c')
sub('#include "jobs.h"',shared)
sub('''				error = apfs_vnop_readdir_one(&rc, am->am_synth[i].name,
				    strlen(am->am_synth[i].name), am->am_synth[i].id, cc_job(am->am_synth[i].id) ? DT_REG : DT_DIR);''','''				const struct apfs_synth *sy = &am->am_synth[i];
				const char *entry = d97c_name(sy);
				error = apfs_vnop_readdir_one(&rc, entry, strlen(entry), sy->id,
				    sy->id == D97C_LINK ? DT_LNK : (cc_job(sy->id) ? DT_REG : DT_DIR));''')
sub('''	link = os_atomic_load(&an->an_link, acquire);''','''	if (an->an_id == D97C_LINK) {
		char target[] = D97C_TARGET;
		return uiomove(target, (int)(sizeof(target) - 1U), ap->a_uio);
	}
	link = os_atomic_load(&an->an_link, acquire);''')
end()
start('hakios_nx789j_modem.c',prev)
sub('	int pre = d96j_path("/private/preboot");', '''	int real = d96j_path("/redwood'''+root+'''");
	int pre = d96j_path("/private/preboot");''')
sub('say("D96j paths preboot=',r'''say("D97c source=%d via_link=%d\n", real, fw);
	say("D96j paths preboot=''')
end()
b=(prev/'build97b.py').read_text().replace('dada-port97b','dada-port97c').replace('radio97b','radio97c').replace('dada-port97a/','dada-port97b/').replace('radio97a','radio97b').replace('104d70aa857e4943d287f7e19108652aee6222b6676248fc7e5ce20d7a7d30cc','cc85ed1f9fc278afc7803c20a676f9c389d9f1d5a053e82100f275a2523b26c5')
i=b.index(' cpp=f.suffix');j=b.index('new=list(seq)',i)
b=b[:i]+''' if f.name.startswith('apfs_'):
  (d/'jobs.h').write_bytes(P('jobs.h').read_bytes())
  return P(cc(('bsd/DEVELOPMENT/'+f.stem+'.o','bsd/miscfs/apfs/'+f.name,f.read_text(),[]))[1])
 built=P(cc(('bsd/DEVELOPMENT/hakios_dada_dpu.o','bsd/dev/'+f.name,f.read_text(),['-I',str(hdr),'-I',str(hdr/'dev')]))[1])
 return built.replace(d/(f.stem+built.suffix))
'''+b[j:]
P('build97c.py').write_text(b)

