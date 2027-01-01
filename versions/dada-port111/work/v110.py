"""Apply the audited V110 unified diff in memory. No fuzzy offsets or external Git state."""
from pathlib import Path
import re,shutil
work=Path(__file__).resolve().parent
def apply(root):
    changes=(work/'drivers110.patch').read_text(encoding='utf8')
    count=0
    for part in changes.split('--- a/')[1:]:
        name,rest=part.split('\n',1)
        assert rest.startswith('+++ b/'+name+'\n') and '..' not in name
        dst=root/name
        src=dst.read_text('utf8').splitlines(True)
        result=[]
        pos=0
        hunks=re.split(r'^@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@\n',rest,flags=re.M)
        for i in range(1,len(hunks),2):
            n=int(hunks[i])-1
            lines=hunks[i+1].splitlines(True)
            old=[x[1:] for x in lines if x[0] in ' -']
            new=[x[1:] for x in lines if x[0] in ' +']
            if n<pos or src[n:n+len(old)]!=old: raise ValueError((name,n+1,'anchor changed'))
            result+=src[pos:n]+new
            pos=n+len(old)
        result+=src[pos:]
        dst.write_text(''.join(result),encoding='utf8',newline='\n')
        count+=1
    assert count==10,count
    for f in ('diag110.h','diag110.inc','w58_110.h','llcc110.h','wifi110.h','dada_ranges.h'):
        shutil.copyfile(work/f,root/'bsd/dev'/f)
    for f in ('diag110.h','surface110.h'):
        shutil.copyfile(work/f,root/'iokit/Kernel'/f)
    print('D110 patched',count,'units')
