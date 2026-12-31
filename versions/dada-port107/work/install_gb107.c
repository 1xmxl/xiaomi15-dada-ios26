/* Local, one-boot seeding of the two app bundles used by the V68 registrar. */
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/mount.h>
#include <unistd.h>
#include <CommonCrypto/CommonDigest.h>
#define ROOT "/private/var/dada-apps"
#define REG "/redwood/bin/dada-register-gb"
struct item { int version; const char *source, *name; long long bytes; int executable; unsigned char sha[32]; };
static const struct item entries[] = {
#include "gb_entries.inc"
};
static void logmsg(const char *fmt, ...) {
    char buf[380];
    va_list ap; va_start(ap,fmt); vsnprintf(buf,sizeof buf,fmt,ap); va_end(ap);
    int fd=open("/dev/console",O_WRONLY|O_NONBLOCK);
    if(fd>=0){ (void)write(fd,buf,strlen(buf)); close(fd); }
    fputs(buf,stdout); fflush(stdout);
}
static bool dir(const char *name){
    struct stat st;
    if(mkdir(name,0755) && errno!=EEXIST)return false;
    return !lstat(name,&st) && S_ISDIR(st.st_mode);
}
static bool write_file(const struct item *e,char *name){
    for(char *s=name+sizeof(ROOT);*s;s++) if (*s=='/'){
        *s=0;bool ok=dir(name);*s='/';if(!ok)return false;
    }
    int in=open(e->source,O_RDONLY|O_NOFOLLOW);
    if(in<0)return false;
    int out=open(name,O_CREAT|O_WRONLY|O_EXCL|O_NOFOLLOW,0600);
    if(out<0){close(in);return false;}
    static unsigned char buffer[128*1024];
    long long remaining=e->bytes;
    CC_SHA256_CTX sha; CC_SHA256_Init(&sha);
    bool ok=true;
    while(remaining>0 && ok){
        ssize_t n=read(in,buffer,sizeof(buffer));
        if(n<0 && errno==EINTR)continue;
        if(n<=0 || n>remaining){ok=false;break;}
        CC_SHA256_Update(&sha,buffer,(CC_LONG)n);
        for(ssize_t done=0;done<n;){
            ssize_t k=write(out,buffer+done,(size_t)(n-done));
            if(k<0 && errno==EINTR)continue;
            if(k<=0){ok=false;break;}
            done+=k;
        }
        remaining-=n;
    }
    unsigned char sum[32];CC_SHA256_Final(sum,&sha);
    if(remaining || memcmp(sum,e->sha,32) || fchmod(out,e->executable?0755:0644))ok=false;
    if(close(out))ok=false;
    close(in);
    return ok;
}
static bool place(int v){
    char dst[96],stage[]=ROOT "/.usb-gb-XXXXXX",path[1024];
    snprintf(dst,sizeof dst,ROOT "/Geekbench %d.app",v);
    struct stat st;
    if(!lstat(dst,&st)){
        if(!S_ISDIR(st.st_mode))return false;
        logmsg("GB_USB existing %d kept\n",v);
        return true;
    }
    if(errno!=ENOENT || !mkdtemp(stage))return false;
    unsigned count=0;
    for(size_t i=0;i<sizeof(entries)/sizeof(entries[0]);i++){
        const struct item *e=entries+i;
        if(e->version!=v)continue;
        if(snprintf(path,sizeof path,"%s/%s",stage,e->name)>=(int)sizeof path || !write_file(e,path)){
            logmsg("GB_USB file %d failed %s errno=%d\n",v,e->name,errno);return false;
        }
        count++;
    }
    if(!count || chmod(stage,0755) || rename(stage,dst))return false;
    logmsg("GB_USB installed %d verified=%u\n",v,count);
    return true;
}
int main(void){
    struct statfs fs;
    if(statfs("/private/var",&fs) || strcmp(fs.f_mntonname,"/private/var") || !dir(ROOT)){
        logmsg("GB_USB /private/var unavailable errno=%d\n",errno);return 1;
    }
    logmsg("GB_USB begin freeMiB=%llu\n",((unsigned long long)fs.f_bavail*fs.f_bsize)>>20);
    if(!place(5) || !place(6)){logmsg("GB_USB incomplete errno=%d\n",errno);return 1;}
    sync();
    execl(REG,REG,(char *)NULL);
    logmsg("GB_USB registration launch failed errno=%d\n",errno);return 1;
}
