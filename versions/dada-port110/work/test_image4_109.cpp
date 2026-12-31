#include <cassert>
#include <cstring>
#include <cstdint>
#include <cstdio>
#include <map>
#include <vector>
#include <string>
static int gIODTPlane=2;
static bool failmem;
struct OSData {
    std::vector<unsigned char> val;
    static OSData *withBytes(const void *p,size_t len){
        if(failmem)return nullptr;
        auto b=(const unsigned char *)p;
        return new OSData{{b,b+len}};
    }
    void release(){delete this;}
};
struct IORegistryEntry;
static IORegistryEntry *root,*child;
struct IORegistryEntry {
    int refs=1;
    std::string name;
    std::map<std::string,OSData> props;
    static IORegistryEntry *fromPath(const char *s,int plane){
        assert(plane==gIODTPlane);
        assert(!strcmp(s,"/chosen")||!strcmp(s,"/chosen/manifest-properties"));
        auto p=!strcmp(s,"/chosen")?root:child;
        if(p)p->refs++;
        return p;
    }
    bool init(){return true;}
    void setName(const char *s,int plane=0){name=s;}
    OSData *getProperty(const char *key){return props.count(key)?&props.at(key):nullptr;}
    void setProperty(const char *key,OSData *v){assert(!props.count(key));props[key]=*v;}
    void attachToParent(IORegistryEntry *p,int plane){
        assert(p==root && !child && plane==gIODTPlane);
        child=this;refs++;
    }
    void release(){assert(refs);if(!--refs)delete this;}
};
#define OSSafeReleaseNULL(x) do{if(x)(x)->release();(x)=nullptr;}while(0)
#include "image4_v109.inc"
int main(){
    publishImage4Properties();assert(!child);
    const char *keys[]={"crypto-hash-method","chip-epoch","security-domain","mix-n-match-prevention-status"};
    for(int mask=0;mask<32;mask++){
        root=new IORegistryEntry;
        for(int j=0;j<4;j++)if(mask&(1<<j))root->props[keys[j]].val={7,9};
        if(mask&16){child=new IORegistryEntry;child->name="original";}
        auto previous=child;
        publishImage4Properties();publishImage4Properties();
        assert(root->refs==1 && child && child->refs==1 && root->props.size()==4);
        if(previous)assert(child==previous && child->name=="original" && child->props.empty());
        else assert(child->name=="manifest-properties" && child->props.size()==1 &&
                    child->props["name"].val.size()==20 && !memcmp(child->props["name"].val.data(),"manifest-properties",20));
        for(int j=0;j<4;j++){
            auto &v=root->props.at(keys[j]).val;
            if(mask&(1<<j))assert(v.size()==2 && v[0]==7 && v[1]==9);
            else if(!j)assert(v.size()==9 && !memcmp(v.data(),"sha2-384",9));
            else assert(v.size()==4 && !memcmp(v.data(),"\1\0\0\0",4));
        }
        OSSafeReleaseNULL(child);OSSafeReleaseNULL(root);
    }
    root=new IORegistryEntry;failmem=true;publishImage4Properties();
    assert(!child && root->props.empty() && root->refs==1);OSSafeReleaseNULL(root);
    puts("PASS Image4 actual publication, 32 existing-property/node layouts x2, absent chosen, OOM, type sizes/refcounts");
}
