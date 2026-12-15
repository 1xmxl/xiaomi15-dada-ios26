from pathlib import Path
import mmap,json,re,zipfile,bz2
def scan(s):
 parts=[s[m.start():s.find(b'\0',m.start())] for m in re.finditer(rb'#include\s*<metal_stdlib>',s)]
 return dict(visible_kernels=s.count(b'kernel void'),metal_headers=len(parts),half4=s.count(b'half4'),float4=s.count(b'float4'),half_vectors_in_header_segments=sum(x.count(b'half4') for x in parts),sources_with_half4=sum(b'half4' in x for x in parts))
a=Path('F:/dada-v67-work/gb6-stage/Geekbench 6.app/geekbench-workload.plar').read_bytes()
b=zipfile.ZipFile(next(Path('F:/游戏合').glob('*eek*ipa'))).read("Payload/Geekbench 5.app/geekbench.plar")
out={'gb6':scan(a),'gb5':scan(b)}
parts=[]
for m in re.finditer(b'BZh[1-9]1AY&SY',b):
 try:
  d=bz2.BZ2Decompressor()
  buf=d.decompress(b[m.start():m.start()+2000000],max_length=3000000)
  if b'kernel void' in buf or b'metal_stdlib' in buf:parts.append(buf)
 except OSError:pass
out['gb5_compressed_segments']=len(parts)
out['gb5_visible_compressed']=scan(b'\0'.join(parts))
print(out)
Path('coverage76.json').write_text(json.dumps(out,indent=2))
