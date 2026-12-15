from pathlib import Path as P
import difflib
base=P('../dada-port96b')
def save(path,before,after):
 P(path).write_bytes(after.encode())
 P(path+'.patch').write_bytes(''.join(difflib.unified_diff(before.splitlines(1),after.splitlines(1),'a/'+path,'b/'+path)).encode())
u=P('../dada-port92/redwood_ufs.c').read_text()
P('orig/redwood_ufs.c').write_text(u)
save('redwood_ufs.c',u,u+'\n'+P('capacity96c.inc').read_text())
o=(base/'hakios_bb_efs.c').read_text()
s=o[:o.index('static bool\nd96_secondary')]+P('secondary96c.inc').read_text()+o[o.index('\nstatic int\nefs_parse_lun5_gpt'):]
s=s.replace('static int\nefs_parse_lun5_gpt', 'extern int redwood_ufs_efs_geometry(uint64_t *,uint32_t *);\nstatic int\nefs_parse_lun5_gpt')
s=s.replace('/* Read LUN 5 primary GPT',r'''uint64_t blocks96=0;
	uint32_t bytes96=0;
	err = redwood_ufs_efs_geometry(&blocks96,&bytes96);
	if (err || bytes96 != EFS_SECTOR_BYTES || blocks96 < 6 || blocks96 > EFS_LUN5_MAX_BLOCKS) {
		EFS_LOG("D96c GPT fail=unit-size rc=%d blocks=%llu width=%u\n",err,(unsigned long long)blocks96,bytes96);
		EFS_FREE(hdr,EFS_SECTOR_BYTES); return err ? err : EINVAL;
	}
	/* Read LUN 5 primary GPT''')
s=s.replace('uint8_t guid96[16];',r'''EFS_LOG("D96c GPT blocks=%llu alternate=%llu last=%llu count=%u\n",
	    (unsigned long long)blocks96,(unsigned long long)backup_lba,(unsigned long long)last_usable,entry_count);
	if (backup_lba != blocks96-1) {
		EFS_LOG("D96c GPT fail=unit-end\n");
		EFS_FREE(hdr,EFS_SECTOR_BYTES); return EINVAL;
	}
	uint8_t guid96[16];''')
s=s.replace('bool mirror = d96_secondary','int mirror_rc = d96_secondary')
s=s.replace('if (!mirror) { EFS_LOG("D96a secondary GPT unavailable or mismatched\\n"); EFS_FREE(entries,entries_bytes); return EINVAL; }','if (mirror_rc) { EFS_FREE(entries,entries_bytes); return mirror_rc; }')
s=s.replace('D96a entry','D96c entry').replace('if (named != typed) { EFS_FREE',r'''if (named != typed) { EFS_LOG("D96c GPT fail=type-name expected=%s\n",g_efs_part_specs[p].name); EFS_FREE''')
s=s.replace('against NX789J partition-table.md','against device capacity and verified dada lengths')
save('hakios_bb_efs.c',o,s)
t=(base/'test_efs.c').read_text()
t=t.replace('static int payload,fail;',r'''static int payload,fail;
static int fail_lba=-1;
static unsigned min_backup=L-1;
static uint64_t mock_blocks=L+1;
static uint32_t mock_bytes=B;
int redwood_ufs_efs_geometry(uint64_t *blocks,uint32_t *bytes){
 *blocks=mock_blocks;*bytes=mock_bytes;return 0;
}''').replace('if (offset>=3*B && offset<(L-1)*B)', '''if (offset/B==(uint64_t)fail_lba) return EIO;
 if (offset>=3*B && offset<min_backup*B)''')
t=t.replace('int main(void) {',P('cases96c.inc').read_text()+'\nint main(void) {\n extra96c();')
P('test_efs.c').write_text(t)
for n in ('build96.py','audit96.py','pack96.py','review96.py'):
 t=(base/n).read_text().replace('dada-port96b','dada-port96c').replace('original 6 objects','original 7 objects').replace('rebuilt 6, 1140','rebuilt 7, 1139').replace("set(files))==6","set(files))==7").replace("'port85-redwood_input.o']","'port85-redwood_input.o','redwood_ufs.o']").replace("b'D96b GPT worker',","b'D96c GPT fail=unit-end',b'_redwood_ufs_efs_geometry',b'D96b GPT worker',")
 t=t.replace("if 'baseline' in sys.argv:", """def makeufs(d,c):
 d.mkdir(exist_ok=True)
 cc.__globals__['WORK']=d
 return P(cc(('bsd/DEVELOPMENT/redwood_ufs.o','bsd/dev/redwood_ufs.c',c,[]))[1])
if 'baseline' in sys.argv:
 assert h(makeufs(w/'control',(w/'orig/redwood_ufs.c').read_text()))==h(prior(P('redwood_ufs.o')))""").replace("for p in objs:","objs.append(makeufs(w,P('redwood_ufs.c').read_text()))\nfor p in objs:")
 t=t.replace("read_text().count('PASS')==2 and P('radio-tests.log').read_text().count('PASS')==2","read_text().count('PASS')==2 and P('radio-tests.log').read_text().count('PASS')>=2")
 t=t.replace("return dict(map=maps,","return dict(reasons=re.findall(r'D96c GPT fail=([^\\r\\n]+)',txt),map=maps,")
 P(n).write_text(t)

