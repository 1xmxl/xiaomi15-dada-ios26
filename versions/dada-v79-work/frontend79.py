from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v79-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v79-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

import shutil,difflib
for k in ['Specialize77.hpp','LibraryIndex78.hpp','DAG75.hpp','runtime-id.txt','testSpec77.cpp','lookup78.cpp','checkReply78.cpp']:
 shutil.copy(b78/k,w)
s=orig=(b78/'NativeBridgeMetalFrontend.mm').read_text()
s=s.replace('#include "LibraryIndex78.hpp"','#include "LibraryIndex78.hpp"\n#include "Stitch79.hpp"')
s=s.replace('if(status || !reply || length<16 || (uint64_t)header+warning>length) {','''size_t offset=0,notes=0;
   if(status || !stitch79::payload((const uint8_t*)reply,length,offset,notes)) {''')
s=s.replace('''   uint32_t header=0,warning=0;
   if(reply && length>=16){memcpy(&header,(const uint8_t *)reply+8,4);memcpy(&warning,(const uint8_t *)reply+12,4);}
''','')
s=s.replace('if(warning)warned=[[NSString alloc] initWithBytes:(const uint8_t *)reply+header length:warning','if(notes)warned=[[NSString alloc] initWithBytes:(const uint8_t *)reply+offset-notes length:notes').replace('reply+header+warning length:length-header-warning','reply+offset length:length-offset')
s=s.replace('if(!called)message=@"the Metal compiler did not answer";','if(!called || (!message && !metallib.length))message=@"the Metal compiler did not return a payload";')
s=s.replace('if(shaderCacheRead(cached,cachedName,&kept,&keptWarnings) &&','if(shaderCacheRead(cached,cachedName,&kept,&keptWarnings) && kept.length &&')
i=s.index(' auto word=',s.index('- (id<MTLLibrary>)newLibraryWithDAG:',s.index('@implementation NBDeviceMethods')))
j=s.index(' auto refuse=',i)
s=s[:i]+''' unsigned long specializedCount=0,ordinal=0;
 static std::atomic<unsigned> started{0};
 const bool trace=functions.count>=8 && started.fetch_add(1,std::memory_order_relaxed)<4;
 if(trace)NBLOG(@"v79 DAG begin functions=%lu",(unsigned long)functions.count);
'''+s[j:]
s=s.replace('noteProblem([NSString stringWithFormat:@"v77 DAG input: %@",reason]);','''if(trace)NBLOG(@"v79 DAG input failed at %lu (%lu specialized): %@",ordinal,specializedCount,reason);
  noteProblem([NSString stringWithFormat:@"v79 DAG input %lu: %@",ordinal,reason]);''')
i=s.index(' for(id function in functions) {',i)
j=s.index(' if(specializedCount) {',i)
s=s[:i]+''' {
  // Keep raw pieces alive until the final ordered copy. Bound autoreleased
  // compiler responses and script temporaries to one function at a time.
  NSString *stableText=[dag copy];
  const char *text=stableText.UTF8String;
  stitch79::Batch batch;
  if(!text || strlen(text)!=[stableText lengthOfBytesUsingEncoding:NSUTF8StringEncoding] ||
     !batch.begin(text,strlen(text)+1,functions.count))return refuse(@"invalid or oversized Metal DAG");
  __attribute__((objc_precise_lifetime)) NSMutableArray *owners=[NSMutableArray array];
  [owners addObject:stableText];
  NSString *reason=nil;
  for(id function in functions) {
   ++ordinal;
   @autoreleasepool {
    if(![function isKindOfClass:[NBFunction class]]){reason=@"foreign function";break;}
    NBFunction *fn=(NBFunction *)function;
    dag75::Input in;
    NSString *source=fn.sourceName?:fn.name;
    NBLibrary *library=fn.library;
    NSData *owned=nil;
    if(!library || !library->_stitchIndex.lookup(library.bytes,library.length,source.UTF8String,in)) {
     if(fn.constantValues || ![source isEqualToString:fn.name]) {
      reason=[NSString stringWithFormat:@"cannot read metadata for %@",source];break;
     }
     owned=functionBitcode(fn);
     if(!owned.length){reason=[NSString stringWithFormat:@"bitcode unavailable for %@",source];break;}
    } else {
     NSString *why=nil;
     owned=specializeBeforeStitching(fn,in,&why);
     if(why){reason=why;break;}
     if(owned)++specializedCount;
    }
    if(!batch.add(owned?(const uint8_t*)owned.bytes:in.code,owned?owned.length:in.size)){
     reason=@"invalid DAG bitcode size";break;
    }
    if(owned)[owners addObject:owned];else [owners addObject:library];
   }
  }
  if(reason)return refuse(reason);
  if(!batch.finish(request))return refuse(@"incomplete Metal stitching payload");
 }
'''+s[j:]
s=s.replace(''' gStitchMade++;
 dispatch_data_t data=dispatch_data_create(metallib.bytes,metallib.length,nullptr,^{(void)metallib;});
 return [(id<MTLDevice>)self newLibraryWithData:data error:error];''',''' if(trace)NBLOG(@"v79 DAG compiled bytes=%lu",(unsigned long)metallib.length);
 dispatch_data_t data=dispatch_data_create(metallib.bytes,metallib.length,nullptr,^{(void)metallib;});
 if(!data)return refuse(@"stitched metallib allocation failed");
 id<MTLLibrary> library=[(id<MTLDevice>)self newLibraryWithData:data error:error];
 if(library)++gStitchMade;else ++gStitchFailed;
 if(trace)NBLOG(@"v79 DAG library accepted=%d",library!=nil);
 return library;''')
assert 'v79 DAG library accepted=' in s and 'stitch79::payload' in s
(w/'NativeBridgeMetalFrontend.mm').write_text(s)
(w/'frontend79.diff').write_text(''.join(difflib.unified_diff(orig.splitlines(True),s.splitlines(True),'a/NativeBridgeMetalFrontend.mm','b/NativeBridgeMetalFrontend.mm')))
(w/'link79.ps1').write_text((b78/'link78.ps1').read_text().replace('v78-metal','v79-metal').replace('V78_OK','V79_OK').replace('python "$bridgeRebuild','python.exe -B "$bridgeRebuild').replace('cd \'$remoteWork\'; ref=',"cd '$remoteWork'; export TMPDIR=/mnt/ios26-build/tmp; ref="))
