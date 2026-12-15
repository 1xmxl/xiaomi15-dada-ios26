# Rewrite only memory kernels with the existing direction, frame and 64-byte line size.
def memory(name,s):
 if name=='bcopy.s':
  for prefix,reg,sign in [('forward','x3',''),('reverse','x4','-')]:
   anchor='L_'+prefix+'CopyLoop:'
   a=s.index(anchor);b=s.index('L_'+prefix+'Cleanup:',a)
   chunk=s[s.index('\tstnp',a):s.index('\tsubs',s.index('\tstnp',a))]
   # Like the reference, leave the last loaded 32 bytes in x8..x11.
   # x2 is signed here and in the range (-32, 32] before the final step.
   op='add' if not sign else 'sub'
   def addr(base,off):return '['+base+', #'+str(off if not sign else -16-off)+']'
   code='\tsubs x2, x2, #32\n\tb.ls '+anchor[:-1]+'Tail\n'+anchor+'\n'
   code+='\tstnp x8, x9, '+addr('x3',0)+'\n\tstnp x10, x11, '+addr('x3',16)+'\n'
   code+='\tldnp x12, x13, '+addr('x1',0)+'\n\tldnp x14, x15, '+addr('x1',16)+'\n'
   code+='\tldnp x8, x9, '+addr('x1',32)+'\n\tldnp x10, x11, '+addr('x1',48)+'\n'
   code+='\tstnp x12, x13, '+addr('x3',32)+'\n\tstnp x14, x15, '+addr('x3',48)+'\n'
   code+=f'\t{op} x1, x1, #64\n\t{op} x3, x3, #64\n\tsubs x2, x2, #64\n\tb.hi L_{prefix}CopyLoop\n\tadds x2, x2, #32\n\tb.le L_{prefix}Cleanup\n\tsub x2, x2, #32\nL_{prefix}CopyLoopTail:\n'+chunk+'\n'
   s=s[:a]+'// Bias the residual by 32. Two 32-byte steps per branch. Keep the same non-temporal access widths.\n'+code+s[b:]
   a=s.index('//\tCopy one quadword') if prefix=='forward' else s.index('0:\tldr     x6,     [x1,#-8]!')
   b=s.index('2:\tPOP_FRAME',a)
   # Ends of the small copy do not use wider unaligned accesses for odd tails.
   label='L_'+prefix+'SmallCopy'
   code=label+':\n\tcmp x2, #8\n\tb.lo '+label+'Bytes\n'
   for bit in [5,4,3]:
    width=1<<bit; qty=width//8
    code+=f'\ttbz x2, #{bit}, {label}{bit}\n'
    for load in (True,False):
     buf='x1' if load else reg
     if bit==3:
      address=f'[{buf}], #8' if not sign else f'[{buf}, #-8]!'
      code+=f'\t{"ldr" if load else "str"} x8, {address}\n'
      continue
     instr='ldp' if load else 'stp'
     if bit==5:
      code+=f'\t{instr} x10, x11, [{buf}, #{-16 if sign else 16}]\n'
     address=f'[{buf}, #-{width}]!' if sign else f'[{buf}], #{width}'
     code+=f'\t{instr} x8, x9, {address}\n'
    code+=f'{label}{bit}:\n'
   code+='\ttst x2, #7\n\tb.eq 2f\n'+label+'Bytes:\n'
   # Byte accesses are required for sub-eight copies to unaligned device mappings.
   for bit in (2,1,0):
    size=1<<bit
    code+=f'\ttbz x2, #{bit}, {label}{bit}\n'
    for load in (True,False):
     buf='x1' if load else reg
     instr='ldrb' if load else 'strb'
     for i in range(size-1,0,-1):
      off=i if not sign else -i
      code+=f'\t{instr} w{8+i}, [{buf}, #{off}]\n'
     address=f'[{buf}, #-{size}]!' if sign else f'[{buf}], #{size}'
     code+=f'\t{instr} w8, {address}\n'
    code+=f'{label}{bit}:\n'
   s=s[:a]+code+s[b:]
 else:
  assert name=='bzero.s'
  a=s.index('0:  dc ');b=s.index('1:  add',a)
  # x2 is the count before the last, possibly overlapping, 64 byte store.
  s=s[:a]+'''    cmp     x2, #256
    b.lo    0f
L_zero256:
    add     x4, x3, #64
    add     x5, x3, #128
    add     x6, x3, #192
    dc      zva, x3
    dc      zva, x4
    dc      zva, x5
    dc      zva, x6
    add     x3, x3, #256
    sub     x2, x2, #256
    cmp     x2, #256
    b.hs    L_zero256
    cbz     x2, 1f
'''+s[a:]
  for prefix,bits,entry in [('bzero',[6,5,4,3],'_bzero'),('memset',[5,4,3],'_memset')]:
   a=s.index('0:  str     x1,     [x3],#8')
   b=s.index('2:  POP_FRAME',a)
   label='L_'+prefix+'Small'
   code=label+':\n'
   for bit in bits:
    code+=f'    tbz     x2, #{bit}, {label}{bit}\n'
    if bit==3:code+='    str     x1, [x3], #8\n'
    else:
     for j in range(1<<(bit-4)):code+='    stp     x1, x1, [x3], #16\n'
    code+=label+str(bit)+':\n'
   code+='    tst     x2, #7\n    b.eq    2f\n'
   for bit in (2,1,0):
    code+=f'    tbz     x2, #{bit}, {label}{bit}\n'
    for i in range(1<<bit):code+='    strb    w1, [x3], #1\n'
    code+=label+str(bit)+':\n'
   s=s[:a]+code+s[b:]
 return s
