"""Make a payload-only USB/standalone archive, or recheck it without writes."""
from pathlib import Path
import hashlib,zipfile,sys
root=Path('F:/15ios')
out=root/'V109'
archive=root/'V109-offline.zip'
def hashfile(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()
manifest=out/'SHA256SUMS.txt'
items={row.split(None,1)[1]:row.split(None,1)[0] for row in manifest.read_text().splitlines()}
items[manifest.name]=hashfile(manifest)
assert len(items)==24 and all(Path(n).name==n and hashfile(out/n)==v for n,v in items.items())
def verify(path):
    with zipfile.ZipFile(path) as z:
        assert sorted(z.namelist())==sorted('V109/'+n for n in items)
        for n,v in items.items():
            with z.open('V109/'+n) as f:
                assert hashlib.file_digest(f,'sha256').hexdigest()==v,n
if '--verify' not in sys.argv:
    tmp=root/'v109-build'/'offline.new.zip'
    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for name in sorted(items): z.write(out/name,'V109/'+name)
    verify(tmp)
    tmp.replace(archive)
    (root/'outputs/V109-SHA256.txt').write_text(''.join(f'{v}  V109/{n}\n' for n,v in sorted(items.items()))+
        hashfile(archive)+'  V109-offline.zip\n',encoding='utf8',newline='\n')
else:
    verify(archive)
    expected={f'V109/{k}':h for k,h in items.items()}
    expected[archive.name]=hashfile(archive)
    assert {r.split(None,1)[1]:r.split()[0] for r in (root/'outputs/V109-SHA256.txt').read_text().splitlines()}==expected
print('PASS ZIP readback',len(items),'CRC+SHA256',archive.stat().st_size,hashfile(archive))
