from mod82 import *
d=(w/'MiniFramebufferDCS.inc').read_text()
b=(w/'MiniAppleARMBacklight.cpp').read_text()
s='#include <stdint.h>\n#include <assert.h>\n#include <stdio.h>\n'
s+='\n'.join(x for x in (b+'\n'+d).splitlines() if x.startswith(('#define kBLValue','#define kBLMilliNits','#define DCS_PANEL')))+'\n'
for f in ['dbv_to_millinits','millinits_to_dbv']:
 i=b.index('static uint64_t\n'+f+'(');s+=b[i:b.index('\n}',i)+2]+'\n'
i=d.index('value = value < DCS_PANEL_MIN');s+='static uint32_t word(uint32_t value){uint32_t words[2];\n'+d[i:d.index('dcs_snap(&b);',i)]+'''
assert(words[0]==0xc0390003u);
return words[1];}
int main(void) {
 uint32_t prev=0;
 for(uint32_t v=0;v<=8191;v++){
 uint32_t u=v<25?25:v>2731?2731:v;
 uint32_t m=dbv_to_millinits(v); assert(m>=prev && m>=5000 && m<=400000);prev=m;
 assert(millinits_to_dbv(m)==u);
 uint32_t b=word(v);assert((b&255)==0x51 && ((b>>8)&255)==(u>>8) && ((b>>16)&255)==(u&255));}
 assert(word(UINT32_MAX)==word(2731));
 puts("PASS O3 8192 clamp/roundtrip/packet cases + overflow bound");
}'''
(w/'blcheck.c').write_text(s)
sp.run(['clang','-O2','-Wall','-Werror','-fsanitize=address,undefined',w/'blcheck.c','-o',w/'blcheck'],check=True)
sp.run([w/'blcheck'],check=True)
