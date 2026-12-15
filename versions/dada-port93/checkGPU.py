from pathlib import Path as P
f=P('../dada-port89/rm/scripts/kernel/test_sysopt_w54_gpu_host.py').resolve()
s=f.read_text().replace('"-fsanitize=address,undefined",','"-no-pie", "-fsanitize=address,undefined",')
d={'__name__':'local','__file__':str(f)}
exec(compile(s,str(f),'exec'),d)
d.update(GPU_C=P('../dada-port86-gpu/hakios_dada_gpu.c'), RW_CPP=P('RedwoodGPU.cpp'),CPU_C=P('hakios_dada_cpu.c'))
d['main']()
