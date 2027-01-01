#define RW_POSTER_HOST_TEST 1
#define RW_POSTER_POSIX_TEST 1
#include <stdio.h>
#include <assert.h>
#include "inject_poster26.c"
typedef void *id;
typedef const char *SEL;
typedef void (*IMP)(id,SEL,id);
typedef struct {const char *types; IMP imp;} *Method;
#define method_getTypeEncoding(m) ((m)->types)
#define method_getImplementation(m) ((m)->imp)
#define method_setImplementation(m,f) ((m)->imp=(f))
typedef id Class;
typedef struct {size_t location,length;} rw_nsrange_t;
#define Nil NULL
#define nil NULL
#define sel_registerName(x) (x)
#define objc_getClass(x) ((void *)"class")
#define objc_autoreleasePoolPush() NULL
#define objc_autoreleasePoolPop(x) ((void)(x))
#define rw_poster_responds(x,y) 1
#define rw_poster_say(...) ((void)0)
static bool g_v29_poster_fix=true,g_is_posterboard=true,g_poster_verbose=false;
static uint32_t g_log_gallery_filter;
static int queries,sets,fetches,callbacks;
struct dict {size_t n; char *key[6];size_t lengths[6];};
static struct dict first,buf[2],*cur;
static size_t capped;
static id object(id v,SEL s){return strcmp(s,"allKeys")==0?v:cur;}
static unsigned long count(id v,SEL s){return *(size_t*)v;}
static id index_or_cap(id v,SEL s,unsigned long i){
    if(!strcmp(s,"objectAtIndex:")) return ((struct dict*)v)->key[i];
    struct dict *d=cur==buf?buf+1:buf;*d=(struct dict){0};return d;
}
static id lookup(id v,SEL s,id key){
    struct dict *d=v;
    for(size_t i=0;i<d->n;i++)if(d->key[i]==key)return d->lengths+i;
    return NULL;
}
static id slice(id v,SEL s,rw_nsrange_t r){assert(!r.location);capped=r.length;return &capped;}
static void insert(id v,SEL s,id arr,id key){
    struct dict *d=v;d->key[d->n]=key;d->lengths[d->n++]=*(size_t*)arr;
}
static bool rw_poster_nsstr_cstr(id v,char *out,size_t len){
    if(!v||strlen(v)>=len)return false;
    strcpy(out,v);return true;
}
static bool rw_poster_ext_has_bundle_url(id key){
    queries++;assert(rw_poster_is_safe_gallery_extension(key));
    return strcmp(key,"com.apple.EmojiPoster.EmojiPosterExtension")!=0;
}
static void setter(id x,SEL s,id d){sets++;cur=d;}
static void fetch(id x,SEL s,id callback){fetches++;assert(callback==&callbacks);(*(int*)callback)++;}
static IMP g_orig_basic_fetch_layout=fetch,g_orig_basic_set_desc=setter;
#include "poster.inc"
int main(void){
    char *a="com.apple.GradientPoster.GradientPosterExtension",*b="com.apple.PhotosUIPrivate.PhotosPosterProvider";
    char *c="com.apple.EmojiPoster.EmojiPosterExtension";
    for(int u=0;u<2;u++){
        assert(rw_poster_should_keep_gallery_ext(a,u)==u);
        assert(rw_poster_should_keep_gallery_ext(b,u)==u);
        assert(!rw_poster_should_keep_gallery_ext(NULL,u));
        assert(!rw_poster_should_keep_gallery_ext("com.apple.AegirPoster",u));
    }
    first=(struct dict){5,{a,b,c,"not.allowed",NULL},{12,0,2,1,1}};cur=&first;
    rw_pbf_basic_fetch_layout(&first,"fetch",&callbacks);
    assert(cur->n==1 && cur->key[0]==a && cur->lengths[0]==4 && queries==3 && sets==1);
    for(int i=0;i<256;i++)rw_pbf_basic_fetch_layout(&first,"fetch",&callbacks);
    assert(sets==1 && queries==259 && fetches==257 && callbacks==257);
    g_is_posterboard=false;rw_pbf_basic_fetch_layout(&first,"fetch",&callbacks);
    assert(sets==1 && queries==259 && fetches==258 && callbacks==258);
    IMP old=NULL;
    typeof(*(Method)0) method={"wrong",fetch};
    assert(!rw_install_basic(&method,"v24@0:8@?16",setter,&old) && !old);
    method.types="v24@0:8@?16";assert(rw_install_basic(&method,method.types,setter,&old));
    assert(old==fetch && method.imp==setter && rw_install_basic(&method,method.types,setter,&old) && old==fetch);
    assert(!rw_install_basic(NULL,method.types,setter,&old));
    puts("PASS Poster LS short-circuit / nil URL / cap / 256 repeated filters / 1 setter / 258 callbacks / ABI mismatch and retry");
}
