from pathlib import Path
p=Path('methods.py')
s=p.read_text()
s=s[:s.index(' i=0\n')]+''' # This cache uses its shared selector pool. Match offsets only within this
 # Metal image's method type and executable sections.
 pool=0x180000000+q(0x1fa261610+48)
 assert pool==0x1fa27fea0,hex(pool)
 for i in range(8,len(b)-11,4):
  n,t,p=struct.unpack_from('<iii',b,i)
  imp,typ=a+i+8+p,a+i+4+t
  if not (0x1860da000<imp<0x1862aaf64 and 0x18636de6c<typ<0x186385ce0 and 0<n<0x322a836):continue
  name=cstr(pool+n)
  if re.search(pattern,name,re.I):print(hex(imp),name,cstr(typ))
'''+s[s.index('def stubs'):s.index("if __name__")]+'''if __name__=='__main__':
 methods('newConstantScriptForFunction|newIndexedConstantArray|newNamedConstantArray')
 stubs('constantScript|specializedfunctionhash|script.*function')
'''
p.write_text(s)
s=Path('F:/dada-v74-work/pack74.py').read_text()
s=s.replace("    out=Path('F:/dada-v74-out')\n",'').replace("w/'v73/dada-v73-7core-usb.bin'", "Path('F:/dada-v74-out/dada-v74-7core-usb.bin')").replace('a1124d98f74dccb21ce8ab57606f938c97b9e2136fc28c34cf8102e70a9c764e','0f338fa521500210b7f2fbfe541458b7b4bd910ebaaea992e09b3b3eaec23d3f')
s=s.replace("        for path in d.glob('dada-v74-*.bin'):path.replace(out/path.name)",'    assert not dest.exists()').replace('dada-v74-kernel','dada-v75-kernel').replace("b'v74 scan us='","b'v75 scan us=',b'v75 sync us=',b'v75 dispatch us=',b'v75 spans us='").replace("b'v74 DAG invalid input' in metal","b'v74 DAG invalid input' in metal and b'v75 DAG functions=' in metal and b'newConstantScriptForFunction:name:specializedName:errorMessage:' in metal").replace("V74_EPOCH","V75_EPOCH").replace("[(False,'dada-v74-7core-usb.bin')]","[(False,'internal-dry-run.bin')]").replace("report={'epoch':epoch", "report={'dry_run':True,'epoch':epoch")
Path('verify75.py').write_text(s)
