from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v79-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v79-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

s=(w/'cpu79.first').read_text()
i=s.index("tail=r'''")
s=s[:i]+r"""def bytes_seq(n):
 code=''
 for j in range(n):
  reg='w4' if j%2 else 'w3'
  code+=f'    ldrb    {reg}, [\\src], #1\n    strb    {reg}, [\\dst], #1\n'
 return code
tail=r'''2:
    /* len is now in [0,255]. Keep tiny transfers out of the larger tail. */
    cmp     \len, #4
    b.lo    8f
    cmp     \len, #32
    b.lo    4f
    cmp     \len, #64
    b.hs    5f
3:
'''+pairs(2)+r'''    sub     \len, \len, #32
    cbz     \len, \end_label
4:
    tbz     \len, #4, 6f
'''+pairs(1)+r'''    sub     \len, \len, #16
    cbz     \len, \end_label
    cmp     \len, #1
    b.eq    9f
6:
    tbz     \len, #3, 7f
'''+bytes_seq(8)+r'''7:
    tbz     \len, #2, 7f
'''+bytes_seq(4)+r'''7:
    b       7f
5:
'''+pairs(4)+r'''    sub     \len, \len, #64
    cmp     \len, #64
    b.hs    5b
    cbz     \len, \end_label
    tbnz    \len, #5, 3b
    b       4b
8:
    cbz     \len, \end_label
    tbz     \len, #1, 9f
    b       8f
7:
    tbz     \len, #1, 7f
8:
'''+bytes_seq(2)+r'''7:
    tbz     \len, #0, \end_label
9:
'''+bytes_seq(1)
"""+s[s.index('s=s[:start]+tail'):]
(w/'cpu79').write_text(s)
