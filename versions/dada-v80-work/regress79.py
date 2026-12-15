from pathlib import Path
import subprocess
base=Path(__file__).resolve().parent
s=(base/'test77.py').read_text()
s=s.replace("exec(compile(t,'test75-adapted.py'",'''t=t.replace("int singleIdx=0,fLock=1;", "int singleIdx=0,fLock=1; unsigned prepared=0,set=0,cleared=0,previousDraw[1]={},fSuperseded=0;auto superseded=[](auto...){return false;};")
t=t.replace("exec(compile(old,", """old=old.replace("static bool hakios_dada_scanout_wait_latch", "static bool hakios_dada_scanout_pending(){return sc.pending;} static bool hakios_dada_scanout_wait_latch")
exec(compile(old,""")
exec(compile(t,'test75-adapted.py' ''')
s=s.replace('sc=prior;memcpy(regs,orig','sc=prior;sc.pending=!success;memcpy(regs,orig')
exec(compile(s,'test77.py','exec'),globals())
base=Path(__file__).resolve().parent
s=(base/'bounds77.py').read_text().replace("struct gpu_buffer * b = buffer(bos[i].handle);','const bool host =", "struct gpu_buffer * b = validated ?','if (b->surface && b->surface->splashSlot")
s=s.replace("int main(){","int main(){ bool validated=false;").replace("rep<5000","rep<10000").replace("orig[i]=buffer", "validated=rep>=5000;if(validated){bos[i].handle=1+gen()%8192;fBuffers[bos[i].handle-1].memory=1;}orig[i]=buffer")
exec(compile(s,'bounds79.py','exec'),globals())
exec(compile((base/'test78.py').read_text().split('fb=(w/')[0],'irq79.py','exec'),globals())
subprocess.run(['python3','-B','bufferTests78.py'],check=True)

