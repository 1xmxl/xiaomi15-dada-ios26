from pathlib import Path
import shutil, hashlib,json
from hashlib import sha256
w=Path(__file__).resolve().parent
old=w.parent/'dada-v75-work'
out=w.parent/'dada-v76-out'
out.mkdir(exist_ok=True)
s=(old/'verify75.py').read_text().replace("    base=Path(","    out=w.parent/'dada-v76-out'\n    out.mkdir(exist_ok=True)\n    base=Path(").replace('dada-v75-kernel','dada-v76-kernel').replace('V75_EPOCH','V76_EPOCH').replace("'dry_run':True","'dry_run':False,'runtime':runtime.decode()").replace('internal-dry-run.bin','dada-v76-7core-usb.bin').replace('    k=kf.read_bytes()',"""    k=kf.read_bytes()
    assert sha256(k).hexdigest()=='3bd38bf0d6bb482943e1d1190c99b90e4b34238a4efe6a242a0227e5f96c5e55'
    runtime=(w/'runtime-id.txt').read_bytes()
    assert runtime==b'de6d54e9fad93f0db206e6ed40731727' and runtime in metal
    assert sha256(metal).hexdigest()=='dce801337bc730e59fa8139fad90d1009154df58ed4c32745234457c97ef2a62'
    assert 'PASS: arm64e' in (w/'link.log').read_text()""").replace("    assert not dest.exists()","""            assert not (out/name).exists()
            dest.rename(out/name)
    assert not dest.exists()
    assert h((out/name).read_bytes())==report[name]['sha256']""")
(w/'pack76.py').write_text(s)
shutil.copyfile(old/'dada-v75-kernel',w/'dada-v76-kernel')
shutil.copyfile(old/'parse75.py',out/'parse-v76-log.py')
s=Path('F:/dada-v74-out/capture-v74.py').read_text().replace('v74','v76')
(out/'capture-v76.py').write_text(s)
s=(old/'test_parser75.py').read_text().replace('from parse75 import parse,diagnostics,EXTRA',"""from runpy import run_path
m=run_path('F:/dada-v76-out/parse-v76-log.py')
parse,diagnostics,EXTRA=(m[n] for n in ['parse','diagnostics','EXTRA'])""").replace("replay75.json","replay76.json")
(w/'test_parser76.py').write_text(s)
