"""Build the CPU and Turnip changes on the project's Linux build VM."""

import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess


ROOT = Path("/mnt/ios26-build")
WORK = ROOT / "dada-v69-performance"
KERNEL = ROOT / "dada-v68"
XNU = ROOT / "xnu-v64/obj/DEVELOPMENT_ARM64_BCM2837"
MESA = ROOT / "mesa-v67/ios"
NINJA = "/home/BUILD_USER/.local/bin/ninja"


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected one match for {old!r}")
    return text.replace(old, new, 1)


def build_kernel():
    source = WORK / "locore.s"
    original = (KERNEL / source.name).read_text()
    old = """	// Adapted from iola1999's K90 clock trap. Dada keeps its native timebase.
	stp		x1, x2, [sp, #-16]!
	mrs		x1, ESR_EL1
	mov		w2, #0x56000000
	add		w2, w2, #0x80
	cmp		x1, x2
	b.ne		Ldada_time_slow
	cmn		w16, #-MACH_ARM_TRAP_ABSTIME
	b.eq		Ldada_time_candidate
	cmn		w16, #-MACH_ARM_TRAP_CONTTIME
	b.ne		Ldada_time_slow
Ldada_time_candidate:
"""
    new = """	// Screen the trap number before storing registers or reading exception state.
	cmn		w16, #-MACH_ARM_TRAP_ABSTIME
	b.eq		Ldada_time_candidate
	cmn		w16, #-MACH_ARM_TRAP_CONTTIME
	b.ne		Ldada_normal_sync
Ldada_time_candidate:
	stp		x1, x2, [sp, #-16]!
	mrs		x1, ESR_EL1
	mov		w2, #0x56000000
	add		w2, w2, #0x80
	cmp		x1, x2
	b.ne		Ldada_time_slow
"""
    changed = replace_once(original, old, new)
    changed = replace_once(
        changed,
        "Ldada_time_slow:\n\tldp\t\tx1, x2, [sp], #16\n#endif\n",
        "Ldada_time_slow:\n\tldp\t\tx1, x2, [sp], #16\nLdada_normal_sync:\n#endif\n",
    )
    source.write_text(changed)
    obj = WORK / "locore.o"
    record = json.loads((XNU / "osfmk/DEVELOPMENT/locore.o.json").read_text().strip().rstrip(","))
    args = record["arguments"]
    args[0] = "/usr/bin/clang-21"
    args[1:1] = ["-DDADA_CPU_BASE_TIMEBASE=88", "-iquote", str(ROOT / "xnu-v64/src/osfmk/arm64")]
    args[args.index(record["file"])] = str(source)
    args[args.index("-o") + 1] = str(obj)
    for flag in ("-MF", "-MJ"):
        if flag in args:
            args[args.index(flag) + 1] = str(obj) + flag
    subprocess.run(args, cwd=record["directory"], check=True)

    link_list = WORK / "link.filelist"
    link_list.write_text(replace_once(
        (KERNEL / "link.filelist").read_text(),
        str(KERNEL / "locore.o") + "\n",
        str(obj) + "\n",
    ))
    flags = shlex.split((XNU / ".LDFLAGS").read_text().strip("\x00\n"))
    libraries = Path("/mnt/dada-gpt-ios26-20261206/merge-dec07/v53")
    subprocess.run([
        *flags, f"-Wl,-filelist,{link_list}",
        str(libraries / "ios26-firehose.a"), str(libraries / "ios26-pthread.a"),
        "-o", str(WORK / "dada-v69-kernel"),
    ], cwd=XNU, env={**os.environ, "DADA_XNU_CLANG": "/usr/bin/clang-21"}, check=True)


def patch_timeline(text):
    # An infinite WAIT_ANY is the completion thread's usual wait. The selected
    # point will be checked by the blocking call. Other timelines are still
    # scanned before sleeping, and finite waits keep their immediate probes.
    old = """            VkResult gc = vk_sync_timeline_gc_locked(device, state, false);
"""
    new = """            if (!cand_point && abs_timeout_ns == UINT64_MAX &&
                state->highest_past < wait_value &&
                !list_is_empty(&state->pending_points)) {
               struct vk_sync_timeline_point *pt = vk_sync_timeline_first_point(state);
               vk_sync_timeline_ref_point_locked(pt);
               cand_state = state;
               cand_point = pt;
               cand_value = wait_value;
               mtx_unlock(&state->mutex);
               continue;
            }
            VkResult gc = state->highest_past >= wait_value ? VK_SUCCESS :
               vk_sync_timeline_gc_locked(device, state, false);
"""
    text = replace_once(text, old, new)
    old = """         bool reached = false;
         if (r == VK_SUCCESS) {
            vk_sync_timeline_unref_point_locked(device, cand_state, cand_point);
            r = vk_sync_timeline_gc_locked(device, cand_state, false);
            reached = (r == VK_SUCCESS && cand_state->highest_past >= cand_value);
         } else {
            vk_sync_timeline_unref_point_locked(device, cand_state, cand_point);
         }
"""
    new = """         /* The successful wait already proved that the head point completed.
          * Our reference keeps it alive if another waiter retired it first. */
         if (r == VK_SUCCESS)
            vk_sync_timeline_complete_point_locked(device, cand_state, cand_point);
         bool reached = r == VK_SUCCESS && cand_state->highest_past >= cand_value;
         vk_sync_timeline_unref_point_locked(device, cand_state, cand_point);
"""
    return replace_once(text, old, new)


def build_turnip():
    timeline = "src/vulkan/runtime/libvulkan_lite_runtime.a.p/vk_sync_timeline.c.o"
    darwin = "src/freedreno/vulkan/libvulkan_freedreno.dylib.p/tu_knl_darwin.cc.o"
    patched = {}
    for obj_path, patch in (
        (timeline, patch_timeline),
        (darwin, lambda text: replace_once(
            text, '"TU_DADA_SKIP_EMPTY_RETIREMENT", false', '"TU_DADA_SKIP_EMPTY_RETIREMENT", true')),
    ):
        line = subprocess.check_output([NINJA, "-t", "commands", obj_path], cwd=MESA, text=True).splitlines()[-1]
        args = shlex.split(line)
        assert args[args.index("-o") + 1] == obj_path
        input_path = Path(args[args.index("-c") + 1])
        source = WORK / input_path.name
        source.write_text(patch((MESA / input_path).read_text()))
        obj = WORK / Path(obj_path).name
        args[1:1] = ["-iquote", str((MESA / input_path).resolve().parent)]
        args[args.index("-c") + 1] = str(source)
        args[args.index("-o") + 1] = str(obj)
        for flag in ("-MF", "-MQ", "-MT"):
            if flag in args:
                args[args.index(flag) + 1] = str(obj) + (".d" if flag == "-MF" else "")
        subprocess.run(args, cwd=MESA, check=True)
        patched[obj_path] = obj

    archive_path = "src/vulkan/runtime/libvulkan_lite_runtime.a"
    archive = WORK / Path(archive_path).name
    shutil.copy2(MESA / archive_path, archive)
    subprocess.run(["/usr/bin/llvm-ar-14", "rD", str(archive), str(patched[timeline])], check=True)

    target = "src/freedreno/vulkan/libvulkan_freedreno.dylib"
    line = subprocess.check_output([NINJA, "-t", "commands", target], cwd=MESA, text=True).splitlines()[-1]
    args = shlex.split(line)
    assert args[args.index("-o") + 1] == target
    args[args.index("-o") + 1] = str(WORK / "libvulkan_freedreno.unsigned")
    for old_path, new_path in ((archive_path, archive), (darwin, patched[darwin])):
        assert args.count(old_path) >= 1
        args = [str(new_path) if arg == old_path else arg for arg in args]
    args[args.index("-Wl,-install_name,@rpath/libvulkan_freedreno.dylib")] = (
        "-Wl,-install_name,/usr/lib/libvulkan_freedreno.dylib")
    args += ["-Wl,-no_fixup_chains", "-Wl,-not_for_dyld_shared_cache", "-Wl,-adhoc_codesign"]
    subprocess.run(args, cwd=MESA, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("component", choices=["kernel", "turnip"])
    action = parser.parse_args().component
    if action == "kernel":
        build_kernel()
    else:
        build_turnip()
