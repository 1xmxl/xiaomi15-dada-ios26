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
