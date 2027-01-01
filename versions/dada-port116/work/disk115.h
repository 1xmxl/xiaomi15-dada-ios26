#pragma once
#define BLOCK115 4096u
#define FIRST_LBA115 5061120ULL
#define LOG_LBA115 5060608ULL
#define READ_LIMIT115 (128u << 20)
#define DARWIN_BLOCKS115 5242880ULL
#define BLOCK_PART_GPT_CRC 2u
static uint32_t word115(const uint8_t *p){
    uint32_t result; memcpy(&result,p,4);return result;
}
static int zero115(const uint8_t *p,unsigned count){
    while(count--)if(*p++)return 0;
    return 1;
}
static unsigned disk_size115(const uint8_t *h,uint64_t blocks){
    if(blocks!=DARWIN_BLOCKS115 || memcmp(h,"DADABOOT",8) || !zero115(h+16,BLOCK115-16))return 0;
    unsigned len=word115(h+8);
    if(len<BLOCK115 || len>READ_LIMIT115 || FIRST_LBA115+1+(len+4095u)/4096u>blocks)return 0;
    return len;
}
static int mode115(const char *s){
    int mode=-1;
    for(unsigned i=0;s[i];){
        if(i>=920)return -1;
        if(s[i]==' '){i++;continue;}
        unsigned start=i;
        while(s[i] && s[i]!=' '){if(i>=920)return -1;i++;}
        if(i-start>=5 && !memcmp(s+start,"xram=",5)){
            char c=s[start+5];
            if(mode>=0 || i-start!=6 || c<'0'||c>'2')return -1;
            mode=c-'0';
        }
    }
    return mode<0?0:mode;
}
static int args115(const uint8_t *p,unsigned n){
    if(!n || n>921 || p[n-1])return 0;
    for(unsigned i=0;i+1<n;i++)if(p[i]<32 || p[i]>126)return 0;
    if(mode115((const char*)p)<0)return 0;
    const char *want[]={"cpus=8","ufs=2","ufs_native=1","ufs_native_only=1","rd=md0","var_fs=hfs","dada_system=darwin"};
    unsigned mask=0;
    for(unsigned i=0;i<n-1;){
        if(p[i]==' '){++i;continue;}
        unsigned start=i;
        while(i<n-1 && p[i]!=' ')i++;
        unsigned len=i-start;
        if((len>=8&&!memcmp(p+start,"bootcpu=",8)) || (len>=8&&!memcmp(p+start,"cpumask=",8)))return 0;
        for(unsigned j=0;j<sizeof(want)/sizeof(*want);j++){
            unsigned k=0;while(want[j][k]!='=')k++;k++;
            if(len>=k && !memcmp(p+start,want[j],k)){
                while(want[j][k])k++;
                if(len!=k || memcmp(p+start,want[j],k) || (mask&(1u<<j)))return 0;
                mask|=1u<<j;
            }
        }
    }
    return mask==127u;
}
/* Validate all bounds before the original XNUP parser sees any disk entry. */
static int xnup115(const uint8_t *p,unsigned len,uint32_t crc){
    if(len<BLOCK115 || len>READ_LIMIT115 || memcmp(p,"XNUP",4) || word115(p+4)!=len-8 ||
       ufs_crc32(p,len)!=crc)return 0;
    unsigned seen=0;
    for(unsigned off=8;len-off>=24;){
        const uint8_t *e=p+off;off+=24;
        unsigned n=word115(e+16);
        if(!*e)return seen==7 && len==off && zero115(e,24);
        if(!n || n>len-off || word115(e+20))return 0;
        unsigned padded=(n+15u)&~15u;
        if(padded>len-off || !zero115(p+off+n,padded-n))return 0;
        unsigned bit=0;
        if(!memcmp(e,"kernel",7) && zero115(e+7,9) && n>=4096 && word115(p+off)==0xfeedfacfu)bit=1;
        if(!memcmp(e,"ramdisk",8) && zero115(e+8,8) && n>=4096 && !memcmp(p+off+32,"NXSB",4))bit=2;
        if(!memcmp(e,"cmdline",8) && zero115(e+8,8) && args115(p+off,n))bit=4;
        if(!bit || (seen&bit))return 0;
        seen|=bit;off+=padded;
    }
    return 0;
}
static int stamp115(uint8_t *flags,uint32_t *crc,const uint8_t *data,unsigned size){
    if(*flags!=BLOCK_PART_UNIT || size!=BLOCK115 || memcmp(data,"EFI PART",8))return 0;
    *crc=ufs_crc32(data,BLOCK115);*flags|=BLOCK_PART_GPT_CRC;return 1;
}
