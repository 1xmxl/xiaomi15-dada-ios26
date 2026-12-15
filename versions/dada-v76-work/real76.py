from pathlib import Path
from struct import unpack_from as up
import json,sys,os,subprocess as sp,re
def entries(f):
 b=f.read_bytes()
 u=lambda a:up('<Q',b,a)[0]
 at=u(24); n=up('<I',b,at)[0]; at+=4
 for i in range(n):
  end=at+up('<I',b,at)[0];a=at+4
  tags={}
  while a+6<=end and b[a:a+4]!=b'ENDT':
   k,l=up('<4sH',b,a);tags[k]=b[a+6:a+6+l];a+=6+l
  at=end
  if tags.get(b'TYPE')!=b'\x02':continue
  pub=u(40)+up('<Q',tags[b'OFFT'])[0];p=pub+4
  if b'CNST' in b[p:p+up('<I',b,pub)[0]-4]:continue
  name=tags[b'NAME'].rstrip(b'\x00').decode()
  if len(name)>140:continue
  yield (name,up('<Q',tags[b'MDSZ'])[0])
files=Path('F:/dada-v75-work/tmp')
if __name__=='__main__':
 os.environ['METAL2VULKAN_PSB_BOUNDS_CHECK']='0'
 for stem in ['MPSMatrix','MPSNeuralNetwork','MPSNDArray','MPSImage','MPSCore','MPSFunctions']:
  f=files/(stem+'.metallib'); lst=list(entries(f))
  print(stem,len(lst),[n for n,sz in lst if re.search('half|16|conv|gemm',n,re.I)][:13] or lst[:3])
