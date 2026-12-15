from pathlib import Path
import difflib
w=Path(__file__).resolve().parent
p=Path('F:/dada-v71-work')
name='NativeBridgeMetalFrontend.mm'
s=old=(p/name).read_text(encoding='utf8')
a=s.index(' if(!gSurfaceFlushEnabled',s.index('static uint64_t flushSurfaces'))
b=s.index('  const uint64_t began=nowUs();',a)
s=s[:a]+''' if(!gSurfaceFlushEnabled || gSkipSurfaceFlush)return 0;
 const NSUInteger count=surfaces.count;
 if(!count)return 0;
 using Range=std::pair<uintptr_t,size_t>;
 Range local[8];
 std::vector<Range> spill;
 if(count>8)spill.reserve(count);
 size_t used=0;
 for(NBTexture *texture in surfaces) {
  IOSurfaceRef surf=texture.surface;
  if(!surf)continue;
  Range r{reinterpret_cast<uintptr_t>(IOSurfaceGetBaseAddress(surf)),IOSurfaceGetAllocSize(surf)};
  if(used<8 && count<=8)local[used]=r;
  else {
   if(used==8 && count<=8)spill.assign(local,local+8);
   spill.emplace_back(r);
  }
  ++used;
 }
 if(!used)return 0;
 Range *first=spill.empty()?local:spill.data();
 auto last=first+used;
 if(used>1) {
  std::sort(first,last);
  last=std::unique(first,last);
  gSurfaceFlushDuplicates+=(uint64_t)(first+used-last);
 }
 uint64_t flushed=0;
 for(auto it=first;it!=last;++it) {
'''+s[b:]
s=s.replace('if(hb && hb.handle) {','const auto hostHandle=hb.handle;\n    if(hostHandle) {').replace('nmb_buffer_host_alias(hb.handle,','nmb_buffer_host_alias(hostHandle,')
assert s.count('const auto hostHandle=')==1
(w/name).write_text(s,encoding='utf8',newline='\n')
(w/'metal.diff').write_text(''.join(difflib.unified_diff(old.splitlines(True),s.splitlines(True),'a/'+name,'b/'+name)),encoding='utf8')
s=(p/'build-v71-metal.ps1').read_text(encoding='utf-8-sig')
s=s[:s.index('Write-Host "[1/4]')]+s[s.index('Write-Host "[2/4]'):]
s=s.replace("$work = 'F:\\dada-v71-work'",'$work = $PSScriptRoot').replace('v71-metal','v73-metal').replace('V71_OK','V73_OK').replace('$sshOpts = @(', """$sshOpts = @('-o','BindAddress=BUILD_HOST','-o','StrictHostKeyChecking=yes',""")
s=s[:s.index(' && cp /mnt')]+'"\n'+s[s.index('if ($LASTEXITCODE) { throw "ssh prep'):]
s=s.replace('$feObj "${guest}:${remoteWork}/NativeBridgeMetalFrontend.o"', '"$bridgeRebuild/RedwoodMetalPlugin.o" $feObj "$bridgeRebuild/AdrenoPM4.o" $archive "${guest}:${remoteWork}/"')
(w/'link.ps1').write_text(s,encoding='utf-8-sig')
