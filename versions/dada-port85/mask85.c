#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include "MiniFramebufferIsland.h"
int main(void){
 struct fb_island_shape s; struct fb_island_mask m;
 int x,y,w,h; unsigned W=1206,H=2670;
 assert(!fb_island_shape_for_display(1200,H,&s));
 assert(fb_island_shape_for_display(W,H,&s));
 assert(fb_island_box(&s,W,H,W,H,&x,&y,&w,&h));
 assert(x==415 && y==30 && w==376 && h==110);
 void *store=malloc(fb_island_bytes(w,h));assert(store);
 fb_island_build(&m,&s,W,H,W,H,x,y,w,h,store);
 for(int fmt=0;fmt<2;fmt++){
  unsigned full=0,edge=0,unchanged=0;
  for(int r=-1;r<=h;r++){
   uint32_t row[1216],orig[1216],alpha=fmt?0xc0000000:0xff000000;
   for(int i=0;i<1216;i++)row[i]=orig[i]=(i*0x54321u+r*0x191919u);
   fb_island_row_zc(&m,r+y,row,fmt);
   for(int i=0;i<1216;i++){
    unsigned a=(i<x||i>=x+w||r<0||r>=h)?0:m.cover[r*w+i-x];
    if(a==255){full++;assert(row[i]==alpha);}
    else if(a){edge++;assert(row[i]==fb_island_dim(orig[i],255-a,fmt));}
    else{unchanged++;assert(row[i]==orig[i]);}
   }
  }
  printf("fmt=%d solid=%u edge=%u untouched=%u\n",fmt,full,edge,unchanged);
  assert(full>38000 && edge<1000 && edge>0);
 }
 free(store);
}
