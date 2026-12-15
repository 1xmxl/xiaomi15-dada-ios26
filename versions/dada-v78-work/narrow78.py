from pathlib import Path
import sys,time
w=Path(__file__).resolve().parent
exec((w/'trial78.py').read_text().split("if not Path('verify-stat.c')")[0])
code=(w/'gated78.py').read_text()
srcdir=src.parent
# Only large spills without heavy type-conversion traffic improved across the three group sizes.
p=srcdir/'ir3_shader.c'
s=(d/'narrow-original-shader.c').read_text() if (d/'narrow-original-shader.c').exists() else p.read_text()
if 'old->stp_count >= 128' in s:
 s=s.replace('old->stp_count >= 128 &&\n       old->cov_count * 16u < old->instrs_count &&','old->stp_count >= 32 &&')
assert s.count('old->stp_count >= 32 &&')==1
s=s.replace('old->stp_count >= 32 &&','old->stp_count >= 128 &&\n       old->cov_count * 16u < old->instrs_count &&')
p.write_text(s)
patch=''
for backup in sorted(d.glob('gated-original-*')):
 name=backup.name.removeprefix('gated-original-')
 path=srcdir/name
 patch+=''.join(difflib.unified_diff(backup.read_text().splitlines(True),path.read_text().splitlines(True),'a/'+str(path.relative_to('mesa')),'b/'+str(path.relative_to('mesa'))))
(w/'candidate-ir3-narrow.diff').write_text(patch)
compile_so(src.read_text())
files=sorted(map(str,Path('all').glob('*.spv')))
assert len(files)==1967
if '--matrix' not in sys.argv:
 with (w/'ir-narrow.tsv').open('w') as out:
  subprocess.run(['./verify78',*files],stdout=out,env=env,check=True)
scope=(w/'matrix78.py').read_text()
exec(scope[scope.index('files=[]'):scope.index('try:\n build(orig)')])
run('narrow')
print('narrow filter and three workgroup trials done')
