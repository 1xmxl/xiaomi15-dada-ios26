import zipfile,pathlib,lzfse,struct,json
z=zipfile.ZipFile(next(pathlib.Path('G:/15系统/ios26-dada/firmware').glob('*23G90*.ipsw')))
b=z.read('Firmware/all_flash/DeviceTree.v53ap.im4p')
d=lzfse.decompress(b[b.index(b'bvx'):])
out={}
def node(i,parent):
 n,c=struct.unpack_from('<II',d,i);i+=8
 a={}
 for j in range(n):
  k=d[i:i+32].split(b'\0')[0].decode()
  size=struct.unpack_from('<I',d,i+32)[0]&0xffffff
  i+=36;a[k]=d[i:i+size];i+=(size+3)&~3
 name=a.get('name',b'').rstrip(b'\0').decode()
 path=parent+'/'+name
 if name=='baseband' or b'baseband,' in a.get('compatible',b''):
  print(path,{k:v for k,v in a.items() if k in ('name','device_type','compatible','class','imeisv','chip-id','model','baseband-chipset','transport-type')})
  if name=='baseband':out[path]={k:v.hex() for k,v in a.items() if k in ('name','device_type','compatible','class','imeisv')}
 for j in range(c):i=node(i,path)
 return i
assert node(0,'')==len(d)
pathlib.Path('v53-board.json').write_text(json.dumps(out,indent=2))
