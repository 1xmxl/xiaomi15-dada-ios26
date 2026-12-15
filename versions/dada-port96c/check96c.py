from pathlib import Path as P
import subprocess as sp,sys,hashlib,json
u=P('redwood_ufs.c').read_text()
i=u.index('struct loader_block_part {')
part=u[i:u.index('\n};',i)+3]
t=P('test_efs.c').read_text()
a=t.index('static int fail_lba')
b=t.index('static int fake')
t=t[:a]+r'''
static int fail_lba=-1;
static unsigned min_backup=L-1;
#define BLOCK_PART_UNIT 1
#define BLOCK_MAX_PARTS 160
'''+part+r'''
struct test_page { struct loader_block_part part[BLOCK_MAX_PARTS]; };
static struct test_page page,*ufs_page=&page;
static uint32_t ufs_parts=1;
static bool ufs_ready=1;
static uint8_t ufs_lun[BLOCK_MAX_PARTS]={5};
static uint64_t ufs_lun_offset[BLOCK_MAX_PARTS];
#define unit5 page.part[0]
#define mock_blocks unit5.blocks
#define mock_bytes unit5.block_size
'''+P('capacity96c.inc').read_text()+r'''
static void identity(void){
 unit5.flags=1;unit5.lun=unit5.unit=5;mock_blocks=L+1;mock_bytes=B;
 uint64_t n=0;uint32_t k=0;
 assert(!redwood_ufs_efs_geometry(&n,&k)&&n==L+1&&k==B);
 unit5.lun=3;assert(redwood_ufs_efs_geometry(&n,&k)==EINVAL);
 unit5.lun=255; ufs_lun[0]=255;assert(!redwood_ufs_efs_geometry(&n,&k));
 unit5.lun=5;ufs_lun[0]=5;
 unit5.flags=0;assert(redwood_ufs_efs_geometry(&n,&k)==ENOENT);unit5.flags=1;
 unit5.start_lba=1;assert(redwood_ufs_efs_geometry(&n,&k)==EINVAL);unit5.start_lba=0;
 ufs_lun_offset[0]=B;assert(redwood_ufs_efs_geometry(&n,&k)==EINVAL);ufs_lun_offset[0]=0;
 page.part[1]=unit5;ufs_parts=2;assert(redwood_ufs_efs_geometry(&n,&k)==EINVAL);
 ufs_parts=161;assert(redwood_ufs_efs_geometry(&n,&k)==ENXIO);ufs_parts=1;
 puts("PASS unit identity, capacity, ambiguous and out-of-range devices");
}
static unsigned first_data=3;
'''+t[b:]
assert P('capacity96c.inc').read_text() in u and P('secondary96c.inc').read_text() in P('hakios_bb_efs.c').read_text()
t=t.replace('offset>=3*B','offset>=first_data*B').replace('static void extra96c(void){',r'''static void many(void){
 for(unsigned n=4;n<=256;n++){
  setup();
  unsigned bytes=n*128,b=(bytes+B-1)/B;
  first_data=2+b;min_backup=L-b-3;
  memset(disk+3*B,0,7*B);
  memcpy(disk+min_backup*B,disk+2*B,b*B);
  for(int i=0;i<2;i++){
   uint8_t *h=disk+(i?L:1)*B;
   put(h+40,first_data,8);put(h+48,min_backup-1,8);
   put(h+72,i?min_backup:2,8);put(h+80,n,4);
   put(h+88,efs_gpt_crc32(disk+2*B,bytes,false),4);
   recheck(h);
  }
  if(bytes%b || bytes%B)disk[min_backup*B+bytes]^=1;
  assert(!hakios_bb_efs_check_layout()&&!payload);
  disk[min_backup*B+bytes-1]^=1;
  assert(hakios_bb_efs_check_layout()==EINVAL&&!payload);
 }
 min_backup=L-1;first_data=3;
 puts("PASS 253 valid arrays, final sector padding, 253 corrupt arrays");
}
static void extra96c(void){'''.replace('bytes%b || bytes%B','bytes%B')).replace(' extra96c();',' identity(); many(); extra96c();')
P('tmp/integration.c').write_text(t)
out=[]
for f in ['test_efs.c','tmp/integration.c','test_qmux.c']:
 exe='tmp/'+P(f).stem+'.exe'
 sp.run([sys.executable,'-m','ziglang','cc','-O2','-UNDEBUG','-I.','-Inewinc','-Inewinc/sys',f,'-o',exe],check=True)
 out.append(sp.check_output([exe],text=True))
 print(out[-1].strip(),flush=True)
for f in ['hakios_dada_cpu.c','hakios_bb_qmux.c','hakios_nx789j_modem.c','redwood_input.c','HakiosBaseband.cpp','policy96.inc']:
 assert P(f).read_bytes()==P('../dada-port96b',f).read_bytes()
P('windows96c.log').write_text(''.join(out)+'PASS V96b CPU, policy, bridge, input and modem sources unchanged\n')

