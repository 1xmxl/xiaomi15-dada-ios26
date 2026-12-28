"""Summarize WebKit evidence, never infer visible page content from a spawn."""
from collections import Counter
from pathlib import Path
import re,sys

def inspect(path):
    lines=Path(path).read_bytes().decode('utf-8','replace').split("\n")
    spawned=Counter()
    print(path,len(lines))
    for i,line in enumerate(lines,1):
        for match in re.finditer(r'Successfully spawned ([^\[]+)\[',line):
            name=match[1]
            if re.search('SpringBoard|MobileSafari|WebContent|Networking|WebKit|GPUExtension|dada-register-webkit',name):
                spawned[name]+=1
        hit=re.search(r'DADA_WK_[RSTUVWX] |DADA_WEBKIT: |(?:MobileSafari|WebContent|NetworkingExtension|GPUExtension|com\.apple\.WebKit|dada-register-webkit|lsd\[).{0,140}(?:exited|crash|SIG[A-Z]+|WILL_SPAWN|termination|killed)',line)
        if hit: print(i,line[hit.start():hit.start()+240])
    print(dict(spawned))
if __name__=='__main__':
    for path in sys.argv[1:]:inspect(path)
