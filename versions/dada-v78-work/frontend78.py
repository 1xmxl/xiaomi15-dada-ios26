from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v78-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'

import difflib,shutil
for name in ['DAG75.hpp','Specialize77.hpp','testSpec77.cpp','runtime-id.txt']:
 shutil.copyfile(b77/name,w/name)
name='NativeBridgeMetalFrontend.mm'
s=orig=(b77/name).read_text(encoding='utf8')
def sub(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
sub('#include "Specialize77.hpp"','#include "Specialize77.hpp"\n#include "LibraryIndex78.hpp"')
sub('@interface NBLibrary : NBObject\n','''@interface NBLibrary : NBObject {
 @public
 metal78::LibraryIndex _stitchIndex;
}
''')
sub(''' // The function array keeps all library storage alive for this request.
 // Keep independent cursors. Repeated functions may have different values.
 std::unordered_map<const uint8_t *,dag75::Directory> dirs;''',''' // Only the metadata directory is shared. Each function's actual
 // specialization, source and exported name remain request-specific.''')
sub('''  const uint8_t *file=fn.library.bytes;
  if(!file || !dirs[file].lookup(file,fn.library.length,source.UTF8String,in)) {''','''  NBLibrary *library=fn.library;
  if(!library || !library->_stitchIndex.lookup(library.bytes,library.length,source.UTF8String,in)) {''')
sub(''' for(int i=0;i<CC_SHA256_DIGEST_LENGTH;i++)snprintf(name+2*i,3,"%02x",key[i]);
 strlcat(name,".reply",sizeof name);''',''' metal78::writeHex(name,key,sizeof key);
 memcpy(name+2*sizeof key,".reply",sizeof(".reply"));''')
sub('''  for(uint64_t i=0;i<c.length;i++){snprintf(head,sizeof head,"%02x",((const uint8_t *)c.bytes)[i]);text+=head;}''','''  const size_t at=text.size();
  text.resize(at+2*c.length);
  metal78::writeHex(text.data()+at,(const uint8_t *)c.bytes,c.length);''')
sub(''' std::vector<NmbConstant> constants;
 for(unsigned group=0;''',''' std::vector<NmbConstant> constants;
 constants.reserve(indexed.count+named.count);
 for(unsigned group=0;''')
sub('''    if(status || !spec77::reply((const uint8_t*)reply,length,off,n)) {''','''    if(status || !metal78::replyLayout((const uint8_t*)reply,length) ||
       !spec77::reply((const uint8_t*)reply,length,off,n)) {''')
sub(''' if(!path || !metallib.length)return;
 NSData *warned=[warnings dataUsingEncoding:NSUTF8StringEncoding];''',''' if(!path || !metallib.length || metallib.length>UINT32_MAX)return;
 NSData *warned=[warnings dataUsingEncoding:NSUTF8StringEncoding];
 if(warned.length>UINT32_MAX-metallib.length)return;''')
sub(''' word(0x64616720 /* 'dag ' */);request.insert(request.end(),text,text+strlen(text)+1);''',''' const size_t textBytes=strlen(text)+1;
 if(textBytes>UINT32_MAX-36 || functions.count>(UINT32_MAX-36-textBytes)/9) {
  if(error)*error=nbError(@"Metal DAG too large");return nil;
 }
 word(0x64616720 /* 'dag ' */);request.insert(request.end(),text,text+textBytes);''')
sub(''' word(0x6e756d73);word(0);''',''' if(request.size()>UINT32_MAX-24u)return refuse(@"Metal stitching data exceeds request limit");
 word(0x6e756d73);word(0);''')
sub('v77 DAG functions=%lu specialized=%lu','v78 DAG functions=%lu specialized=%lu')
(w/name).write_text(s,encoding='utf8',newline='\n')
(w/'frontend78.diff').write_text(''.join(difflib.unified_diff(orig.splitlines(True),s.splitlines(True),'a/'+name,'b/'+name)),encoding='utf8',newline='\n')
link=(b77/'link77.ps1').read_text().replace('$v76Work = $PSScriptRoot',"$v76Work = 'F:/dada-v77-work'").replace('v77-metal','v78-metal').replace('V77_OK','V78_OK')
link=link.replace('\'-o\',\'BatchMode=yes\'',"'‑o','UpdateHostKeys=no','-o','BatchMode=yes'".replace('‑','-'))
(w/'link78.ps1').write_text(link,encoding='utf8')
