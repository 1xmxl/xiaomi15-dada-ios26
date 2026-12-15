from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

import difflib,shutil
src='NativeBridgeMetalFrontend.mm'
runpy.run_path(str(w/'frontend77.py'))
s=(w/src).read_text()
def patch(path,new):
 orig=(v/path).read_text()
 (w/path).write_text(new,encoding='utf8',newline='\n')
 (w/('frontend.diff' if path==src else path+'.diff')).write_text(''.join(difflib.unified_diff(orig.splitlines(True),new.splitlines(True),'a/'+path,'b/'+path)),encoding='utf8')
s=s.replace(' unsigned long specializedCount=0;',r''' // The function array keeps all library storage alive for this request.
 // Keep independent cursors. Repeated functions may have different values.
 std::unordered_map<const uint8_t *,dag75::Directory> dirs;
 unsigned long specializedCount=0;''')
old='if(!dag75::find(fn.library.bytes,fn.library.length,source.UTF8String,in))'
assert s.count(old)==1
s=s.replace(old,'''const uint8_t *file=fn.library.bytes;
  if(!file || !dirs[file].lookup(file,fn.library.length,source.UTF8String,in))''')
patch(src,s)
s=(v/'DAG75.hpp').read_text().replace('#include <vector>','#include <vector>\n#include <string_view>\n#include <unordered_map>')
a=s.index('inline bool find(')
b=s.index('inline void word(',a)
s=s[:a]+r'''// Request-local lazy index. Each visited list entry is decoded once.
// Views refer to bytes held by the caller for the complete request.
class Directory {
 struct Row { uint64_t meta,code,size; const uint8_t *hash; };
 const uint8_t *file=nullptr;
 size_t n=0,at=0;
 uint64_t pub=0,pn=0,code=0,cn=0;
 uint32_t left=0;
 std::unordered_map<std::string_view,Row> rows;
 bool open(const uint8_t *p,size_t size) {
  if(!p||size<88||memcmp(p,"MTLB",4))return false;
  const uint64_t list=get<uint64_t>(p+24);
  pub=get<uint64_t>(p+40);pn=get<uint64_t>(p+48);
  code=get<uint64_t>(p+72);cn=get<uint64_t>(p+80);
  if(list>size-4||pub>size||pn>size-pub||code>size||cn>size-code)return false;
  left=get<uint32_t>(p+list);at=list+4;file=p;n=size;
  return true;
 }
 bool step(std::string_view &name,Row &r) {
  if(n-at<4)return false;
  const size_t size=get<uint32_t>(file+at);
  if(size<8||size>n-at)return false;
  const size_t end=at+size;
  for(size_t t=at+4;end-t>=4;) {
   const auto *tag=file+t;
   if(!memcmp(tag,"ENDT",4)){at=end;--left;return true;}
   if(end-t<6)return false;
   const size_t m=get<uint16_t>(tag+4);t+=6;
   if(m>end-t)return false;
   const auto *v=file+t;
   if(!memcmp(tag,"NAME",4))name=m>1 && !v[m-1] ? std::string_view((const char*)v,m-1) : std::string_view();
   else if(!memcmp(tag,"OFFT",4)&&m==24){r.meta=get<uint64_t>(v);r.code=get<uint64_t>(v+16);}
   else if(!memcmp(tag,"MDSZ",4)&&m==8)r.size=get<uint64_t>(v);
   else if(!memcmp(tag,"HASH",4)&&m==32)r.hash=v;
   t+=m;
  }
  return false;
 }
 bool decode(const Row &r,Input &out) const {
  if(r.code>cn||!r.size||r.size>cn-r.code||r.size>UINT32_MAX||r.meta>pn)return false;
  Input tmp;tmp.code=file+code+r.code;tmp.size=(uint32_t)r.size;tmp.hash=r.hash;
  if(pn&&!metadata(file+pub+r.meta,pn-r.meta,tmp))return false;
  out=std::move(tmp);return true;
 }
public:
 size_t indexed() const{return rows.size();}
 bool lookup(const uint8_t *p,size_t size,const char *want,Input &out) {
  if(!want||!*want)return false;
  if(!file&&!open(p,size))return false;
  if(file!=p||n!=size)return false;
  const std::string_view key(want);
  const auto it=rows.find(key);
  if(it!=rows.end())return decode(it->second,out);
  while(left) {
   Row r{UINT64_MAX,UINT64_MAX,0,nullptr};std::string_view name;
   if(!step(name,r)){left=0;return false;}
   if(name.empty())continue;
   const auto pos=rows.emplace(name,r);
   if(name==key)return decode(pos.first->second,out);
  }
  return false;
 }
};
inline bool find(const uint8_t *p,size_t size,const char *name,Input &out) {
 Directory d;return d.lookup(p,size,name,out);
}
'''+s[b:]
patch('DAG75.hpp',s)
runpy.run_path(str(w/'make_spec_test.py'))
t=(w/'testSpec77.cpp').read_text().replace('  unsigned nmeta','  Directory dir;\n  unsigned nmeta').replace('!dag75::find(data,b.size(),name.c_str(),x)','!dir.lookup(data,b.size(),name.c_str(),x)')
t=t.replace('  script+=nmeta;',r'''  assert(dir.indexed()==n);
  for(const auto &name:symbols) {
   Input got;assert(dir.lookup(data,b.size(),name.c_str(),got));
   assert(!dir.lookup(data,b.size()-1,name.c_str(),got));
  }
  Input absent;assert(!dir.lookup(data,b.size(),"",absent));assert(!dir.lookup(data,b.size(),"___missing___",absent));
  assert(dir.indexed()==n);
  script+=nmeta;''')
(w/'testSpec77.cpp').write_text(t)
