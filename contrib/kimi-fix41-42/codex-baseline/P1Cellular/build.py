"""Independent fix40 kernel variants. Run each in its own interpreter."""
import difflib, sys, shutil, hashlib, tempfile
from pathlib import Path
here = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0,str(here.parents[1]/'v97i-dsu-fixed'))
import build_fix40_kernel as base
from build_fix33c_ipa_flush_kernel import patch_ipa_flush_only
from build_fix33c_ipa_noarp_kernel import patch_ipa_noarp_only
patches = {'control':lambda s:s, 'flush':patch_ipa_flush_only, 'noarp':patch_ipa_noarp_only}
if not __debug__ or len(sys.argv)!=2 or sys.argv[1] not in patches:
    raise SystemExit("python3.12 build.py control|flush|noarp")
mode = sys.argv[1]
src = base.OUT
name = 'kernel-stage-cell-en3f-fix40'
reference = base.f4.unpack_payload((src/(name+'.xnup')).read_bytes())
assert hashlib.sha256(reference['kernel'][1]).hexdigest()=='5d8868ed885cf70e4b988aecedd72d584e0eda3280ca6b59d65ca1d093b2d1bf'
def patch(s):
    new = patches[mode](s)
    diff = ''.join(difflib.unified_diff(s.splitlines(True),new.splitlines(True),'a/bsd/dev/hakios_ipa_v55.c','b/bsd/dev/hakios_ipa_v55.c'))
    (temp/'ipa.diff').write_text(diff)
    return new
base.f4.PATCHERS[Path('bsd/dev/hakios_ipa_v55.c')] = patch
with tempfile.TemporaryDirectory(dir=here) as work:
    temp=Path(work)
    base.OUT=temp
    base.KERNEL_OUT=temp/('fix40-'+mode+'.macho')
    base.XNUP_OUT=temp/(name+'-ipa-'+mode+'.xnup')
    dep='kernel-stage-cell-en3f-fix33.xnup'
    shutil.copyfile(src/dep,temp/dep)
    wifi='ios26-ath12k-wifi7.o'
    shutil.copyfile(src/wifi,temp/wifi)
    # Resolve the copied XNU build's archived absolute paths in memory.
    read=Path.read_text
    def local_read(path,*a,**kw):
        data=read(path,*a,**kw)
        if path.is_relative_to(base.f4.CACHE) and (path.name in {'link.filelist','.LDFLAGS'} or path.suffix=='.linkarchives'):
            return data.replace('${DADA_WORKSPACE}/',str(base.WORKSPACE)+'/')
        return data
    Path.read_text=local_read
    try:
        base.main()
    finally:
        Path.read_text=read
    new = base.f4.unpack_payload(base.XNUP_OUT.read_bytes())
    assert new.keys()==reference.keys()
    assert all(new[k]==reference[k] for k in reference if k!='kernel')
    assert new['kernel'][1]==base.KERNEL_OUT.read_bytes()
    print("identical kernel",new['kernel']==reference['kernel'])
    out=here/mode
    out.mkdir(exist_ok=True)
    for f in [temp/'ipa.diff',base.XNUP_OUT]:
        shutil.copyfile(f,out/f.name)
