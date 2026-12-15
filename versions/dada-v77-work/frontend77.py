from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))
import difflib,shutil
src='NativeBridgeMetalFrontend.mm'
orig=s=(v/src).read_text(encoding='utf8')
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:60],s.count(a))
 s=s.replace(a,b)
shutil.copy2(v/'DAG75.hpp',w/'DAG75.hpp')
sub('#include "DAG75.hpp"','#include "Specialize77.hpp"')
sub('- (dispatch_data_t)newConstantScriptForFunction:(id)function name:(NSString *)name\n   specializedName:(NSString *)specialized errorMessage:(NSString **)message;', '- (void *)serializedConstantDataForFunction:(id)function dataSize:(NSUInteger *)size errorMessage:(NSString **)message;')
sub(' NSString *alias=[source isEqualToString:fn.name]?nil:fn.name;\n if(!in.constants.size() && !alias)return nil;', ''' if(!in.constants.size() && [source isEqualToString:fn.name])return nil;
 if(!source.length || !fn.name.length || !source.UTF8String || !fn.name.UTF8String ||
    strlen(source.UTF8String)!=[source lengthOfBytesUsingEncoding:NSUTF8StringEncoding] ||
    strlen(fn.name.UTF8String)!=[fn.name lengthOfBytesUsingEncoding:NSUTF8StringEncoding]) {
  *why=@"invalid DAG function name";return nil;
 }''')
sub('newConstantScriptForFunction:name:specializedName:errorMessage:),"@48@0:8@16@24@32^@40"', 'serializedConstantDataForFunction:dataSize:errorMessage:),"^v40@0:8@16^Q24^@32"')
sub('static NSData *dagConstantScript(', 'static NSData *specializeBeforeStitching(')
a=s.index(' dispatch_data_t script=[values newConstantScriptForFunction:')
b=s.index('\n}',a)
s=s[:a]+''' NSUInteger n=0;
 void *bytes=[values serializedConstantDataForFunction:view dataSize:&n errorMessage:&message];
 if(!bytes){*why=message?:@"Metal constant serialization failed";return nil;}
 std::vector<uint8_t> req;
 bool ok=n<=UINT32_MAX && spec77::packed((const uint8_t*)bytes,n,in,constantBytes) &&
         spec77::request(req,in,source.UTF8String,fn.name.UTF8String,(const uint8_t*)bytes,n);
 free(bytes);
 if(!ok){*why=@"invalid constant values or function bitcode";return nil;}
 NSString *warnings=nil,*failure=nil;
 NSData *result=codeGenRequest(15,req,&warnings,&failure);
 if(!result||!spec77::bitcode((const uint8_t*)result.bytes,result.length)){
  *why=failure?:@"Metal specialization returned no bitcode";return nil;
 }
 return result;'''+s[b:]
sub(' NSMutableArray<NSData *> *scripts=[NSMutableArray array];',' unsigned long specializedCount=0;')
a=s.index('  NSData *script=dagConstantScript(')
b=s.index(' NSString *warnings=nil,*failure=nil;',a)
s=s[:a]+'''  NSData *specialized=specializeBeforeStitching(fn,in,&why);
  if(why)return refuse(why);
  if(specialized)++specializedCount;
  if(!dag75::append(request,0x62697463,specialized?(const uint8_t*)specialized.bytes:in.code,
                    specialized?specialized.length:in.size))return refuse(@"invalid DAG bitcode size");
 }
 // The ascr field expects a stitching graph (AIRS), never an AIRC constant script.
 word(0x6e756d73);word(0);
 word(0x7074666d);word(0);word(0x61726964);word(0);
 if(specializedCount) {
  static std::atomic<unsigned> reports{0};
  if(reports.fetch_add(1)<4)NBLOG(@"v77 DAG functions=%lu specialized=%lu",(unsigned long)functions.count,specializedCount);
 }
'''+s[b:]
sub('v75 functions=%lu scripts=%lu','v77 functions=%lu specialized=%lu')
sub('(unsigned long)scripts.count','specializedCount')
sub('v75 DAG input:', 'v77 DAG input:')
sub(' NSString *cachedName=shaderCacheName(compilerUuid,type,request);',''' if(type==15 && memcmp(compilerUuid,spec77::compiler,16)){
  *failure=@"Metal specialization layout has not been verified for this compiler";return nil;
 }
 NSString *cachedName=shaderCacheName(compilerUuid,type,request);''')
sub(' if(shaderCacheRead(cached,cachedName,&kept,&keptWarnings)) {',''' if(shaderCacheRead(cached,cachedName,&kept,&keptWarnings) &&
    (type!=15||spec77::bitcode((const uint8_t*)kept.bytes,kept.length))) {''')
sub('   uint32_t header=0,warning=0;', '''   if(type==15) {
    size_t off=0,n=0;
    if(status || !spec77::reply((const uint8_t*)reply,length,off,n)) {
     message=why&&*why?@(why):[NSString stringWithFormat:@"Metal specialization reply rejected (status %d)",status];
     return;
    }
    metallib=[NSData dataWithBytes:(const uint8_t*)reply+off length:n];return;
   }
   uint32_t header=0,warning=0;''')
sub(' if(!called)message=@"the Metal compiler did not answer";',' if(!called)message=@"the Metal compiler did not answer";')
sub('if(header.magic!=kNBShaderCacheMagic || !header.metallibBytes || sizeof header+header.warningBytes+header.metallibBytes!=file.length)return false;', '''if(header.magic!=kNBShaderCacheMagic || !header.metallibBytes ||
    header.warningBytes>file.length-sizeof header ||
    header.metallibBytes!=file.length-sizeof header-header.warningBytes ||
    file.length-sizeof header>UINT32_MAX)return false;''')
sub(' if(!service){*failure=', ' if(request.size()>UINT32_MAX){*failure=@"Metal request too large";return nil;}\n if(!service){*failure=')
(w/src).write_text(s,encoding='utf8')
(w/'frontend.diff').write_text(''.join(difflib.unified_diff(orig.splitlines(True),s.splitlines(True),'a/'+src,'b/'+src)),encoding='utf8')
s=(v/'link.ps1').read_text(encoding='utf8').replace('v76-metal','v77-metal').replace('V76_OK','V77_OK')
(w/'link.ps1').write_text(s,encoding='utf8')
