#define HAKIOS_BB_EFS_HOST_TEST 1
#include "hakios_bb_efs.c"
#include <assert.h>
#define B 4096u
#define L 8191u
static uint8_t disk[B*(L+1)];
static int payload,fail;
static int fail_lba=-1;
static unsigned min_backup=L-1;
static uint64_t mock_blocks=L+1;
static uint32_t mock_bytes=B;
int redwood_ufs_efs_geometry(uint64_t *blocks,uint32_t *bytes){
 *blocks=mock_blocks;*bytes=mock_bytes;return 0;
}
static int fake(uint8_t lun,uint64_t offset,void *buf,uint64_t len,void *ctx) {
 assert(lun==5 && offset<=sizeof(disk) && len<=sizeof(disk)-offset);
 if (offset/B==(uint64_t)fail_lba) return EIO;
 if (offset>=3*B && offset<min_backup*B) {payload++; if(fail)return EIO;}
 memcpy(buf,disk+offset,len);return 0;
}
static void put(uint8_t *p,uint64_t n,int size){for(int i=0;i<size;i++)p[i]=(n>>(8*i))&255;}
static void mirror(void){
 uint8_t *e=disk+2*B;
 memcpy(disk+(L-1)*B,e,B);
 for(int backup=0;backup<2;backup++){
  uint8_t *p=disk+(backup?L:1)*B; memset(p,0,B);memcpy(p,"EFI PART",8);
  put(p+8,65536,4);put(p+12,92,4);put(p+24,backup?L:1,8);put(p+32,backup?1:L,8);
  put(p+40,4,8);put(p+48,L-2,8);p[56]=42;put(p+72,backup?L-1:2,8);
  put(p+80,32,4);put(p+84,128,4);put(p+88,efs_gpt_crc32(e,B,false),4);
  put(p+16,efs_gpt_crc32(p,92,true),4);
 }
}
static void setup(void) {
 hakios_bb_efs_test_reset(fake,NULL,true);payload=0;fail=0;memset(disk+B,0,B*2);
 for(int i=0;i<4;i++){
  uint8_t *p=disk+2*B+128*i;const struct efs_part_spec *a=&g_efs_part_specs[i];
  memcpy(p,a->type_guid,16);p[16]=1+i;
  put(p+32,96+2048*i,8);put(p+40,96+2048*i+(i==3?256:2048)-1,8);
  for(int j=0;a->name[j];j++)p[56+j*2]=a->name[j];
 }
 mirror();
}
static void recheck(uint8_t *h){put(h+16,efs_gpt_crc32(h,92,true),4);}
static void extra96c(void){
 uint8_t *p=disk+B,*h=disk+L*B;
 for(unsigned n=0;n<16;n++){
  setup();fail_lba=-1;mock_blocks=L+1;mock_bytes=B;
  const char *why=NULL;
  switch(n){
   case 0:mock_blocks=L;why="unit-end";break;
   case 1:mock_bytes=512;why="unit-size";break;
   case 2:fail_lba=L;why="backup-io";break;
   case 3:h[0]=0;why="backup-format";break;
   case 4:h[16]^=1;why="backup-header-crc";break;
   case 5:h[40]^=1;recheck(h);why="backup-geometry";break;
   case 6:h[56]^=1;recheck(h);why="unit-identity";break;
   case 7:put(h+72,UINT64_MAX,8);recheck(h);why="array-bounds";break;
   case 8:put(h+72,96,8);recheck(h);why="array-bounds";break;
   case 9:put(h+72,L,8);recheck(h);why="array-bounds";break;
   case 10:h[88]^=1;recheck(h);why="array-crc-field";break;
   case 11:fail_lba=L-1;why="array-io";break;
   case 12:disk[(L-1)*B+64]^=1;why="array-content";break;
   case 13:put(p+48,L-1,8);recheck(p);why="reserved-space";break;
   case 14:put(h+80,128,4);recheck(h);why="array-bounds";break;
   case 15:put(h+84,256,4);recheck(h);why="array-bounds";break;
  }
  int rc=hakios_bb_efs_check_layout();
  assert(rc==(fail_lba>=0?EIO:EINVAL) && strstr(g_test_last_log,why) && !payload && !hakios_bb_efs_ready());
 }
 for(int gap=0;gap<=24;gap++){
  setup();min_backup=L-1-gap;
  put(p+48,min_backup-1,8);recheck(p);
  put(h+48,min_backup-1,8);put(h+72,min_backup,8);recheck(h);
  memcpy(disk+min_backup*B,disk+2*B,B);
  if(gap)memset(disk+(L-1)*B,0,B);
  assert(hakios_bb_efs_check_layout()==0 && !payload && !hakios_bb_efs_ready());
 }
 min_backup=L-1;
 puts("D96c 16 failure paths and 25 valid array placements verified");
}

int main(void) {
 extra96c();
 uint8_t *e=disk+2*B;
 for(int i=0;i<14;i++){
  setup();
  switch(i){
   case 0:e[0]^=1;mirror();break;
   case 1:e[56]^=1;mirror();break;
   case 2:put(e+40,1200,8);mirror();break;
   case 3:memcpy(e+512,e,128);e[512]^=1;e[528]=8;e[568]='z';mirror();break;
   case 4:disk[B+16]^=1;break;
   case 5:disk[L*B+16]^=1;break;
   case 6:disk[(L-1)*B+65]^=1;break;
   case 7:e[16]=2;mirror();break;
   case 8:put(e+32,UINT64_MAX,8);mirror();break;
   case 9:put(e+40,1090,8);mirror();break;
   case 10:memset(e+16,0,16);mirror();break;
   case 12:put(e+40,96+1024-1,8);mirror();break;
   case 13:put(e+128*3+40,96+2048*3+32-1,8);mirror();break;
   case 11:memcpy(e+512,e,128);e[528]=8;put(e+544,4000,8);put(e+552,5023,8);mirror();break;
  }
  assert(hakios_bb_efs_load()!=0 && payload==0 && !hakios_bb_efs_ready());
 }
 setup();assert(!hakios_bb_efs_check_layout() && !payload);
 fail=1;assert(hakios_bb_efs_load() && !hakios_bb_efs_ready());
 setup();hakios_bb_efs_test_set_enabled(false);assert(hakios_bb_efs_load()==ENODEV && !payload);
 hakios_bb_efs_test_set_enabled(true);assert(!hakios_bb_efs_load());
 assert(hakios_bb_efs_ready() && !hakios_bb_efs_verify());
 assert(hakios_bb_efs_size(0)==8388608 && hakios_bb_efs_size(3)==1048576);
 uint8_t v=67,t=0;
 assert(!hakios_bb_efs_write(0,8388607,&v,1));
 assert(!hakios_bb_efs_read(0,8388607,&t,1) && t==67);
 assert(hakios_bb_efs_write(0,8388608,&v,1));assert(!hakios_bb_efs_write(0,0,&v,1));assert(!hakios_bb_efs_read(0,0,&t,1) && t==67);
 assert(!disk[96*B] && !hakios_bb_efs_verify());
 assert(hakios_bb_efs_write(0,UINT64_MAX,&v,1));
 assert(hakios_bb_efs_reset_shadow(1)==0);
 assert(!hakios_bb_efs_read(0,0,&t,1) && !t);
 hakios_bb_efs_set_fsg_readonly(true);assert(hakios_bb_efs_write(HAKIOS_EFS_FSG,0,&v,1)==EROFS);
 disk[96*B]=4;assert(hakios_bb_efs_verify()!=0 && !hakios_bb_efs_ready());
 assert(hakios_bb_efs_write(0,0,&v,1)!=0);
 hakios_bb_efs_test_reset(NULL,NULL,false);
 puts("PASS EFS relocated GPT, malformed x14, no data before metadata, read failure, RAM shadow+rollback, tamper");
}
