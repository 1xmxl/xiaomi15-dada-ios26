from symbols import *
def contents(i):
 xr=v.xattrs(i)
 n=struct.unpack_from('<Q',xr['com.apple.decmpfs'][1],8)[0]
 e=v.extents(struct.unpack_from('<Q',xr['com.apple.ResourceFork'][1])[0])
 chunks[i]=(e,struct.unpack('>I',raw(e,0,4))[0]+4)
 return get(i,0,n)
if __name__=='__main__':
 for n in ['MPSCore','MPSImage','MPSNeuralNetwork','MPSNDArray','MPSFunctions','MPSMatrix','ci_stdlib_stitchable','ci_filters_stitchable']:
  path='/System/Library/Frameworks/'+('MetalPerformanceShaders.framework/Frameworks/'+n+'.framework/default.metallib' if n.startswith('MPS') else 'CoreImage.framework/'+n+'.metallib')
  data=contents(v.lookup(path)[0])
  if data[:4]!=b'MTLB':
   for i in range(struct.unpack_from('>I',data,4)[0]):
    cpu,sub,o,size,_=struct.unpack_from('>IIIII',data,8+i*20)
    if cpu==0x01000017:data=data[o:o+size];break
  print(n,len(data),data[:12].hex(),data.count(b'CNST'),data.count(b'NAME'))
  assert data[:4]==b'MTLB'
  (w/'tmp'/f'{n}.metallib').write_bytes(data)