from pathlib import Path
import subprocess
base=Path(__file__).resolve().parent
s=(base/'test77.py').read_text()
s=s.replace("exec(compile(t,'test75-adapted.py'",'''t=t.replace("int singleIdx=0,fLock=1;", "int singleIdx=0,fLock=1; uint32_t prepared=0;")
exec(compile(t,'test75-adapted.py' ''')
exec(compile(s,'test77.py','exec'),globals())
subprocess.run(['python3','-B','bounds77.py'],check=True)
