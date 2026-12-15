from pathlib import Path as P
import difflib
z=P('F:/dada-port85')
rt=P('F:/download-edge/ios-dada/.ios26-build-scratch/metal-render-target-20261203')
def write(f,old,new):
 P(f).write_bytes(new.encode())
 P(f+'.patch').write_text(''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),'a/'+f,'b/'+f)))
t=(rt/'inputs/nx789j-hakios-ios26-trial-121/patches/gpu2/t117-RedwoodMetalPlugin.mm').read_text()
i=t.index('    if (strstr(me, "Poster"))');j=t.index('    }',i)+5
s=t[:i]+'    // NX789J G39: let VSync pace Poster.'+t[j:]
assert 'NB_MIN_COMMIT_MS' not in s
write('RedwoodMetalPlugin.mm',t,s+'\n#include "prime-extension.inc"\n')
p=(z/'redwood_metal_primer.mm').read_text()
s=p.replace('Caches/RedwoodMetal/m2v','Caches/com.redwood.m2v-shared/m2v')
write('redwood_metal_primer.mm',p,s)
s=(z/'link85.ps1').read_text().replace('/mnt/ios26-build/dada-port85','/mnt/ios26-build/dada-port86').replace('V85_OK','V86_OK')
s=s.replace('$bridgeRebuild/RedwoodMetalPlugin.o','$work/RedwoodMetalPlugin.o')
s=s.replace('$feObj = "$work\\NativeBridgeMetalFrontend.o"','$feObj = "$v76Work\\NativeBridgeMetalFrontend.o"')
i=s.index('Write-Host "[2/4]');j=s.index('Write-Host "[3/4]')
compile=s[i:j].replace('-c $feSrc -o $feObj','-c "$work/$unit.mm" -o "$work/$unit.o"')
s=s[:i]+'foreach($unit in "RedwoodMetalPlugin","redwood_metal_primer"){\n'+compile+'}\n'+s[j:]
P('link86.ps1').write_text(s.replace('-I "$sdk/usr/include/pthread"','-idirafter "$sdk/usr/include/pthread"'))
