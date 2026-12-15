from pathlib import Path as P
import re,json,difflib
parent=P('../dada-port96')
log=P((parent/'current-session.txt').read_text().strip())
sizes={}
for n in ['modemst1','modemst2','fsg','fsc']:
 s=(log/(n+'-size.txt')).read_text()
 sizes[n]=int(re.search('partition-size:'+n+r':\s*(0x[0-9A-Fa-f]+)',s)[1],16)
assert list(sizes.values())==[8388608]*3+[1048576]
P('sizes.json').write_text(json.dumps(sizes,indent=2))
for name in ('build96.py','pack96.py','audit96.py','collect96.py','review96.py'):
 s=(parent/name).read_text().replace('dada-port96','dada-port96a')
 s=s.replace('modemst1=1024,modemst2=1024,fsg=1024,fsc=32','modemst1=2048,modemst2=2048,fsg=2048,fsc=256')
 P(name).write_text(s)
s=orig=(parent/'hakios_bb_efs.c').read_text()
s=re.sub(r'^\s*\.expected_(?:first|last)_lba = \d+ULL,\n','\n',s,flags=re.M)
s=s.replace('\tuint64_t    expected_first_lba;\n\tuint64_t    expected_last_lba;\n','')
s=s.replace('expected_sectors = 1024ULL','expected_sectors = 2048ULL').replace('expected_sectors = 32ULL','expected_sectors = 256ULL')
s=s.replace('GPT Geometry (NX789J partition-table.md)','GPT sizes (dada fastboot, 2026-12-14)').replace(' (real LUN5 is 32 MiB = 8192 blks)','')
s=s.replace('if (named != typed) {','''if (named) EFS_LOG("D96a entry %s first=%llu blocks=%llu type_ok=%u\\n",
			    g_efs_part_specs[p].name,(unsigned long long)ef,(unsigned long long)(el-ef+1),(unsigned)typed);
			if (named != typed) {''')
s=s.replace('if (!mirror) {','if (!mirror) { EFS_LOG("D96a secondary GPT unavailable or mismatched\\n");')
assert 'expected_first' not in s and s.count('expected_sectors = 2048ULL')==3
P('hakios_bb_efs.c').write_text(s)
P('layout.patch').write_text(''.join(difflib.unified_diff(orig.splitlines(1),s.splitlines(1))))
s=(parent/'test_efs.c').read_text().replace('a->expected_first_lba+64','96+2048*i').replace('a->expected_last_lba+64','96+2048*i+(i==3?256:2048)-1')
s=s.replace('i<12;i++','i<14;i++').replace('case 11:', '''case 12:put(e+40,96+1024-1,8);mirror();break;
   case 13:put(e+128*3+40,96+2048*3+32-1,8);mirror();break;
   case 11:''').replace('malformed x12','malformed x14').replace('uint8_t v=67,t=0;', '''assert(hakios_bb_efs_size(0)==8388608 && hakios_bb_efs_size(3)==1048576);
 uint8_t v=67,t=0;
 assert(!hakios_bb_efs_write(0,8388607,&v,1));
 assert(!hakios_bb_efs_read(0,8388607,&t,1) && t==67);
 assert(hakios_bb_efs_write(0,8388608,&v,1));''')
P('test_efs.c').write_text(s)
