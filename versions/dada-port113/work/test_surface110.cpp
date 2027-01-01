#include <cstdint>
#include <cassert>
#include <cstring>
#include <cstdio>
#include <algorithm>
#include "surface110.h"
using IOReturn=int;
using user_addr_t=uintptr_t;
enum { kIOReturnSuccess, kIOReturnBadArgument, kIOReturnNotFound, kIOReturnNoSpace, kIOReturnNoMemory };
#define OSDynamicCast(T,p) dynamic_cast<T*>(p)
#define OSSafeReleaseNULL(p) do {if(p)(p)->release();(p)=nullptr;}while(0)
#define copyout(a,b,c) ((void)0)
static int locked,gSurfaceLock;
static void IOLockLock(int){assert(!locked++);}
static void IOLockUnlock(int){assert(locked--==1);}
struct OSSerialize {
    static OSSerialize *binaryWithCapacity(unsigned){return new OSSerialize;}
    uint8_t bytes[16]={0xd3};
    const uint8_t *text() const {return bytes;}
    uint32_t getLength() const {return sizeof(bytes);}
    void release(){delete this;}
};
struct OSObject {
    virtual bool serialize(OSSerialize *s){s->bytes[4]=1;return true;}
    virtual void release(){}
};
struct OSString:OSObject {const char *key="test";};
struct OSDictionary:OSObject {
    OSObject *obj=nullptr;
    unsigned getCount(){return obj?1:0;}
    OSObject *getObject(const char *k){return !strcmp(k,"test")?obj:nullptr;}
    void setObject(OSString *k,OSObject *v){assert(!strcmp(k->key,"test"));obj=v;}
    void merge(OSDictionary *d){obj=d->obj;}
    void removeObject(const char *k){if(getObject(k))obj=nullptr;}
    void removeObject(OSString *k){removeObject(k->key);}
    void flushCollection(){obj=nullptr;}
    bool serialize(OSSerialize *s)override{s->bytes[4]=getCount();return true;}
};
struct OSArray:OSObject {
    OSObject value; OSString key;
    unsigned getCount(){return 2;}
    OSObject *getObject(unsigned i){return i?&key:&value;}
};
static OSArray arr,*gCoreVideoBridgedKeys;
static OSObject *unserialize(const uint8_t *p,size_t n){return n==16 && surf110_binary(p,n)?&arr:nullptr;}
struct IOMemoryDescriptor {
    uint8_t buf[40]={0};size_t cap=sizeof(buf);bool prepared=false,short_write=false;
    size_t getLength(){return cap;}int prepare(){assert(!prepared);prepared=true;return 0;}
    size_t writeBytes(unsigned o,const void *p,size_t n){assert(prepared && o+n<=cap);memcpy(buf+o,p,n);return n-short_write;}
    void complete(){assert(prepared);prepared=false;}
};
struct IOExternalMethodArguments {
    void *structureOutput; unsigned structureOutputSize;
    IOMemoryDescriptor *structureOutputDescriptor;unsigned structureOutputDescriptorSize;
};
struct minisurf_shared {uint32_t valuesSeed=1,valuesSize=0;uint8_t attachments[132]={0};};
struct MiniIOSurface {
    minisurf_shared sh;uint32_t valuesSerializedSize=0;OSDictionary dict,*values=&dict;
    minisurf_shared *shared(){return &sh;}
    void updateValuesState();void syncBulkValuesSize();
};
struct minisurf_client_ref {MiniIOSurface *surface;};
struct IOSurfaceRootUserClient {
    MiniIOSurface s;minisurf_client_ref ref{&s};
    minisurf_client_ref *findRef(unsigned sid,bool){assert(locked);return sid==1?&ref:nullptr;}
    IOReturn methodSetValue(IOExternalMethodArguments*,const uint8_t*,size_t);
    IOReturn methodRemoveValue(IOExternalMethodArguments*,const uint8_t*,size_t);
    IOReturn methodCopyValue(IOExternalMethodArguments*,const uint8_t*,size_t);
    IOReturn methodSetBulkAttachments(const uint8_t*,size_t);
    IOReturn trapRemoveBulkAttachments(void*,void*,void*,void*,void*,void*);
    IOReturn trapRemoveCoreVideoBridgedValues(void*,void*,void*,void*,void*,void*);
};
#include "surface.inc"
static uint32_t word(const uint8_t *p){uint32_t a;memcpy(&a,p,4);return a;}
int main(){
    IOSurfaceRootUserClient c;auto &sh=c.s.sh;
    uint8_t data[160]={1},out[48]={0};
    IOExternalMethodArguments a{out,48,nullptr,0};
    assert(!c.methodCopyValue(&a,data,13) && !a.structureOutputSize);
    for (unsigned count:{15,22})for (unsigned i=0;i<count;i++){
        uint8_t x[160]={0};unsigned n=count==15?0x88:0xa0;
        uint64_t size=count==15?0x70:0x84,mask=1ull<<i;
        x[kBulkAttachmentFields[i].from]=0x55;
        memcpy(x+n-24,&size,8);memcpy(x+n-16,&mask,8);x[n-8]=1;
        unsigned seed=sh.valuesSeed;
        assert(!c.methodSetBulkAttachments(x,n) && sh.valuesSize==64 && seed==sh.valuesSeed);
        a={out,48,nullptr,0};memcpy(data+8,"ABCD",4);
        assert(!c.methodCopyValue(&a,data,13) && a.structureOutputSize==28 && word(out+4)==seed);
        assert(out[12]==0xd3 && out[16]==0 && !word(out+8));
        assert(!c.trapRemoveBulkAttachments((void*)1,(void*)(uintptr_t)mask,0,0,0,0) && !sh.valuesSize);
    }
    for (int head:{8,12}){
        memset(data,0,sizeof(data));data[0]=1;if(head==12) memset(data+8,0xfa,4);
        data[head]=0xd3;a={out,48,nullptr,0};
        assert(!c.methodSetValue(&a,data,head+16) && a.structureOutputSize==4);
        assert(sh.valuesSize==28 && word(out)==sh.valuesSeed);
        uint8_t ambiguous[13]={1}; memcpy(ambiguous+8,"ABCD",4);
        assert(c.methodRemoveValue(&a,ambiguous,13)==kIOReturnBadArgument);
        assert(!locked && c.s.dict.getCount()==1);
        a={out,48,nullptr,0};
        assert(!c.methodCopyValue(&a,ambiguous,13) && out[12]==0xd3 && out[16]==1);
        memcpy(data+head,"test",5);
        a={out,48,nullptr,0};assert(!c.methodCopyValue(&a,data,head+5) && a.structureOutputSize==head+16);
        assert(out[head]==0xd3 && word(out+4)==sh.valuesSeed);
        IOMemoryDescriptor d;a={nullptr,0,&d,0};
        assert(!c.methodCopyValue(&a,data,head+5) && a.structureOutputDescriptorSize==head+16 && !d.prepared);
        assert(!memcmp(d.buf,out,head+16));d.cap=head+15;
        assert(c.methodCopyValue(&a,data,head+5)==kIOReturnNoSpace);
        d.cap=40;d.short_write=true;assert(c.methodCopyValue(&a,data,head+5)==kIOReturnNoSpace && !d.prepared);
        a={out,48,nullptr,0};sh.attachments[58]=1;c.s.syncBulkValuesSize();
        assert(!c.methodRemoveValue(&a,data,head+5) && sh.valuesSize==64);
        assert(!c.trapRemoveCoreVideoBridgedValues((void*)1,nullptr,0,0,0,0) && !sh.valuesSize);
    }
    assert(!surf110_total(UINT32_MAX,12));
    assert(!surf110_key(data,8,0,0) && !locked);
    for (unsigned n=0;n<9;n++) assert(c.methodRemoveValue(&a,data,n)==kIOReturnBadArgument);
    puts("PASS IOSurface actual selectors 9/10/11, seed+4, 12B/8B, inline+descriptor, 15+22 bulk fields, empty dict, traps and short write");
}
