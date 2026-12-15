from pathlib import Path
import subprocess,shutil,hashlib
w=Path(__file__).resolve().parent
base=w.parent/'dada-v79'
libs=sorted((w.parent/'dada-v78/libs').glob('*.metallib'))
assert len(libs)==8
def read(p):return (base/p).read_text()
for name in ('DAG75.hpp','Stitch79.hpp','Specialize77.hpp','LibraryIndex78.hpp','replies.bin','checkReply78.cpp','testSpec77.cpp','batch79.cpp'):
 shutil.copy2(base/name,w/name)
(w/'chain80-inputs.txt').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n' for p in libs+list(w.glob('*.hpp'))+[w/'replies.bin']))
t=read('testSpec77.cpp')
prefix=r'''
#include "Stitch79.hpp"
#include "LibraryIndex78.hpp"
#include <memory>
struct Pipeline {
 using Buffer=vector<uint8_t>;
 vector<Buffer> messages;
 vector<unique_ptr<Buffer>> held;
 uint64_t count=0,groups=0,bytes=0,negative=0;
 Pipeline(){
  FILE*f=fopen("replies.bin","rb");assert(f);uint32_t h[4];
  while(fread(h,sizeof h,1,f)==1){
   messages.emplace_back(h[0]);auto &m=messages.back();assert(fread(m.data(),m.size(),1,f)==1);
  }
  assert(feof(f)&&messages.size()==504);fclose(f);
 }
 void flush(){
  if(!held.size())return;
  const char graph[]="graph";stitch79::Batch batch;Buffer out;
  assert(batch.begin(graph,sizeof graph,held.size()));size_t n=0;
  for(const auto &x:held){assert(batch.add(x->data(),x->size()));n+=x->size();}
  assert(batch.finish(out));assert(out.size()==36+sizeof graph+8*held.size()+n);
  assert(get<uint32_t>(out.data())==0x64616720&&!memcmp(out.data()+4,graph,sizeof graph));
  size_t pos=4+sizeof graph;auto next=[&](){assert(pos+4<=out.size());pos+=4;return get<uint32_t>(&out[pos-4]);};
  assert(next()==0x6e756d66&&next()==held.size());
  for(const auto &x:held){
   assert(next()==0x62697463&&next()==x->size());assert(!memcmp(&out[pos],x->data(),x->size()));pos+=x->size();
  }
  for(auto tag:{0x6e756d73u,0x7074666du,0x61726964u}){assert(next()==tag&&next()==0);}
  assert(pos==out.size());++groups;bytes+=n;held.clear();
 }
 void reply(const vector<uint8_t>& msg){
  assert(msg.size()>=272&&get<uint32_t>(msg.data()+12));
  Buffer response=messages[count%messages.size()];size_t off=0,len=0;
  auto accept=[&](size_t size){return metal78::replyLayout(response.data(),size)&&spec77::reply(response.data(),size,off,len);};
  assert(accept(response.size()));size_t origin=off;
  for(size_t pos:vector<size_t>{0,8,12,40,44,48,52,origin}){
   response[pos]^=1;assert(!accept(response.size()));response[pos]^=1;++negative;
  }
  assert(!accept(response.size()-1));++negative;assert(accept(response.size()));
  held.emplace_back(new Buffer(response.begin()+off,response.begin()+off+len));
  // Mirrors copying the bitcode before the reply is released by the service.
  fill(response.begin(),response.end(),0xa5);
  ++count;if(held.size()==28)flush();
 }
};
'''
t=t.replace('int main(int argc,char **argv){',prefix+'\nint main(int argc,char **argv){ Pipeline chain;')
t=t.replace('     auto field=', '     chain.reply(msg);\n     auto field=')
t=t[:t.rindex('}')] + r'''
 chain.flush();assert(chain.count==4008&&chain.groups==144);
 cout<<"real function request count="<<chain.count<<" synthetic reply set="<<chain.messages.size()<<" negative="<<chain.negative<<" groups="<<chain.groups<<" copied payload bytes="<<chain.bytes<<" OK"<<endl;
}
'''
(w/'chain80.cpp').write_text(t)
for test in ('chain80','checkReply78','batch79'):
 subprocess.run(['g++','-std=c++20','-O2','-no-pie','-fsanitize=address,undefined','-fno-sanitize-recover=all',test+'.cpp','-o',test],check=True)
 subprocess.run(['./'+test]+([] if test=='checkReply78' else list(map(str,libs))),check=True)
