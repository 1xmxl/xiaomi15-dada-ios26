from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

s=(p/'dagtest.cpp').read_text().replace('#include "DAG75.hpp"','#include "Specialize77.hpp"')
s=s.replace('   nmeta+=',r'''
   assert(spec77::bitcode(x.code,x.size));
   if(found) {
    vector<uint8_t> values;word(values,found);
    for(const auto &c:x.constants){
     auto z=constantBytes(c.type);assert(z<=16);
     values.push_back(c.index&255);values.push_back(c.index>>8);
     values.push_back(c.type);values.resize(values.size()+z,0);
    }
    auto good=[&]{return spec77::packed(values.data(),values.size(),x,constantBytes);};
    assert(good());auto copy=values;values[6]=255;assert(!good());values=copy;
    values.pop_back();assert(!good());values=copy;
    values.push_back(0);assert(!good());values=copy;
    values[0]=255;values[1]=255;assert(!good());values=copy;
    vector<uint8_t> msg;
    for(auto &alias: {name,name+"_spec"}){
     assert(spec77::request(msg,x,name.c_str(),alias.c_str(),values.data(),values.size()));
     auto field=[&](size_t i){return get<uint32_t>(msg.data()+i);};
     assert(!strcmp((char*)&msg[field(0x58)],name.c_str()));
     assert(!field(0xa0)&&field(12)==values.size()&&!memcmp(&msg[field(8)],values.data(),values.size()));
     assert(field(0x64)==x.size&&!memcmp(&msg[field(0x60)],x.code,x.size)&&!(field(0x60)&15));
     assert(!memcmp(&msg[0x70],x.hash,32));
     if(name!=alias)assert(field(0xac)==alias.size()+1&&!strcmp((char*)&msg[field(0xa8)],alias.c_str()));
     else assert(!field(0xa8)&&!field(0xac));
    }
    vector<uint8_t> reply(104);reply.insert(reply.end(),x.code,x.code+x.size);reply[0]=3;
    spec77::set(reply,8,104);spec77::set(reply,40,104);spec77::set(reply,44,x.size);
    size_t a=0,b=0;assert(spec77::reply(reply.data(),reply.size(),a,b)&&a==104&&b==x.size);
    assert(!spec77::reply(reply.data(),reply.size()-1,a,b));
    memcpy(&reply[104],"AIRC",4);assert(!spec77::reply(reply.data(),reply.size(),a,b));
    spec77::set(reply,40,0xffffffff);assert(!spec77::reply(reply.data(),reply.size(),a,b));
   }
   nmeta+=''')
s=s.replace('Input q;metadata(b.data(),b.size(),q);','''Input q;metadata(b.data(),b.size(),q);
  size_t x=0,y=0;b.resize(rng()%384,0);if(b.size()>=104){b[0]=3;spec77::set(b,8,104);spec77::set(b,40,rng()%400);spec77::set(b,44,rng()%400);}
  spec77::reply(b.data(),b.size(),x,y);spec77::packed(b.data(),b.size(),q,constantBytes);''')
(w/'testSpec77.cpp').write_text(s)
