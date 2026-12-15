from pathlib import Path as P
import re,json,plistlib
w=P('next');o=w/'out';o.mkdir(exist_ok=True)
def write(n,b):(o/n).write_text(b,newline='\n')
jobs=sorted(P('stock').glob('com.apple.*.plist'))
assert len(jobs)==4
hdr='''/* Stock 23G90 jobs, exposed only as immutable synthetic files on System. */
#define D96_CC_BASE (APFS_SYNTH_BASE + 0x100ULL)
#define D96_CC_COUNT 4U
'''
for i,p in enumerate(jobs):
 b=p.read_bytes()
 assert plistlib.loads(b)['Label'].startswith('com.apple.CommCenter')
 hdr+=f'static const uint8_t cc_blob_{i}[] = {{\n'
 for k in range(0,len(b),24):hdr+='    '+','.join(map(str,b[k:k+24]))+',\n'
 hdr+='};\n'
hdr+='static const struct d96_job {const char *name; const uint8_t *bytes; size_t size;} cc_jobs[] = {\n'
for i,p in enumerate(jobs):hdr+='    {"%s",cc_blob_%d,sizeof(cc_blob_%d)},\n'%(p.name,i,i)
hdr+='''};
static inline const struct d96_job *
cc_job(uint64_t id)
{
	return id >= D96_CC_BASE && id < D96_CC_BASE+D96_CC_COUNT ?
	    &cc_jobs[id-D96_CC_BASE] : NULL;
}
'''
write('jobs.h',hdr)
v=(w/'apfs_vfsops.c').read_text()
v=v.replace('#include <pexpert/pexpert.h>','#include <pexpert/pexpert.h>\n#include "jobs.h"')
v=v.replace('ino.mode = APFS_S_IFDIR | 0755;', '''const struct d96_job *job = cc_job(obj_id);
			if (job) {
				ino.mode = APFS_S_IFREG | 0644;
				ino.nchildren = 1;
				ino.size = ino.alloced_size = size = job->size;
			} else {
				ino.mode = APFS_S_IFDIR | 0755;
			}''')
k=v.index('static int\napfs_mount_common(')
v=v[:k]+r'''/* While mounting, before this volume is published. Never shadow a real job. */
static void
d96_system_jobs(struct apfs_mount *am)
{
	uint32_t enabled = 0, dada = 0;
	uint64_t parent = APFS_ROOT_DIR_INO_NUM, id = 0;
	uint8_t dt = 0;
	const char *const path[] = { "System", "Library", "LaunchDaemons" };
	extern void loader_log_line(const char *);
	if (!PE_parse_boot_argn("dada_cc",&enabled,sizeof(enabled)) || enabled != 1 ||
	    !PE_parse_boot_argn("dada",&dada,sizeof(dada)) || dada != 1 ||
	    strcmp(am->am_vol.name,"System") || am->am_synth != NULL) return;
	for (unsigned i=0;i<3;i++) {
		if (apfs_lookup(&am->am_vol,parent,path[i],strlen(path[i]),&id,&dt) || dt != DT_DIR) return;
		parent = id;
	}
	if (apfs_lookup(&am->am_vol,parent,"com.redwood.demo.plist",
	    sizeof("com.redwood.demo.plist")-1,&id,&dt) || dt != DT_REG) return;
	for (unsigned i=0;i<D96_CC_COUNT;i++) {
		struct apfs_inode existing;
		if (apfs_lookup(&am->am_vol,parent,cc_jobs[i].name,strlen(cc_jobs[i].name),&id,&dt) != ENOENT ||
		    apfs_inode_get(&am->am_vol,D96_CC_BASE+i,&existing) != ENOENT) {
			loader_log_line("D96e existing job or inode, skipped\n");
			return;
		}
	}
	am->am_synth = kalloc_data(APFS_SYNTH_MAX * sizeof(*am->am_synth),Z_WAITOK|Z_ZERO);
	if (!am->am_synth) return;
	for (unsigned i=0;i<D96_CC_COUNT;i++) {
		struct apfs_synth *sy=&am->am_synth[i];
		sy->parent=parent;
		sy->id=D96_CC_BASE+i;
		strlcpy(sy->name,cc_jobs[i].name,sizeof(sy->name));
	}
	am->am_nsynth=D96_CC_COUNT;
	loader_log_line("D96e System CommCenter jobs=4 ro\n");
}

'''+v[k:]
v=v.replace('#include <sys/attr.h>','#include <sys/attr.h>\n#include <sys/dirent.h>')
v=v.replace('vfs_setfsprivate(mp, am);','apfs_lock(am);\n\td96_system_jobs(am);\n\tapfs_unlock(am);\n\tvfs_setfsprivate(mp, am);')
write('apfs_vfsops.c',v)
v=(w/'apfs_vnops.c').read_text()
v=v.replace('#include <vfs/vfs_support.h>','#include <vfs/vfs_support.h>\n#include "jobs.h"')
v=v.replace('am->am_synth[i].id, DT_DIR);','am->am_synth[i].id, cc_job(am->am_synth[i].id) ? DT_REG : DT_DIR);')
assert v.count('error = apfs_read_file(')==3
v=v.replace('error = apfs_read_file(','error = d96_read_file(')
k=v.index('/* The inode record')
v=v[:k]+r'''static inline int
d96_read_file(struct apfs_vol *vol, const struct apfs_inode *ino, struct apfs_cfile *cf,
    uint64_t off, void *buf, size_t len, size_t *out)
{
	const struct d96_job *job = cc_job(ino->obj_id);
	if (!job) return apfs_read_file(vol,ino,cf,off,buf,len,out);
	*out = off < job->size ? MIN(len,job->size-(size_t)off) : 0;
	if (*out) {
		memcpy(buf,job->bytes+off,*out);
		if (!off) {
			extern void loader_log_line(const char *);
			loader_log_line("D96e job read ");
			loader_log_line(job->name);
			loader_log_line("\n");
		}
	}
	return 0;
}

'''+v[k:]
write('apfs_vnops.c',v)
s=P('redwood_image.c').read_text()
s=s.replace('vol->fat_probed = true;','/* A lookup before UFS is ready must not permanently poison this cache. */').replace('vol->fat_ready = true;', 'vol->fat_probed = vol->fat_ready = true;')
write('redwood_image.c',s)
s=P('hakios_nx789j_modem.c').read_text()
s=s.replace('extern int redwood_mpss_fat_info(',re.search(r'extern int redwood_mpss_fat_info.*?;',s).group().replace('mpss','modem')+'\nextern int redwood_modem_fat_iter(int (*cb)(const char *, uint32_t, bool, void *), void *);\nextern int redwood_mpss_fat_info(',1)
k=s.index('static void\nstep2_scan_modem_firmware')
s=s[:k]+r'''static int
d96_ipa_inventory(const char *name,uint32_t size,bool dir,void *ctx)
{
	if (!dir && (has_prefix_ci(name,"ipa") || has_prefix_ci(name,"fw_ipa") ||
	    has_prefix_ci(name,"gsi"))) say("D96e %s %s bytes=%u\n",(char *)ctx,name,size);
	return 0;
}

'''+s[k:]
k=s.index('verify_mdt_stream("ipa_fws"')
s=s[:k]+r'''char common[16]={0};
	int err96=redwood_modem_fat_info(common,sizeof(common),&bps,&csz,&entries);
	say("D96e common=%s rc=%d MPSS ok=%u fail=%u\n",common,err96,ok_segs,fail_segs);
	if (!err96) (void)redwood_modem_fat_iter(d96_ipa_inventory,common);
	(void)redwood_mpss_fat_iter(d96_ipa_inventory,part);
	'''+s[k:]
write('hakios_nx789j_modem.c',s)

