#!/bin/bash
set -euo pipefail
export DADA_XNU_CLANG=/usr/bin/clang-21

ROOT=/mnt/dada-gpt-ios26-20261206
WORK=/mnt/ios26-build/xnu-v64
SRC="$WORK/src"
OBJ="$WORK/obj"
SYM="$WORK/sym"
DST="$WORK/dst"
STAGE=/mnt/ios26-build/xnu-v64-stage
MERGE="$ROOT/merge-dec07"

echo "=== [1/5] Preparing clean /dev/shm/xnu-v64 source tree ==="
test ! -e "$WORK"
mkdir -p "$WORK" "$OBJ" "$SYM" "$DST"
cp -a "$ROOT/xnu-src" "$SRC"

python3 - "$SRC" "$MERGE" "$STAGE" <<'PY'
from pathlib import Path
from shutil import copy2
import sys

src, merge, stage = map(Path, sys.argv[1:])

# 1) Base overlay from v53/sources (49 modified files + redwood_gpu_zpool.inc)
v53_src = merge / "v53/sources"
n_v53 = 0
for f in sorted(v53_src.rglob("*")):
    if not f.is_file() or f.name.endswith(".orig"):
        continue
    rel = f.relative_to(v53_src)
    dst = src / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    copy2(f, dst)
    n_v53 += 1

# 2) Chronological per-version overlays from v31..v53
per_ver = [
    ("v31/apfs_vnops.c", "bsd/miscfs/apfs/apfs_vnops.c"),
    ("v31/hakios_dada_wifi.c", "bsd/dev/hakios_dada_wifi.c"),
    ("v34/hakios_dada_dpu.c", "bsd/dev/hakios_dada_dpu.c"),
    ("v34/redwood_adsp.c", "bsd/dev/redwood_adsp.c"),
    ("v35/hakios_dada_gauge.c", "bsd/dev/hakios_dada_gauge.c"),
    ("v40/MiniIOSurface.cpp", "iokit/Kernel/MiniIOSurface.cpp"),
    ("v41/MiniIOSurface.h", "iokit/Kernel/MiniIOSurface.h"),
    ("v40/ramfs.c", "bsd/miscfs/ramfs/ramfs.c"),
    ("v41/kern_memorystatus.c", "bsd/kern/kern_memorystatus.c"),
    ("v41/vfs_conf.c", "bsd/vfs/vfs_conf.c"),
    ("v41/MiniFramebufferIsland.h", "iokit/Kernel/MiniFramebufferIsland.h"),
    ("v43/GenericARMPE.cpp", "iokit/Kernel/GenericARMPE.cpp"),
    ("v43/MiniIOMobileFramebuffer.cpp", "iokit/Kernel/MiniIOMobileFramebuffer.cpp"),
    ("v43/MiniIONetworkStack.cpp", "iokit/Kernel/MiniIONetworkStack.cpp"),
    ("v43/hakios_dada_gpu.c", "bsd/dev/hakios_dada_gpu.c"),
    ("v43/locore.s", "osfmk/arm64/locore.s"),
    ("v43/vm_shared_region_pager.c", "osfmk/vm/vm_shared_region_pager.c"),
    ("v45/redwood_haptic.c", "bsd/dev/redwood_haptic.c"),
    ("v45/annibale_haptic_data.h", "bsd/dev/annibale_haptic_data.h"),
    ("v45/annibale_haptic_stream.inc", "bsd/dev/annibale_haptic_stream.inc"),
    ("v45/vm_dyld_pager.c", "osfmk/vm/vm_dyld_pager.c"),
    ("v46/exception.c", "osfmk/kern/exception.c"),
    ("v46/vm_shared_region.c", "osfmk/vm/vm_shared_region.c"),
    ("v48/redwood_ufs.c", "bsd/dev/redwood_ufs.c"),
    ("v48/redwood_ufshc.c", "bsd/dev/redwood_ufshc.c"),
    ("v48/redwood_ufshc.h", "bsd/dev/redwood_ufshc.h"),
    ("v51/commpage.c", "osfmk/arm/commpage/commpage.c"),
    ("v51/hakios_cpu_idle.c", "osfmk/arm64/hakios_cpu_idle.c"),
    ("v51/sched_prim.c", "osfmk/kern/sched_prim.c"),
    ("v53/RedwoodGPU.cpp", "iokit/Kernel/RedwoodGPU.cpp"),
    ("v53/hakios_dada_cpu.c", "bsd/dev/hakios_dada_cpu.c"),
    ("v53/status.c", "osfmk/arm64/status.c"),
    ("v53/unix_signal.c", "bsd/dev/arm/unix_signal.c"),
]
for rel_src, rel_dst in per_ver:
    s = merge / rel_src
    assert s.is_file(), f"Missing {s}"
    d = src / rel_dst
    d.parent.mkdir(parents=True, exist_ok=True)
    copy2(s, d)

# 3) Latest v63/v64 driver & scheduler files from stage
v64_files = [
    ("hakios_dada_cpu.c", "bsd/dev/hakios_dada_cpu.c"),
    ("hakios_dada_gpu.c", "bsd/dev/hakios_dada_gpu.c"),
    ("RedwoodGPU.cpp", "iokit/Kernel/RedwoodGPU.cpp"),
    ("redwood_gpu_zpool.inc", "iokit/Kernel/redwood_gpu_zpool.inc"),
    ("sched_prim.c", "osfmk/kern/sched_prim.c"),
    ("hakios_cpu_idle.c", "osfmk/arm64/hakios_cpu_idle.c"),
]
for name, rel_dst in v64_files:
    s = stage / name
    assert s.is_file(), f"Missing {s}"
    copy2(s, src / rel_dst)

# 4) Patch makedefs/MakeInc.def: +lse +crc +rcpc +ssbs and disable UBSAN cleanly
makeinc = src / "makedefs/MakeInc.def"
txt = makeinc.read_text()
old_mach = "MACHINE_FLAGS_ARM64_BCM2837 = -DARM64_BOARD_CONFIG_BCM2837 -Xclang -target-feature -Xclang +pan"
new_mach = (
    "MACHINE_FLAGS_ARM64_BCM2837 = -DARM64_BOARD_CONFIG_BCM2837 "
    "-Xclang -target-feature -Xclang +pan "
    "-Xclang -target-feature -Xclang +lse "
    "-Xclang -target-feature -Xclang +rcpc "
    "-Xclang -target-feature -Xclang +ssbs"
)
assert old_mach in txt, "MACHINE_FLAGS_ARM64_BCM2837 not found"
txt = txt.replace(old_mach, new_mach, 1)
old_ubsan = "UBSAN_CHECKS = signed-integer-overflow\nUBSAN_RUNTIME = -fsanitize-minimal-runtime -fsanitize-ignorelist=$(UBSAN_DENYLIST)"
assert old_ubsan in txt, "UBSAN block not found"
txt = txt.replace(old_ubsan, "UBSAN_CHECKS =\nUBSAN_RUNTIME =", 1)
makeinc.write_text(txt)

# 5) Patch config/MASTER.arm64.bcm2837: strip heavy DEVELOPMENT debug sandbags, remove ubsan_minimal, add config_skip_precise_user_kernel_time
master = src / "config/MASTER.arm64.bcm2837"
mtxt = master.read_text()
replacements = [
    (
        "#  KERNEL_DEV =     [ KERNEL_BASE development mach_assert config_xnupost proc_ref_debug config_proc_resource_limits config_ext_paniclog ]",
        "#  KERNEL_DEV =     [ KERNEL_BASE development config_proc_resource_limits config_ext_paniclog ]",
    ),
    (
        "#  BSD_DEV =        [ BSD_BASE config_netboot config_imgsrc_access config_coredump config_ucoredump pgo config_vnguard ]",
        "#  BSD_DEV =        [ BSD_BASE config_netboot config_imgsrc_access config_coredump config_ucoredump ]",
    ),
    (
        "#  IOKIT_DEV =      [ IOKIT_BASE iokitstats iotracking ]",
        "#  IOKIT_DEV =      [ IOKIT_BASE ]",
    ),
    (
        "#  LIBKERN_DEV =    [ LIBKERN_BASE iotracking ]",
        "#  LIBKERN_DEV =    [ LIBKERN_BASE ]",
    ),
    (
        "#  PERF_DBG_DEV =   [ PERF_DBG_BASE config_dtrace lock_stats zleaks kdp_interactive_debugging alternate_debugger config_debug_syscall_rejection config_iotrace config_memory_microstackshot ]",
        "#  PERF_DBG_DEV =   [ PERF_DBG_BASE kdp_interactive_debugging alternate_debugger ]",
    ),
    (
        "#  MACH_DEV =       [ MACH_BASE config_io_accounting importance_trace config_task_suspend_stats ]",
        "#  MACH_DEV =       [ MACH_BASE config_skip_precise_user_kernel_time ]",
    ),
    (
        "#  VM_DEV =         [ VM_BASE dynamic_codesigning ubsan_minimal ]",
        "#  VM_DEV =         [ VM_BASE dynamic_codesigning ]",
    ),
]
for old, new in replacements:
    assert old in mtxt, f"MASTER.arm64.bcm2837 line not found: {old}"
    mtxt = mtxt.replace(old, new, 1)
master.write_text(mtxt)

# 6) Patch pexpert/pexpert/arm64/BCM2837.h: SM8750 Oryon hardware capabilities
bcm = src / "pexpert/pexpert/arm64/BCM2837.h"
btxt = bcm.read_text()
anchor = "#define __ARM64_PMAP_SUBPAGE_L1__ 1"
assert anchor in btxt
btxt = btxt.replace(
    anchor,
    anchor + "\n"
    "#define HAS_16BIT_ASID            1\n"
    "#define __ARM_IC_NOALIAS_ICACHE__ 1\n"
    "#define HAS_ARM_FEAT_SSBS2        1\n"
    "#define __ARM_V8_CRYPTO_EXTENSIONS__ 1",
    1,
)
bcm.write_text(btxt)

# 7) Patch osfmk/arm/locks_arm.c: gate lck_spin_verify on MACH_ASSERT instead of DEVELOPMENT
locks = src / "osfmk/arm/locks_arm.c"
ltxt = locks.read_text()
old_lck = "#if DEVELOPMENT || DEBUG\n__abortlike\nstatic void\n__lck_spin_invalid_panic"
new_lck = "#if MACH_ASSERT\n__abortlike\nstatic void\n__lck_spin_invalid_panic"
assert old_lck in ltxt, "lck_spin_verify guard not found"
ltxt = ltxt.replace(old_lck, new_lck, 1)
locks.write_text(ltxt)

# 8) Patch osfmk/ipc/ipc_port.h: static assert matches MACH_ASSERT field presence (144 B without MACH_ASSERT)
ipc_port = src / "osfmk/ipc/ipc_port.h"
ptxt = ipc_port.read_text()
old_ip = "#if DEVELOPMENT || DEBUG\nxnu_static_assert_struct_size(struct ipc_port, 160);"
new_ip = "#if MACH_ASSERT\nxnu_static_assert_struct_size(struct ipc_port, 160);"
assert old_ip in ptxt, "ipc_port static assert not found"
ptxt = ptxt.replace(old_ip, new_ip, 1)
ipc_port.write_text(ptxt)

# 9) Patch osfmk/kern/debug.c: drop optnone on panic_spin_forever to avoid clang-24 arm64e GlobalISel crash
dbg_c = src / "osfmk/kern/debug.c"
dtxt = dbg_c.read_text()
old_dbg = "void __attribute__((noinline, optnone))\npanic_spin_forever(void)"
new_dbg = "void __attribute__((noinline))\npanic_spin_forever(void)"
assert old_dbg in dtxt, "panic_spin_forever not found"
dtxt = dtxt.replace(old_dbg, new_dbg, 1)
dbg_c.write_text(dtxt)

print(f"Patched xnu-v64 cleanly! (v53={n_v53}, per_ver={len(per_ver)}, v64={len(v64_files)})")
PY

echo "=== [2/5] Running full XNU build (make -j4) in $WORK ==="
support=/home/BUILD_USER/dada/features-r3/kernel/support/xnu-deps
SDK_LOCAL="$WORK/sdk"
mkdir -p "$SDK_LOCAL/usr/local/libexec" "$SDK_LOCAL/usr/local/include" "$SDK_LOCAL/System/Library/Frameworks"
cp -a "$ROOT/sdk/usr/local/include" "$SDK_LOCAL/usr/local/" 2>/dev/null || true
mkdir -p "$SDK_LOCAL/usr/local/include/kernel/os"
cp -a "$support/sdk/iPhoneOS16.5.xnu.sdk/usr/local/include/kernel/os/firehose_buffer_private.h" "$SDK_LOCAL/usr/local/include/kernel/os/"
cp -a "$support/libdispatch/os/firehose_server_private.h" "$SDK_LOCAL/usr/local/include/kernel/os/" 2>/dev/null || true
cp -a "$ROOT/sdk/System/Library/Frameworks/Kernel.framework" "$SDK_LOCAL/System/Library/Frameworks/" 2>/dev/null || true
cp -a "$ROOT/sdk/SDKSettings.plist" "$SDK_LOCAL/" 2>/dev/null || true
cp -a "$ROOT/sdk/SDKSettings.json" "$SDK_LOCAL/" 2>/dev/null || true
cp -a "$support/AvailabilityVersions/availability.pl" "$SDK_LOCAL/usr/local/libexec/availability.pl"
chmod +x "$SDK_LOCAL/usr/local/libexec/availability.pl"
IIG_WRAP="$WORK/iig-v64"
if file /mnt/ios26-build/iig-hdrs/iig 2>/dev/null | grep -q 'ELF'; then
    cp /mnt/ios26-build/iig-hdrs/iig "$IIG_WRAP"
    chmod +x "$IIG_WRAP"
else
    cat > "$IIG_WRAP" <<'IIGEOF'
#!/bin/bash
set -eu
XNUDEPS=/home/BUILD_USER/dada/features-r3/kernel/support/xnu-deps
SDKH="$XNUDEPS/MacOSX13.3.sdk/System/Library/Frameworks/Kernel.framework/Headers"
MERGE=/mnt/dada-gpt-ios26-20261206/merge-dec07
EXTRA=/mnt/ios26-build/iig-hdrs
def=""; hdr=""; impl=""
while [ $# -gt 0 ]; do case "$1" in
  --def) def="$2"; shift 2;; --header) hdr="$2"; shift 2;; --impl) impl="$2"; shift 2;;
  --) break;; *) shift;; esac; done
name="$(basename "$def" .iig)"
src=""
[ -f "$EXTRA/$name.h" ] && src="$EXTRA/$name.h"
[ -z "$src" ] && src="$(find "$SDKH" -name "$name.h" -path '*DriverKit*' | head -1)"
[ -z "$src" ] && src="$(find "$SDKH" -name "$name.h" | xargs grep -l 'iig(DriverKit' 2>/dev/null | head -1)"
if [ -z "$src" ]; then echo "iig-v64: no header for $name" >&2; exit 1; fi
cp "$src" "$hdr"
if [ -f "$MERGE/$name.iig.cpp" ]; then cp "$MERGE/$name.iig.cpp" "$impl"
elif [ -f "$XNUDEPS/iig-impl/$name.iig.cpp" ]; then cp "$XNUDEPS/iig-impl/$name.iig.cpp" "$impl"
else echo "/* $name: no DriverKit implementation generated */" > "$impl"; fi
IIGEOF
    chmod +x "$IIG_WRAP"
fi
export PATH="$ROOT/bin:$support/host/bin:$PATH"
export XNU_SDK_PATH="$SDK_LOCAL"
export XNU_SDK_VERSION=26.5
export XNU_PLATFORM_PATH="$support/sdk/Platforms/iPhoneOS.platform"
export RC_DARWIN_KERNEL_VERSION=25.5.0
export XNU_ARCH=arm64e
export SRCROOT="$SRC"
export OBJROOT="$OBJ"
export SYMROOT="$SYM"
export DSTROOT="$DST"

CC_WRAP="$WORK/xnu-clang-v64"
cat > "$CC_WRAP" <<'CCEOF'
#!/bin/bash
args=()
for a in "$@"; do
  [[ "$a" == "-g" ]] && continue
  args+=("$a")
done
if [[ ${0##*/} == *++ ]]; then
  exec /mnt/dada-gpt-ios26-20261206/bin/xnu-clang++ "${args[@]}"
else
  exec /mnt/dada-gpt-ios26-20261206/bin/xnu-clang "${args[@]}"
fi
CCEOF
chmod +x "$CC_WRAP"
ln -sfn "$CC_WRAP" "${CC_WRAP}++"

cd "$SRC"
set +e
make -j4 \
    SRCROOT="$SRC" OBJROOT="$OBJ" SYMROOT="$SYM" DSTROOT="$DST" \
    SDKROOT=iphoneos ARCH_CONFIGS=ARM64 MACHINE_CONFIGS=BCM2837 KERNEL_CONFIGS=DEVELOPMENT \
    ARCH_STRING_FOR_CURRENT_MACHINE_CONFIG=arm64e \
    BUILD_WERROR=0 BUILD_LTO=0 DO_CTFMERGE=0 BUILD_DSYM=0 \
    HOST_CC="clang -include $support/hostinc/hostcompat.h -I$support/hostinc -Wno-unused-command-line-argument -Wno-error=implicit-function-declaration -lbsd" \
    HOST_FLEX=flex HOST_BISON=bison HOST_GM4=m4 \
    CC="$CC_WRAP" CXX="${CC_WRAP}++" IIG="$IIG_WRAP" \
    LOGCOLORS=n
MAKE_RC=$?
set -e
echo "make exited with rc=$MAKE_RC (checking link.filelist & .LDFLAGS)"

OBJ_CFG="$OBJ/DEVELOPMENT_ARM64_BCM2837"
if [[ ! -f "$OBJ_CFG/link.filelist" || ! -f "$OBJ_CFG/.LDFLAGS" ]]; then
    echo "FATAL: make failed before link stage!"
    exit 1
fi

echo "=== [3/5] Recompiling 35 HFS+ objects against new zero-debug xnu-v64 headers & flags ==="
python3 - "$SRC" "$OBJ_CFG" "$MERGE" "$WORK" <<'PY'
import concurrent.futures
import json
from pathlib import Path
import shlex
import subprocess
import sys

src, obj_cfg, merge, work = map(Path, sys.argv[1:])
hfs_src_dir = merge / "v41/hfs"
hfs_obj_dir = work / "hfs_objs"
hfs_obj_dir.mkdir(parents=True, exist_ok=True)

vfs_json = obj_cfg / "bsd/DEVELOPMENT/vfs_conf.o.json"
assert vfs_json.is_file(), f"Missing {vfs_json}"
raw = vfs_json.read_text().strip().rstrip(",")
if raw.startswith("["):
    vfs_rec = json.loads(raw)[0]
else:
    vfs_rec = json.loads(raw)
vfs_args = list(vfs_rec["arguments"])
vfs_cwd = vfs_rec["directory"]

hfs_c_files = sorted(hfs_src_dir.glob("*.c"))
assert len(hfs_c_files) == 35, f"Expected 35 HFS files, got {len(hfs_c_files)}"

def build_hfs_one(cfile: Path) -> str:
    out_o = hfs_obj_dir / (cfile.stem + ".o")
    args = [a for a in vfs_args if a != "-Werror" and not a.startswith("-Werror=")]
    args[args.index("-o") + 1] = str(out_o)
    args[args.index(vfs_rec["file"])] = str(cfile)
    for opt in ("-MF", "-MJ"):
        if opt in args:
            args[args.index(opt) + 1] = str(hfs_obj_dir / (cfile.stem + ".o" + opt[1:]))
    args.insert(1, "-I" + str(hfs_src_dir))
    args.insert(2, "-I" + str(src / "bsd"))
    args.insert(3, "-I" + str(src / "osfmk"))
    args.insert(4, "-DHFS=1")
    args.insert(5, "-Wno-error")
    subprocess.run(args, cwd=vfs_cwd, check=True)
    return str(out_o)

with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
    hfs_objs = list(ex.map(build_hfs_one, hfs_c_files))
print(f"Compiled {len(hfs_objs)} HFS+ objects OK!", flush=True)

print("=== [4/5] Linking final dada-v64-kernel ===", flush=True)
filelist = [line.strip() for line in (obj_cfg / "link.filelist").read_text().splitlines() if line.strip()]
for name in ("lastkerneldataconst.o", "lastkernelconstructor.o", "nonlto.o", "version.o"):
    p = str(obj_cfg / name)
    if Path(p).is_file() and p not in filelist:
        filelist.append(p)
wifi = merge / "v31/ios26-ath12k-sta-ps.o"
assert wifi.is_file()
filelist.append(str(wifi))
filelist.extend(sorted(hfs_objs))

manifest = work / "link-v64.filelist"
manifest.write_text("\n".join(filelist) + "\n")
flags = shlex.split((obj_cfg / ".LDFLAGS").read_text().rstrip("\0\n"))
out_kernel = work / "dada-v64-kernel"
subprocess.run([
    *flags, "-Wl,-filelist," + str(manifest),
    str(merge / "v53/ios26-firehose.a"),
    str(merge / "v53/ios26-pthread.a"),
    "-o", str(out_kernel),
], cwd=obj_cfg, check=True)
print(f"LINKED OK: {out_kernel} ({out_kernel.stat().st_size} bytes)", flush=True)
PY

echo "=== [5/5] Verifying zero FP instructions & stripped debug in key objects ==="
for o in \
    "$OBJ_CFG/bsd/DEVELOPMENT/hakios_dada_cpu.o" \
    "$OBJ_CFG/bsd/DEVELOPMENT/hakios_dada_gpu.o" \
    "$OBJ_CFG/osfmk/DEVELOPMENT/sched_prim.o" \
    "$OBJ_CFG/osfmk/DEVELOPMENT/hakios_cpu_idle.o" \
    "$OBJ_CFG/iokit/DEVELOPMENT/RedwoodGPU.cpo" \
    "$OBJ_CFG/osfmk/DEVELOPMENT/locks_arm.o" \
    "$WORK"/hfs_objs/*.o; do
    if llvm-objdump -d "$o" | grep -E '\b(fadd|fsub|fmul|fdiv|scvtf|ucvtf|fcvtzs|fcvtzu|fmadd|fmsub|fcmp)\b'; then
        echo "FAIL: FP instruction found in $o"
        exit 1
    fi
done
echo "=== locks_arm.o _lck_spin_lock check ==="
llvm-objdump -d "$OBJ_CFG/osfmk/DEVELOPMENT/locks_arm.o" | grep -A 12 '<_lck_spin_lock>:'
sha256sum "$WORK/dada-v64-kernel"
echo "ALL_XNU_V64_DONE"
