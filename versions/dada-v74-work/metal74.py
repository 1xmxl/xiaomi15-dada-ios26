from pathlib import Path
from difflib import unified_diff
w=Path(__file__).resolve().parent
src=w/'v73'
name='NativeBridgeMetalFrontend.mm'
s=orig=(src/name).read_text(encoding='utf8')
def once(old,new):
 global s
 assert s.count(old)==1,old
 s=s.replace(old,new)
once('@interface NBDeviceMethods : NSObject\n@end','''@interface NBDeviceMethods : NSObject
- (id<MTLLibrary>)newLibraryWithDAG:(NSString *)dag functions:(NSArray<id<MTLFunction>> *)functions error:(NSError **)error;
@end''')
once(' NSString *dag=[(id<NBOriginalStitching>)self newDagStringWithGraphs:graphs];',''' NSString *dag=[(id<NBOriginalStitching>)self newDagStringWithGraphs:graphs];
 return [self newLibraryWithDAG:dag functions:functions error:error];
}
// MPSCore sends this selector directly, bypassing the descriptor method.
// The base class needs Apple's private C++ function objects. Keep NBFunction
// and its metallib alive while building the native request-14 payload here.
- (id<MTLLibrary>)newLibraryWithDAG:(NSString *)dag functions:(NSArray<id<MTLFunction>> *)functions error:(NSError **)error {
 if(![dag isKindOfClass:[NSString class]] || ![functions isKindOfClass:[NSArray class]] ||
    !functions.count || functions.count>UINT32_MAX) {
  if(error)*error=nbError(@"invalid Metal DAG or function array");
  noteProblem(@"v74 DAG invalid input");
  return nil;
 }''')
once(' const char *text=dag.UTF8String;', ''' const char *text=dag.UTF8String;
 if(!text || strlen(text)!=[dag lengthOfBytesUsingEncoding:NSUTF8StringEncoding]) {
  if(error)*error=nbError(@"invalid Metal DAG text");
  return nil;
 }''')
once('  if(!bitcode){if(error)*error=nbError([NSString stringWithFormat:@"stitched function %@ has no bitcode here",[function name]]);return nil;}','''  if(!bitcode.length || bitcode.length>UINT32_MAX) {
   NSString *why=[NSString stringWithFormat:@"v74 DAG bitcode unavailable for %@",
        [function isKindOfClass:[NBFunction class]]?[(NBFunction *)function name]:@"foreign function"];
   noteProblem(why);if(error)*error=nbError(why);return nil;
  }''')
once('  gStitchFailed++;','  gStitchFailed++;\n  if(!failure)failure=@"Metal DAG compiler returned no library";')
once('@property(nonatomic) void *wrapped;','''@property(nonatomic) void *wrapped;
@property(nonatomic) BOOL mayHaveHostAlias;''')
once('buffer.wrapped=pointer;', 'buffer.wrapped=pointer;buffer.mayHaveHostAlias=YES;')
once('buffer.importedSurface=surface;', 'buffer.importedSurface=surface;buffer.mayHaveHostAlias=(value.identity==0);')
once('    const auto hostHandle=hb.handle;', '''    // Rust only assigns host_alias to writable no-copy imports with surface_id==0.
    if(!hb.mayHaveHostAlias)continue;
    const auto hostHandle=hb.handle;''')
a=s.index('static const bool gCacheResourceOwners=[]')
b=s.index(' const NSUInteger before=_resourceOwners.count;',a)
enabled='const bool enabled=access("/private/var/ngpu/debug/cache-resource-owners",F_OK)==0;'
once(enabled, 'const bool enabled=access("/private/var/ngpu/debug/cache-resource-owners",F_OK)==0 || access("/private/var/ngpu/debug/disable-resource-owner-cache",F_OK)!=0;')
a=s.index('- (void)own:(id)resource {',a)
b=s.index(' const NSUInteger before=_resourceOwners.count;',a)
s=s[:a]+'''- (void)own:(id)resource {
 // Hits are pointer-identical to objects already kept by this command.
 // Misses use the normal set path without an extra membership lookup.
 if(gCacheResourceOwners && resource && (resource==_recentResourceOwner || resource==_priorResourceOwner))return;
'''+s[b:]
(w/name).write_text(s,encoding='utf8',newline='\n')
(w/'metal74.diff').write_text(''.join(unified_diff(orig.splitlines(True),s.splitlines(True),'a/'+name,'b/'+name)),encoding='utf8')
link=(src/'link.ps1').read_text(encoding='utf-8-sig').replace('v73-metal','v74-metal').replace('V73_OK','V74_OK')
(w/'link.ps1').write_text(link,encoding='utf-8-sig')
