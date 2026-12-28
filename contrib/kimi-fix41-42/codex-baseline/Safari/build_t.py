from pathlib import Path
import sys,os,hashlib,tempfile
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[1]/'v97i-dsu-fixed'))
import build_fix30e_webkit as wk
from build_from_pair import apfs,RawApfsFile,inventory,build_ramdisk
apfs.open_image=RawApfsFile
src=wk.BASE.with_name(wk.BASE.name.replace('30d','27p'))
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
if __name__=='__main__':
    if sha(src)!='8c32293ec441b2b52ba030c4882ad59eaf7d9aa04b41c18d0f2a26d44e7b51c7':raise ValueError(src)
    out=here/'audio21-fix27t-safari.apfs'
    key='/bin/dada-register-webkit'
    wk.HELPER_SRC=(here/'register_t.m').read_text()
    import plistlib
    wk.ENTITLEMENTS=plistlib.dumps({}).decode()
    with tempfile.TemporaryDirectory(dir=here) as d:
        tmp=Path(d)
        helper=wk.compile_helper(tmp)
        label,base=inventory(src)
        files=base.copy()
        if base['/etc/rc.jobs'][3].count(b'/redwood/bin/dada-register-webkit &')!=1:raise ValueError('jobs')
        files[key]=(*base[key][:3],helper)
        job='/LaunchDaemons/com.apple.mobile.installd.plist'
        d=plistlib.loads(base[job][-1])
        assert d['UserName']=='_installd' and 'RunAtLoad' not in d
        d['RunAtLoad']=True
        files[job]=(*base[job][:3],plistlib.dumps(d,fmt=plistlib.FMT_BINARY))
        assert {k for k in files if files[k]!=base[k]}=={key,job}
        if not out.exists():
            scratch=tmp/'scratch'
            scratch.mkdir()
            cand=tmp/out.name
            build_ramdisk(cand,scratch,label,files,compress=True)
            if inventory(cand)!=(label,files):raise ValueError('inventory mismatch')
            os.link(cand,out)
        if inventory(out)!=(label,files):raise ValueError('unexpected output')
        print(len(files),key,sha(out))
