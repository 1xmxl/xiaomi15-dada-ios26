
import concurrent.futures
import json
import shlex
import subprocess
from pathlib import Path

root = Path("/mnt/ios26-build/xnu-v64")
recovery = Path("/mnt/ios26-build/dada-v64-bootfix")
recovery.mkdir(exist_ok=True)
obj_root = root / "obj/DEVELOPMENT_ARM64_BCM2837"
iokit = obj_root / "iokit/DEVELOPMENT"
merge = Path("/mnt/dada-gpt-ios26-20261206/merge-dec07")
anchor = "#if __has_builtin(__builtin_load_member_function_pointer)\n"
reference = (merge / "IOService.iig.cpp").read_text()
patched_start = reference.index("#if KERNEL && defined(__arm64e__)\n#define SimpleMemberFunctionCast")
patched_end = reference.index("#define SimpleMemberFunctionCast", reference.index("#elif __has_builtin", patched_start))
replacement = reference[patched_start:patched_end]

def compile_iig(source):
    target = recovery / source.name
    code = source.read_text()
    assert code.count(anchor) == 1, source
    target.write_text(code.replace(anchor, replacement, 1))
    output = recovery / (source.stem + ".cpo")
    record_path = iokit / (output.name + ".json")
    record = json.loads(record_path.read_text().strip().rstrip(","))
    args = list(record["arguments"])
    args[args.index(record["file"])] = str(target)
    args[args.index("-o") + 1] = str(output)
    for dep in ("-MF", "-MJ"):
        if dep in args:
            args[args.index(dep) + 1] = str(output) + dep
    args[0] = "/usr/bin/clang-21"
    with (recovery / (source.stem + ".log")).open("w") as log:
        result = subprocess.run(args, cwd=record["directory"], stdout=log, stderr=log)
    if result.returncode != 0:
        raise RuntimeError(f"Compiler exited {result.returncode} on {source.name}")
    return str(iokit / output.name), str(output)

manifest_in = (root / "link-v64.filelist").read_text().splitlines()
sources = sorted((iokit / "DriverKit").glob("*.iig.cpp"))
assert len(sources) == 18
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    rebuilt = dict(pool.map(compile_iig, sources))
assert all(manifest_in.count(path) == 1 for path in rebuilt)
manifest = recovery / "link.filelist"
manifest.write_text("\n".join(rebuilt.get(p,p) for p in manifest_in) + "\n")
flags = shlex.split((obj_root/".LDFLAGS").read_text().strip("\x00\n"))
kernel = recovery / "dada-v64-kernel"
subprocess.run([
    *flags, "-Wl,-filelist," + str(manifest),
    str(merge / "v53/ios26-firehose.a"),
    str(merge / "v53/ios26-pthread.a"),
    "-o", str(kernel),
], cwd=obj_root, check=True)
print("Recompiled IIG objects:", len(rebuilt), "linked bytes:", kernel.stat().st_size, flush=True)
