
from pathlib import Path
import json, shlex, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

work = Path("/mnt/ios26-build/dada-v66")
root = Path("/mnt/ios26-build/xnu-v64")
base = Path("/mnt/ios26-build/dada-v64-bootfix")
obj = root / "obj/DEVELOPMENT_ARM64_BCM2837"
merge = Path("/mnt/dada-gpt-ios26-20261206/merge-dec07")
sources = {
    "osfmk/DEVELOPMENT/locore.o": "osfmk/arm64/locore.s",
    "osfmk/DEVELOPMENT/machine_routines.o": "osfmk/arm64/machine_routines.c",
    "bsd/DEVELOPMENT/hakios_dada_gpu.o": "bsd/dev/hakios_dada_gpu.c",
}
def replace(source, old, new):
    assert source.count(old) == 1, old
    return source.replace(old, new, 1)

def compile_unit(item):
    name, path = item
    vanilla = (root/"src"/path).read_text()
    source = work/Path(path).name
    if path.endswith("locore.s"):
        vanilla = replace(vanilla, '#include <mach/exception_types.h>\n',
                          '#include <mach/exception_types.h>\n#include <mach/arm/traps.h>\n')
        content = replace(vanilla, 'el0_synchronous_vector_64_long:\n',
                           'el0_synchronous_vector_64_long:\n'+(work/"fast-time.inc").read_text())
    elif path.endswith("machine_routines.c"):
        old = 'TUNABLE(uint32_t, yield_delay_us, "yield_delay_us", 0);\n'
        content = replace(vanilla, old, old +
            '\n#if defined(ARM64_BOARD_CONFIG_BCM2837)\n'
            'static_assert(offsetof(cpu_data_t, cpu_base_timebase) == 88, "Dada assembly timebase offset");\n'
            'TUNABLE(uint32_t, dada_fast_user_time, "dadafasttime", 0);\n'
            '#endif\n')
    else:
        content = (work/"gpu-submit.c").read_text()
    source.write_text(content)
    output = work/Path(name).name
    rec = json.loads((obj/(name+".json")).read_text().strip().rstrip(","))
    args = list(rec["arguments"])
    args[1:1] = ["-iquote", str((root/"src"/path).parent)]
    if path.endswith("locore.s"):
        args.insert(1, "-DDADA_CPU_BASE_TIMEBASE=88")
    args[args.index(rec["file"])] = str(source)
    args[args.index("-o")+1] = str(output)
    for dep in ("-MF", "-MJ"):
        if dep in args:
            args[args.index(dep)+1] = str(output)+dep
    result = subprocess.run(args, cwd=rec["directory"])
    if result.returncode:
        raise RuntimeError(f"Compilation failed for {name}: {result.returncode}")
    return str(obj/name), str(output)

with ThreadPoolExecutor(max_workers=3) as pool:
    rebuilt = dict(pool.map(compile_unit, sources.items()))
names = (base/"link.filelist").read_text().splitlines()
assert all(names.count(p)==1 for p in rebuilt)
manifest = work/"link.filelist"
manifest.write_text("\n".join(rebuilt.get(p,p) for p in names)+"\n")
flags=shlex.split((obj/".LDFLAGS").read_text().strip("\x00\n"))
kernel=work/"dada-v66-kernel"
subprocess.run([*flags, "-Wl,-filelist,"+str(manifest),
    str(merge/"v53/ios26-firehose.a"), str(merge/"v53/ios26-pthread.a"),
    "-o",str(kernel)],cwd=obj,check=True)
print(kernel,kernel.stat().st_size)
