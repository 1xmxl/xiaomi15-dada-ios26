from pathlib import Path
import difflib
w=Path(__file__).resolve().parent
old=w.parent/'dada-v74-work'
orig=(old/'NativeBridgeMetalFrontend.mm').read_text(encoding='utf8')
s=orig
def change(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
change('#include "NativeRenderServer.h"','#include "NativeRenderServer.h"\n#include "DAG75.hpp"')
change('@implementation NBFunctionConstant\n@end',r'''@implementation NBFunctionConstant
// The public getter is isRequired. Metal's script builder uses required.
- (BOOL)required {return self.isRequired;}
@end
// A short-lived view of the original function. Keep the compiled symbol and the
// source name distinct, and preserve CNST declaration order for the script.
@interface NBDAGFunction : NSObject
@property(nonatomic,copy) NSString *name;
@property(nonatomic,copy) NSArray<NBFunctionConstant *> *functionConstants;
@end
@implementation NBDAGFunction
@end
@interface MTLFunctionConstantValues (NBDAGScript)
- (dispatch_data_t)newConstantScriptForFunction:(id)function name:(NSString *)name
   specializedName:(NSString *)specialized errorMessage:(NSString **)message;
@end''')
anchor='// Each entry of a metallib\'s function list, in file order, as its name and TYPE (-1: none); false for a list that is not well formed.'
change(anchor,r'''// Read the same metadata as Metal for stitchable functions, including functions
// which have no runtime pipeline handle. The compiler consumes dispatch data.
static NSData *dagConstantScript(NBFunction *fn,const dag75::Input &in,NSString **why) {
 NSString *source=fn.sourceName?:fn.name;
 NSString *alias=[source isEqualToString:fn.name]?nil:fn.name;
 if(!in.constants.size() && !alias)return nil;
 MTLFunctionConstantValues *values=fn.constantValues?:[MTLFunctionConstantValues new];
 if(!methodABI(values,@selector(newConstantScriptForFunction:name:specializedName:errorMessage:),"@48@0:8@16@24@32^@40")) {
  *why=@"Metal function constant script ABI unavailable";return nil;
 }
 NSMutableArray *constants=[NSMutableArray arrayWithCapacity:in.constants.size()];
 for(const auto &c:in.constants) {
  NBFunctionConstant *v=[NBFunctionConstant new];
  v.name=[NSString stringWithUTF8String:c.name.c_str()];v.index=c.index;v.type=(MTLDataType)c.type;v.required=c.required;
  if(!v.name.length || !constantBytes(c.type)) {
   *why=[NSString stringWithFormat:@"unqualified Metal constant type %u for %@",(unsigned)c.type,source];return nil;
  }
  [constants addObject:v];
 }
 NBDAGFunction *view=[NBDAGFunction new];view.name=source;view.functionConstants=constants;
 NSString *message=nil;
 dispatch_data_t script=[values newConstantScriptForFunction:view name:source specializedName:alias errorMessage:&message];
 if(!script) {*why=message?:[NSString stringWithFormat:@"Metal constant script unavailable for %@",source];return nil;}
 const void *p=nullptr;size_t n=0;
 __attribute__((objc_precise_lifetime)) dispatch_data_t mapped=dispatch_data_create_map(script,&p,&n);
 if(!mapped || !p || !n || n>UINT32_MAX) {*why=@"invalid Metal function constant script";return nil;}
 return [NSData dataWithBytes:p length:n];
}
'''+anchor)
change(' if(NBFunction *kernel=ciKernelFunction(self,name)){if(error)*error=nil;return (id<MTLFunction>)kernel;}',
''' if(NBFunction *kernel=ciKernelFunction(self,name)){kernel.constantValues=[values copy];if(error)*error=nil;return (id<MTLFunction>)kernel;}''')
a=s.index(' word(0x6e756d66',s.index('newLibraryWithDAG:(NSString *)dag'))
b=s.index(' NSString *warnings=nil,*failure=nil;',a)
s=s[:a]+r''' word(0x6e756d66 /* 'numf' */);word((uint32_t)functions.count);
 NSMutableArray<NSData *> *scripts=[NSMutableArray array];
 auto refuse=[&](NSString *reason)->id<MTLLibrary> {
  ++gStitchFailed;
  noteProblem([NSString stringWithFormat:@"v75 DAG input: %@",reason]);
  if(error)*error=[NSError errorWithDomain:MTLLibraryErrorDomain code:MTLLibraryErrorCompileFailure
                                  userInfo:@{NSLocalizedDescriptionKey:reason}];
  return nil;
 };
 for(id function in functions) {
  if(![function isKindOfClass:[NBFunction class]])return refuse(@"foreign function");
  NBFunction *fn=(NBFunction *)function;
  dag75::Input in;
  NSString *source=fn.sourceName?:fn.name;
  if(!dag75::find(fn.library.bytes,fn.library.length,source.UTF8String,in)) {
   // Older containers without per-entry metadata still support the plain path.
   if(fn.constantValues || ![source isEqualToString:fn.name])
    return refuse([NSString stringWithFormat:@"cannot read metadata for %@",source]);
   NSData *legacy=functionBitcode(fn);
   if(!dag75::append(request,0x62697463,(const uint8_t*)legacy.bytes,legacy.length))
    return refuse([NSString stringWithFormat:@"bitcode unavailable for %@",source]);
   continue;
  }
  NSString *why=nil;
  NSData *script=dagConstantScript(fn,in,&why);
  if(why)return refuse(why);
  if(script)[scripts addObject:script];
  if(!dag75::append(request,0x62697463,in.code,in.size))return refuse(@"invalid DAG bitcode size");
 }
 word(0x6e756d73 /* 'nums' */);word((uint32_t)scripts.count);
 for(NSData *script in scripts)
  if(!dag75::append(request,0x61736372 /* 'ascr' */,(const uint8_t*)script.bytes,script.length))
   return refuse(@"invalid DAG constant script size");
 word(0x7074666d /* 'ptfm' */);word(0);word(0x61726964 /* 'arid' */);word(0);
 if(scripts.count) {
  static std::atomic<unsigned> reports{0};
  if(reports.fetch_add(1)<4)NBLOG(@"v75 DAG functions=%lu scripts=%lu",(unsigned long)functions.count,(unsigned long)scripts.count);
 }
'''+s[b:]
change('  NBLOG(@"native-metal: stitched library: %@",[failure substringToIndex:MIN(failure.length,(NSUInteger)300)]);','  NBLOG(@"native-metal: stitched library: %@ (v75 functions=%lu scripts=%lu)",[failure substringToIndex:MIN(failure.length,(NSUInteger)300)],(unsigned long)functions.count,(unsigned long)scripts.count);')
(w/'NativeBridgeMetalFrontend.mm').write_text(s,encoding='utf8',newline='\n')
(w/'metal75.diff').write_text(''.join(difflib.unified_diff(orig.splitlines(True),s.splitlines(True),'a/NativeBridgeMetalFrontend.mm','b/NativeBridgeMetalFrontend.mm')),encoding='utf8')
(w/'link.ps1').write_text((old/'link.ps1').read_text().replace('v74-metal','v75-metal').replace('V74_OK','V75_OK'))