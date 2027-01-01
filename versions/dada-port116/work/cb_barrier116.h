#pragma once
/* Shared with the Linux regression suite. The device only authorizes a single
 * unambiguous boot policy and the in-cache 23G90 CoreBluetooth implementation. */
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>

#define CB116_OFFSET 0x7702cu
#define CB116_MAX_ARGS 1024u
#define CB116_MAX_CMDS 65536u
static const unsigned char cb116_uuid[16] = {
    0xba,0x46,0x24,0x6d,0xdd,0xf9,0x36,0xdb,0xa8,0x13,0xab,0x5d,0xef,0x18,0xae,0x2c
};
static inline bool cb116_space(char c) { return c==' ' || (c>='\t' && c<='\r'); }
static inline bool cb116_eligible(const char *name,const char *opt) {
    return name && !strcmp(name,"Preferences") && (!opt || strcmp(opt,"0"));
}
static inline bool cb116_args(const char *buf,size_t n) {
    if (!buf || n<2 || n>CB116_MAX_ARGS || buf[n-1] || memchr(buf,0,n-1)) return false;
    const char *end=buf+n-1;
    bool seen=false, denied=false;
    while (buf<end) {
        if (cb116_space(*buf)) { ++buf; continue; }
        const char *tok=buf;
        while (buf<end && !cb116_space(*buf)) ++buf;
        size_t len=(size_t)(buf-tok);
        if (len==16 && !memcmp(tok,"cb_barrier_fix=0",16)) return false;
        if (len==9 && !memcmp(tok,"exec_deny",9)) return false;
        if (len<10 || memcmp(tok,"exec_deny=",10)) continue;
        /* exec_deny_names in kern_exec.c is a 128-byte TUNABLE_STR. */
        if (seen || len==10 || len-10>=128) return false;
        seen=true;
        const char *word=tok+10;
        for (;;) {
            const char *sep=memchr(word,',',(size_t)(buf-word));
            const char *tail=sep ? sep : buf;
            if (tail==word) return false;
            if (tail-word==10 && !memcmp(word,"bluetoothd",10)) denied=true;
            if (!sep) break;
            word=sep+1;
        }
    }
    return seen && denied;
}
typedef int (*cb116_reader)(char *,size_t *);
static inline bool cb116_policy(const char *name,const char *opt,cb116_reader readargs) {
    if (!cb116_eligible(name,opt)) return false;
    size_t n=0;
    if (readargs(NULL,&n) || n<2 || n>CB116_MAX_ARGS) return false;
    char *buf=malloc(n);
    if (!buf) return false;
    memset(buf,0xff,n);
    size_t got=n;
    bool allowed=!readargs(buf,&got) && got==n && cb116_args(buf,n);
    free(buf);
    return allowed;
}

static inline uint32_t cb116_u32(const unsigned char *p) {
    uint32_t x; memcpy(&x,p,sizeof x); return x;
}
static inline uint64_t cb116_u64(const unsigned char *p) {
    uint64_t x; memcpy(&x,p,sizeof x); return x;
}
/* 64-bit little-endian Mach-O. The shared cache has nonzero fileoff, so
 * derive runtime addresses from the header and __TEXT, not the file offset. */
static inline bool cb116_image(const unsigned char *p,size_t available,uint64_t *textlen) {
    static const char path[]="/System/Library/Frameworks/CoreBluetooth.framework/CoreBluetooth";
    if (!p || available<32 || cb116_u32(p)!=0xfeedfacf ||
        cb116_u32(p+4)!=0x0100000c || (cb116_u32(p+8)&255)!=2 || cb116_u32(p+12)!=6) return false;
    uint32_t count=cb116_u32(p+16), left=cb116_u32(p+20);
    if (left>CB116_MAX_CMDS || left>available-32 || count>left/8) return false;
    uint64_t size=0;
    bool uuid=false,idok=false;
    p+=32;
    for (uint32_t i=0;i<count;++i) {
        if (left<8) return false;
        uint32_t kind=cb116_u32(p), n=cb116_u32(p+4);
        if (n<8 || (n&7) || n>left) return false;
        if (kind==0x1b) {
            if (uuid || n!=24 || memcmp(p+8,cb116_uuid,16)) return false;
            uuid=true;
        } else if (kind==0xd) {
            if (idok || n<24) return false;
            uint32_t at=cb116_u32(p+8);
            if (at<24 || at>n || sizeof path>n-at || memcmp(p+at,path,sizeof path)) return false;
            idok=true;
        } else if (kind==0x19) {
            if (n<72) return false;
            if (!memcmp(p+8,"__TEXT",7)) {
                if (size || !(cb116_u32(p+60)&4)) return false;
                size=cb116_u64(p+32);
                if (size<CB116_OFFSET+4 || size>UINTPTR_MAX-(uintptr_t)(const void *)p) return false;
            }
        }
        p+=n; left-=n;
    }
    if (left || !uuid || !idok || !size) return false;
    *textlen=size;
    return true;
}
static inline bool cb116_abi(const char *cls,const char *sel,const char *types,unsigned argc,
                             uintptr_t base,uint64_t bytes,uintptr_t imp) {
    return cls && !strcmp(cls,"CBXpcConnection") && sel && !strcmp(sel,"_sendBarrier") &&
           types && !strcmp(types,"v16@0:8") && argc==2 && base && bytes>=4 &&
           bytes<=UINTPTR_MAX-base && imp>=base && imp-base<=bytes-4 && imp-base==CB116_OFFSET;
}
enum { CB116_IDLE,CB116_INSTALLING,CB116_INSTALLED };
struct cb116_state {
    _Atomic(uintptr_t) image;
    atomic_uint phase;
    atomic_bool skipped;
};
static inline bool cb116_publish(struct cb116_state *s,uintptr_t mh) {
    uintptr_t empty=0;
    return mh && atomic_compare_exchange_strong(&s->image,&empty,mh);
}
static inline uintptr_t cb116_claim(struct cb116_state *s) {
    unsigned idle=CB116_IDLE;
    uintptr_t base=atomic_load(&s->image);
    return base && atomic_compare_exchange_strong(&s->phase,&idle,CB116_INSTALLING) ? base : 0;
}
static inline void cb116_finish(struct cb116_state *s,bool ok) {
    atomic_store(&s->phase,ok?CB116_INSTALLED:CB116_IDLE);
}
static inline bool cb116_first_skip(struct cb116_state *s) {
    return !atomic_exchange(&s->skipped,true);
}
