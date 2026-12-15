from pathlib import Path
f=Path(__file__).with_name('symbols.py')
s=f.read_text(encoding='utf-8-sig').replace('def get(e,pos,n):','def raw(e,pos,n):').replace('maps=[]','''import functools,zlib
@functools.lru_cache(maxsize=192)
def piece(i,idx):
 e,base=chunks[i]
 a,n=struct.unpack('<II',raw(e,base+4+8*idx,8))
 d=raw(e,base+a,n)
 return d[1:] if d[0]==255 else zlib.decompress(d)
def get(i,pos,n):
 if isinstance(i,list):return raw(i,pos,n)
 return b''.join(piece(i,j) for j in range(pos>>16,((pos+n-1)>>16)+1))[pos%65536:pos%65536+n]
maps=[]
chunks={}''').replace(' buf=get(e,0,16384)',""" if not e:
  fork=v.xattrs(i).get('com.apple.ResourceFork')
  if not fork:continue
  x=v.extents(struct.unpack_from('<Q',fork[1])[0])
  chunks[i]=(x,struct.unpack('>I',raw(x,0,4))[0]+4)
  e=i
 buf=get(e,0,16384)""")
f.write_text(s,encoding='utf8')
