#!/usr/bin/env bash
set -euo pipefail

work=/mnt/ios26-build
host=/mnt/ios26-host
repo="$work/sources/hakios-linux"
userland="$work/userland-build"
toolchain="$work/toolchain"
output="$host/artifacts/performance-rpc-fixed"
kernel="$output/kernel-dada-xcall"
variant=${1:-var}
case "$variant" in
    var|persona|desktop|desktop-fb|desktop-fb120|aquarium|performance-batch|performance-governor|performance-sustained|gpu-governor|native-mesh|native-mesh-isolated|native-mesh-single-ring|native-mesh-latency|native-mesh-latency-fast-poll|native-mesh-present|triangle-display|triangle-drawable|audit-baseline|audit-cpu|audit-legacy-display|audit-home-launch|system-mesh-present|system-mesh-native|system-mesh-inventory|system-mesh-manual|system-mesh-register|system-mesh-deb) ;;
    *) printf 'Unknown DSU probe variant: %s\n' "$variant" >&2; exit 2 ;;
esac
build=$(mktemp -d "$work/dsu-repair.XXXXXX")
trap 'rm -rf -- "$build"' EXIT
export PATH="$toolchain/bin:$PATH"
export XNU_SDK_VERSION=26.0

patch -o "$build/init.c" "$repo/userland/userland/src/init.c" \
    < "$host/build/ios26-init-var-skeleton.patch"
if [[ "$variant" == system-mesh-present || "$variant" == system-mesh-register ]]; then
    python3 - "$build/init.c" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text()
anchor = '\tconfigure_vnodes();\n\trun_rc(in_image("/etc/rc"));'
assert source.count(anchor) == 1
source = source.replace(anchor, '''\tconfigure_vnodes();
	{
		static const char app[] = "/Applications/MeshPresent.app";
		struct stat st;
		int ok = stat(app, &st) == 0 || synthetic_dir(app);
		if (ok) {
			ok = bind_dir(in_image("/Applications/MeshPresent.app"), app);
		}
		check(ok, "expose MeshPresent under /Applications before launchd");
	}
	run_rc(in_image("/etc/rc"));''')
path.write_text(source)
PY
fi
"$userland/xnu-deps/host/bin/xnu-clang" -arch arm64e -Os -static -nostdlib \
    -ffreestanding -fno-stack-protector -fno-builtin -I"$userland/userland/libmini" \
    -Wl,-e,_start -Wl,-pagezero_size,0x100000000 -o "$build/init" "$build/init.c" \
    "$userland/userland/obj/mini.o" "$userland/userland/obj/start.o"
"$toolchain/darwin/bin/sigtool-codesign" -f -s - "$build/init"

# Both probes use the same installed DSU, kernel and data template.
cp -al "$work/userland-gpu-probe-root" "$build/root"
cp --remove-destination "$build/init" "$build/root/sbin/init"
rm -- "$build/root/etc/rc" "$build/root/etc/rc.jobs"
printf '# No foreground workloads during desktop startup.\n' > "$build/root/etc/rc.jobs"

if [[ "$variant" != var ]]; then
    python3 - "$build/root" "$work/dsu-lean-workspace/system" <<'PY'
from pathlib import Path
import plistlib
import sys

root, system = map(Path, sys.argv[1:])
template = root / 'etc/var.skel'
rows = template.read_text().splitlines()
seed_dir = root / 'var/keybags'
seed_dir.mkdir()
# Schema used by the public RedMagic startup template. Fresh data has no user entries.
seed = {
    'UsePersonaGenerationID': 1,
    'UsePersonaManifestVersion': 1,
    'UserPersonaDictionary': {},
}
(seed_dir / 'persona.kb').write_bytes(plistlib.dumps(seed, fmt=plistlib.FMT_BINARY))
assert not any('/private/var/keybags' in row for row in rows)
rows.extend((
    'd\t755\t0\t0\t/private/var/keybags',
    'f\t644\t0\t0\t/private/var/keybags/persona.kb\t/var/keybags/persona.kb',
))

zone_link = '/private/var/db/timezone/zoneinfo'
if not any(row.endswith('\t' + zone_link) for row in rows):
    assert (system / 'usr/share/zoneinfo.default/Etc/UTC').is_file()
    rows.append('l\t/usr/share/zoneinfo.default\t' + zone_link)
updated = template.with_suffix('.updated')
updated.write_text('\n'.join(rows) + '\n')
updated.replace(template)
PY
fi

packer="$repo/base/xnuloader/mkpayload.py"
apfs="$repo/userland/tools/apfs/mkapfs.py"
common='loader_return_after=150 cpus=8 bootcpu=2 debug=0x8 rd=md0 ufs=2 fbwidth=1206 fbheight=2622 dadatouch=1 dadabuttons=1'
graphics='dadagpu=6 dadagpu_keep=1 metal=1 metal_procs=backboardd dadascan=1 caenv=CA_DISABLE_FILTER_MERGING=1 caenv=CA_DISABLE_TILE_SHADERS=1 caenv=CA_DISABLE_INLINE_SDFS=1'
epoch=$(date +%s)
renderers=(software metal)
if [[ "$variant" == gpu-governor ]]; then
    kernel="$output/kernel-dada-governor-startup"
    renderers=(metal)
    common=${common/loader_return_after=150/loader_return_after=190}
    graphics="$graphics fb_hz=120 dadacpu=3 sample=0"
    donor="$work/mounts/redmagic-ram/root/bin"
    cp "$donor/mtltest" "$donor/vktest" "$build/root/bin/"
    mkdir -p "$build/root/share/gpu2"
    ln -s ../../lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib \
        "$build/root/share/gpu2/libvulkan_freedreno.dylib"
    cat > "$build/root/etc/rc.desktop-bench" <<'RC'
sleep 50
/redwood/bin/hello_dyn GOVERNOR_GPU_BEGIN
/redwood/bin/vktest
/redwood/bin/mtltest
sleep 42
/redwood/bin/vktest
/redwood/bin/mtltest
/redwood/bin/hello_dyn GOVERNOR_GPU_END
RC
fi
if [[ "$variant" == native-mesh* || "$variant" == triangle-drawable || ( "$variant" == audit-* && "$variant" != audit-home-launch ) ]]; then
    renderers=(metal)
    common=${common/loader_return_after=150/loader_return_after=210}
    graphics="$graphics fb_hz=120 sample=0"
    mesh="$host/build/native-mesh"
    "$userland/xnu-deps/host/bin/xnu-clang" -arch arm64e -Os -fobjc-arc \
        -isysroot "$toolchain/sdk/iPhoneOS26.5.sdk" -framework Foundation -framework Metal -framework QuartzCore \
        -o "$build/root/bin/metal_mesh" "$mesh/mesh.m"
    "$toolchain/darwin/bin/sigtool-codesign" -f -s - "$build/root/bin/metal_mesh"
    llvm-as-14 "$mesh/fragment.ll" -o "$build/mesh-fragment.bc"
    python3 "$mesh/repack.py" "$mesh/mesh.metallib" "$build/root/share/mesh.metallib" \
        --fragment "$build/mesh-fragment.bc"
    cat > "$build/root/etc/rc.desktop-bench" <<'RC'
sleep 65
/redwood/bin/metal_mesh /redwood/share/mesh.metallib
/redwood/bin/metal_mesh /redwood/share/mesh.metallib 8 45
/redwood/bin/hello_dyn MESH_TEST_END
RC
    if [[ "$variant" == native-mesh-isolated ]]; then
        common=${common/loader_return_after=210/loader_return_after=135}
        sed -i 's/^sleep 65$/sleep 8/' "$build/root/etc/rc.desktop-bench"
    elif [[ "$variant" == native-mesh-single-ring ]]; then
        graphics="$graphics dadagpu_preempt=0"
    elif [[ "$variant" == native-mesh-latency ]]; then
        kernel="$output/kernel-dada-gpu-latency"
        graphics="$graphics dadagpu_latency_stride=97"
    elif [[ "$variant" == native-mesh-latency-fast-poll ]]; then
        kernel="$output/kernel-dada-gpu-latency-fast-poll"
        graphics="$graphics dadagpu_latency_stride=97 dadagpu_preempt_poll_us=100"
    elif [[ "$variant" == native-mesh-present ]]; then
        kernel="$output/kernel-dada-gpu-latency"
        graphics="${graphics/metal_procs=backboardd/metal_procs=backboardd,MeshPresent} dadagpu_latency_stride=97"
        bash "$mesh/build_present_bundle.sh" "$work" "$host" "$build/root"
        cat > "$build/root/etc/rc.desktop-bench" <<'RC'
/redwood/bin/rwtouch wait 52 swipe 0.5 0.985 0.5 0.3 250 wait 10
/redwood/bin/hello_dyn MESH_PRESENT_OFFSCREEN_BEGIN
/redwood/bin/metal_mesh /redwood/share/mesh.metallib 8 8
/redwood/bin/hello_dyn MESH_PRESENT_OFFSCREEN_END
/redwood/bin/hello_dyn MESH_PRESENT_REGISTERING
/redwood/bin/mesh-launch
/redwood/bin/hello_dyn MESH_PRESENT_OPEN_RETURNED
RC
    fi
fi
if [[ "$variant" == audit-* && "$variant" != audit-home-launch ]]; then
    kernel="$output/kernel-dada-display-fence-audit"
    common="${common/loader_return_after=210/loader_return_after=240} touch_lat=1 cputop=10"
    graphics="${graphics/metal_procs=backboardd/metal_procs=backboardd,RedwoodTriangle,MeshPresent} dadagpu_latency_stride=97"
    if [[ "$variant" == audit-cpu ]]; then
        graphics="$graphics dadacpu=3"
    elif [[ "$variant" == audit-legacy-display ]]; then
        graphics=${graphics/ dadascan=1/}
    fi
    bash "$host/build/native-mesh/build_present_bundle.sh" "$work" "$host" "$build/root"
    cat > "$build/root/etc/rc.desktop-bench" <<'RC'
/redwood/bin/rwtouch wait 65 swipe 0.5 0.985 0.5 0.3 250 wait 8
/redwood/bin/hello_dyn AUDIT_FOREGROUND_BEGIN
/redwood/bin/mesh-launch --audit
/redwood/bin/hello_dyn AUDIT_FOREGROUND_END
/redwood/bin/rwtouch swipe 0.5 0.985 0.5 0.3 250 wait 4 swipe 0.85 0.5 0.15 0.5 300 wait 3 swipe 0.15 0.5 0.85 0.5 300 wait 3
/redwood/bin/hello_dyn AUDIT_OFFSCREEN_BEGIN
/redwood/bin/metal_mesh /redwood/share/mesh.metallib 8 25
/redwood/bin/hello_dyn AUDIT_OFFSCREEN_END
/redwood/bin/metal_mesh /redwood/share/mesh.metallib --drawable
/redwood/bin/hello_dyn AUDIT_DRAWABLE_END
/redwood/bin/mesh-launch
/redwood/bin/hello_dyn AUDIT_SCRIPT_END
RC
fi
if [[ "$variant" == system-mesh-present || "$variant" == system-mesh-native || "$variant" == system-mesh-inventory ]]; then
    renderers=(metal)
    kernel="$output/kernel-dada-display-fence-audit"
    common="${common/loader_return_after=150/loader_return_after=175} touch_lat=1 cputop=10"
    graphics="${graphics/metal_procs=backboardd/metal_procs=backboardd,MeshPresent} fb_hz=120 sample=0 dadagpu_latency_stride=97"
    graphics=${graphics/ dadascan=1/}
    mesh="$host/build/native-mesh"
    if [[ "$variant" == system-mesh-native || "$variant" == system-mesh-inventory ]]; then
        bash "$mesh/build_present_bundle.sh" "$work" "$host" "$build/root" launch-only
    else
        llvm-as-14 "$mesh/fragment.ll" -o "$build/mesh-fragment.bc"
        python3 "$mesh/repack.py" "$mesh/mesh.metallib" "$build/root/share/mesh.metallib" \
            --fragment "$build/mesh-fragment.bc"
        bash "$mesh/build_present_bundle.sh" "$work" "$host" "$build/root"
    fi
    cat > "$build/root/etc/rc.desktop-bench" <<'RC'
/redwood/bin/rwtouch wait 65 swipe 0.5 0.985 0.5 0.3 250 wait 13
/redwood/bin/mesh-launch --system-mesh
sleep 36
/redwood/bin/hello_dyn SYSTEM_MESH_STAGE_END
RC
    if [[ "$variant" == system-mesh-inventory ]]; then
        cat > "$build/root/etc/rc.desktop-bench" <<'RC'
/redwood/bin/rwtouch wait 60 swipe 0.5 0.985 0.5 0.3 250 wait 12
/redwood/bin/mesh-launch --inventory
/redwood/bin/mesh-launch --system-settings
/redwood/bin/mesh-launch --system-mesh
/redwood/bin/hello_dyn SYSTEM_MESH_INVENTORY_END
RC
    fi
fi
if [[ "$variant" == system-mesh-manual || "$variant" == system-mesh-register || "$variant" == system-mesh-deb ]]; then
    renderers=(metal)
    kernel="$output/kernel-dada-display-fence-audit"
    common="${common/loader_return_after=150/loader_return_after=300} touch_lat=1 cputop=10"
    graphics="${graphics/metal_procs=backboardd/metal_procs=backboardd,MeshPresent} fb_hz=120 sample=0 dadagpu_latency_stride=97"
    graphics=${graphics/ dadascan=1/}
fi
if [[ "$variant" == system-mesh-deb ]]; then
    python3 "$host/build/native-mesh/stage_mesh_deb_trial.py" "$output/mesh-deb-trial" "$build/root"
fi
if [[ "$variant" == system-mesh-register ]]; then
    mesh="$host/build/native-mesh"
    "$userland/xnu-deps/host/bin/xnu-clang" -arch arm64e -Os -fobjc-arc \
        -isysroot "$toolchain/sdk/iPhoneOS26.5.sdk" -framework Foundation \
        -o "$build/mesh-register" "$mesh/register_present.m"
    "$toolchain/darwin/bin/sigtool-codesign" -f -s - -i com.dada.mesh-register \
        --entitlements "$mesh/register-present-entitlements.plist" "$build/mesh-register"
    python3 "$mesh/stage_mesh_registration.py" "$host" "$build/root" "$build/mesh-register"
fi
if [[ "$variant" == audit-home-launch ]]; then
    renderers=(metal)
    kernel="$output/kernel-dada-display-fence-audit"
    common="${common/loader_return_after=150/loader_return_after=145} touch_lat=1"
    graphics="${graphics/ dadascan=1/} fb_hz=120 sample=0"
    cat > "$build/root/etc/rc.desktop-bench" <<'RC'
/redwood/bin/rwtouch wait 65 swipe 0.5 0.985 0.5 0.3 250 wait 14
/redwood/bin/hello_dyn AUDIT_SETTINGS_TAP_BEGIN
/redwood/bin/rwtouch tap 0.836 0.139 wait 8
/redwood/bin/hello_dyn AUDIT_SETTINGS_TAP_END
RC
fi
if [[ "$variant" == triangle-drawable ]]; then
    kernel="$output/kernel-dada-gpu-latency"
    common="${common/loader_return_after=210/loader_return_after=175} touch_lat=1 cputop=10"
    graphics="${graphics/metal_procs=backboardd/metal_procs=backboardd,RedwoodTriangle,metal_mesh} dadagpu_latency_stride=97"
    bash "$host/build/native-mesh/build_present_bundle.sh" "$work" "$host" "$build/root" launch-only
    cat > "$build/root/etc/rc.desktop-bench" <<'RC'
/redwood/bin/rwtouch wait 65 swipe 0.5 0.985 0.5 0.3 250 wait 8
/redwood/bin/mesh-launch --triangle
sleep 15
/redwood/bin/hello_dyn MESH_DRAWABLE_APP_CONTROL_END
/redwood/bin/metal_mesh /redwood/share/mesh.metallib --drawable
/redwood/bin/hello_dyn MESH_DRAWABLE_SCRIPT_END
RC
fi
if [[ "$variant" == triangle-display ]]; then
    renderers=(metal)
    kernel="$output/kernel-dada-gpu-latency"
    common=${common/loader_return_after=150/loader_return_after=150 touch_lat=1}
    graphics="${graphics/metal_procs=backboardd/metal_procs=backboardd,RedwoodTriangle} fb_hz=120 sample=0 dadagpu_latency_stride=97"
    cat > "$build/root/etc/rc.desktop-bench" <<'RC'
/redwood/bin/rwtouch wait 65 swipe 0.5 0.985 0.5 0.3 250 wait 8
/redwood/bin/hello_dyn TRIANGLE_DISPLAY_BEGIN
/redwood/bin/battery_test open redwoodtriangle://
sleep 37
/redwood/bin/hello_dyn TRIANGLE_DISPLAY_END
/redwood/bin/hello_dyn TRIANGLE_LAYER_BEGIN
/Applications/RedwoodTriangle.app/RedwoodTriangle --layer
/redwood/bin/hello_dyn TRIANGLE_LAYER_END
RC
fi
if [[ "$variant" == desktop* || "$variant" == performance-* ]]; then
    renderers=(metal)
    common=${common/loader_return_after=150/loader_return_after=210}
    common="$common touch_lat=1"
    cat > "$build/root/etc/rc.desktop-bench" <<'RC'
# The application list stays unchanged during the scripted display test.
/redwood/bin/rwtouch wait 50 swipe 0.5 0.985 0.5 0.3 250 wait 35
/redwood/bin/rwtouch swipe 0.85 0.5 0.15 0.5 300 wait 2 swipe 0.15 0.5 0.85 0.5 300 wait 2 swipe 0.85 0.5 0.15 0.5 300 wait 2 swipe 0.15 0.5 0.85 0.5 300 wait 4
/redwood/bin/rwtouch swipe 0.5 0.32 0.5 0.66 300 wait 4 swipe 0.5 0.994 0.5 0.44 250 wait 4 swipe 0.94 0.01 0.94 0.48 300 wait 4 swipe 0.5 0.994 0.5 0.45 250
/redwood/bin/hello_dyn DESKTOP_BENCH_END
RC
fi
if [[ "$variant" == desktop-fb* || "$variant" == aquarium ]]; then
    graphics=${graphics/ dadascan=1/}
fi
if [[ "$variant" == desktop-fb120 ]]; then
    graphics="$graphics fb_hz=120"
fi
if [[ "$variant" == performance-* ]]; then
    graphics="$graphics fb_hz=120"
    donor="$work/mounts/redmagic-ram/root/bin"
    cp "$donor/mtltest" "$donor/vktest" "$build/root/bin/"
    mkdir -p "$build/root/share/gpu2"
    ln -s ../../lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib \
        "$build/root/share/gpu2/libvulkan_freedreno.dylib"
    if [[ "$variant" == performance-sustained ]]; then
        common=${common/loader_return_after=210/loader_return_after=720}
        cat > "$build/bench_time.c" <<'C'
#include <spawn.h>
#include <errno.h>
#include <stdio.h>
#include <sys/wait.h>
#include <time.h>

extern char **environ;

int main(int argc, char **argv)
{
    struct timespec before, after;
    pid_t child;
    int status, error;

    if (argc < 3 || clock_gettime(CLOCK_MONOTONIC, &before))
        return 2;
    error = posix_spawn(&child, argv[2], NULL, NULL, argv + 2, environ);
    if (error) {
        printf("BENCH_TIME %s spawn_error=%d\n", argv[1], error);
        return 2;
    }
    while (waitpid(child, &status, 0) < 0) {
        if (errno != EINTR)
            return 2;
    }
    if (clock_gettime(CLOCK_MONOTONIC, &after))
        return 2;
    double ms = (after.tv_sec - before.tv_sec) * 1000.0 +
        (after.tv_nsec - before.tv_nsec) / 1000000.0;
    error = WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
    printf("BENCH_TIME %s %.3f ms exit=%d\n", argv[1], ms, error);
    return error;
}
C
        "$userland/xnu-deps/host/bin/xnu-clang" -arch arm64e -Os \
            -isysroot "$toolchain/sdk/iPhoneOS26.5.sdk" -o "$build/root/bin/bench_time" "$build/bench_time.c"
        "$toolchain/darwin/bin/sigtool-codesign" -f -s - "$build/root/bin/bench_time"
        for sample in $(seq 1 12); do
            printf '/redwood/bin/hello_dyn SUSTAINED_BEGIN_%02d\n' "$sample"
            printf '%s\n' '/redwood/bin/rwtouch swipe 0.85 0.5 0.15 0.5 300 wait 2 swipe 0.15 0.5 0.85 0.5 300 wait 2 swipe 0.85 0.5 0.15 0.5 300 wait 2 swipe 0.15 0.5 0.85 0.5 300 wait 4'
            if [[ "$sample" == 1 || "$sample" == 6 || "$sample" == 12 ]]; then
                printf '/redwood/bin/bench_time vulkan_%02d /redwood/bin/vktest\n' "$sample"
                printf '/redwood/bin/bench_time metal_%02d /redwood/bin/mtltest\n' "$sample"
            fi
            printf '/redwood/bin/hello_dyn SUSTAINED_END_%02d\n' "$sample"
            printf 'sleep 32\n'
        done >> "$build/root/etc/rc.desktop-bench"
    else
        cat >> "$build/root/etc/rc.desktop-bench" <<'RC'
/redwood/bin/hello_dyn DESKTOP_WARM_BEGIN
/redwood/bin/rwtouch swipe 0.5 0.32 0.5 0.66 300 wait 4 swipe 0.5 0.994 0.5 0.44 250 wait 4 swipe 0.94 0.01 0.94 0.48 300 wait 4 swipe 0.5 0.994 0.5 0.45 250
/redwood/bin/hello_dyn DESKTOP_WARM_END
sleep 6
/redwood/bin/hello_dyn GPU_CHECK_BEGIN
/redwood/bin/mtltest
/redwood/bin/vktest
/redwood/bin/hello_dyn GPU_CHECK_END
RC
    fi
fi
if [[ "$variant" == performance-governor ]]; then
    graphics="$graphics dadacpu=3"
fi
if [[ "$variant" == aquarium ]]; then
    renderers=(metal)
    common=${common/loader_return_after=150/loader_return_after=200}
    cp "$work/out/darkhttpd/darkhttpd" "$build/root/bin/darkhttpd"
    mkdir -p "$build/root/share/aquarium"
    cp -a "$host/artifacts/performance/webgl-aquarium/." "$build/root/share/aquarium/"
    cat > "$build/root/etc/rc.desktop-bench" <<'RC'
/redwood/bin/darkhttpd /redwood/share/aquarium --addr 127.0.0.1 --port 8080 --no-listing &
/redwood/bin/rwtouch wait 50 swipe 0.5 0.985 0.5 0.3 250 wait 12
/redwood/bin/battery_test open http://127.0.0.1:8080/aquarium/aquarium.html?numFish=100
/redwood/bin/rwtouch wait 65
/redwood/bin/battery_test open http://127.0.0.1:8080/aquarium/aquarium.html?numFish=500
RC
fi

payloads=()
for renderer in "${renderers[@]}"; do
    args="$common epoch=$epoch"
    if [[ "$renderer" == metal ]]; then
        printf '/redwood/bin/metal_props on RedwoodMetal NativeAdrenoMetalDevice\n' > "$build/root/etc/rc"
        args="$args $graphics"
    else
        : > "$build/root/etc/rc"
    fi
    if [[ "$variant" == native-mesh-isolated ]]; then
        cat "$build/root/etc/rc.desktop-bench" >> "$build/root/etc/rc"
    elif [[ "$variant" == system-mesh-register ]]; then
        # In DSU mode launchd reads the installed system volume's job directory.
        printf '/redwood/sbin/init /redwood/etc/rc.mesh-registration &\n' >> "$build/root/etc/rc"
    elif [[ "$variant" == system-mesh-deb ]]; then
        printf '/redwood/sbin/init /redwood/etc/rc.mesh-deb &\n' >> "$build/root/etc/rc"
    elif [[ -f "$build/root/etc/rc.desktop-bench" ]]; then
        printf '/redwood/sbin/init /redwood/etc/rc.desktop-bench &\n' >> "$build/root/etc/rc"
    fi
    if [[ "$variant" == native-mesh-isolated ]]; then
        printf 'sleep 150\n' >> "$build/root/etc/rc"
    else
        printf 'exec /sbin/launchd.ios\n' >> "$build/root/etc/rc"
    fi
    python3 "$apfs" -z --plain fw -o "$build/root-$renderer.apfs" "redwood=$build/root"
    payload="$variant-repair-$renderer-xcall.bin"
    python3 "$packer" -o "$build/$payload" \
        "kernel=$kernel" "ramdisk=$build/root-$renderer.apfs" --cmdline "$args"
    test "$(stat -c %s "$build/$payload")" -lt "$((63 * 1024 * 1024))"
    cp "$build/$payload" "$output/$payload.building"
    mv "$output/$payload.building" "$output/$payload"
    payloads+=("$payload")
done

cd "$output"
sha256sum "${payloads[@]}" > "SHA256-$variant-repair.txt"
cat "SHA256-$variant-repair.txt"
