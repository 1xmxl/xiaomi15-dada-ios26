import hashlib,json
from pathlib import Path
root=Path('/mnt/ios26-build')
w=root/'dada-v77'
f=json.loads((w/'decoded-final.json').read_text())
objects={str(root/r['name']):r['file_hash'] for r in f['objects']+json.loads((w/'archives77.json').read_text())}
items=(w/'link.filelist').read_text().splitlines()
assert items==f['lists']['dada-v77']
lib=json.loads((w/'ld-inputs77.json').read_text())['extra']
kernel=str(w/'dada-v77-kernel')
recovered={}
for path in items+lib+[kernel]:
    s=hashlib.sha256(Path(path).read_bytes()).hexdigest()
    assert s==objects[path],path
    recovered[path]=s
print("matched",len(items),"link entries",len(lib),"libraries, kernel",recovered[kernel])
(w/'recovered-files.json').write_text(json.dumps(recovered,indent=2)+'\n')
