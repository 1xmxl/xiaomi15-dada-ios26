"""Pack matched Fastboot profiles and the native CPU/GPU diagnostics."""
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


work = Path('/mnt/ios26-build')
host = Path('/mnt/ios26-host')
rpc_fixed = '--rpc-fixed' in sys.argv[1:]
output = host / 'artifacts' / ('performance-rpc-fixed' if rpc_fixed else 'performance')
builder = work / 'sources/hakios-linux/userland/tools/apfs/mkapfs.py'
packer = work / 'sources/hakios-linux/base/xnuloader/mkpayload.py'
donor = work / 'mounts/redmagic-ram/root'
source = work / 'userland-gpu-probe-root'
sizes = {'software': 'root-software.apfs', 'normal': 'root.apfs',
         'diagnostic': 'root-workloads.apfs'}

desktop = (
    'loader_return_after=120 cpus=8 bootcpu=2 debug=0x8 rd=md0 ufs=2 '
    'fbwidth=1206 fbheight=2622 dadatouch=1 dadabuttons=1'
)
common = desktop + (
    ' dadagpu=6 dadagpu_keep=1 metal=1 metal_procs=backboardd dadascan=1 '
    'caenv=CA_DISABLE_FILTER_MERGING=1 caenv=CA_DISABLE_TILE_SHADERS=1 '
    'caenv=CA_DISABLE_INLINE_SDFS=1'
)
base_kernel = output / 'kernel-dada-control' if rpc_fixed else host / 'artifacts/diagnostic/kernel-dada-arm64e'
scanout_kernel = output / 'kernel-dada-scanout-sync' if rpc_fixed else host / 'artifacts/metal-candidate/kernel-dada-arm64e'
perf_kernel = output / 'kernel-dada-power-and-gpu'
profiles = (
    ('software-desktop', base_kernel, 'software', ''),
    ('gpu-control', base_kernel, 'normal', ''),
    ('gpu-scanout-sync', scanout_kernel, 'normal', ''),
    ('gpu-telemetry', perf_kernel, 'normal', ''),
    ('gpu-governor', perf_kernel, 'normal', 'dadacpu=3'),
    ('gpu-host-readonly-cache', perf_kernel, 'normal', 'gpu_host_ro_cache=1'),
    ('gpu-four-scanout-threads', perf_kernel, 'normal', 'fb_threads=4'),
    ('native-workloads', perf_kernel, 'diagnostic', ''),
)


def replace_text(path, content):
    temporary = path.with_suffix('.generated')
    temporary.write_text(content)
    temporary.replace(path)


def command(*args):
    subprocess.run([sys.executable, *map(str, args)], check=True)


def main():
    assert perf_kernel.is_file()
    for kind, image_name in sizes.items():
        with TemporaryDirectory(prefix='dada-perf-', dir=work) as directory:
            root = Path(directory) / 'root'
            shutil.copytree(source, root, symlinks=True, copy_function=os.link)
            rc = 'exec /sbin/launchd.ios\n'
            if kind != 'software':
                rc = '/redwood/bin/metal_props on RedwoodMetal NativeAdrenoMetalDevice\n' + rc
            replace_text(root / 'etc/rc', rc)
            jobs = '# Keep startup workloads separate from interactive measurements.\n'
            if kind == 'diagnostic':
                shutil.copy2(donor / 'bin/vktest', root / 'bin/vktest')
                bridge = root / 'share/gpu2'
                bridge.mkdir()
                (bridge / 'libvulkan_freedreno.dylib').symlink_to(
                    '../../lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib')
                jobs += (
                    'sleep 28\n'
                    '/redwood/bin/metal_caps\n'
                    '/redwood/bin/vktest\n'
                    'sleep 8\n'
                    '/redwood/bin/cpu_test 1\n'
                )
            replace_text(root / 'etc/rc.jobs', jobs)
            image = output / image_name
            staging = image.with_suffix('.apfs.building')
            command(builder, '-z', '--plain', 'fw', '-o', staging, f'redwood={root}')
            staging.replace(image)
    files = [*sizes.values(), perf_kernel.name]
    if rpc_fixed:
        files.extend((base_kernel.name, scanout_kernel.name))
    with (output / 'profiles.tsv').open('w') as table:
        table.write('file\tkernel\tramdisk\tboot_args\n')
        for name, kernel, root, argument in profiles:
            ramdisk = output / sizes[root]
            pathname = output / f'{name}.bin'
            boot_args = ((desktop if root == 'software' else common) + ' ' + argument).strip()
            command(packer, '-o', pathname, f'kernel={kernel}', f'ramdisk={ramdisk}',
                    '--cmdline', boot_args)
            assert pathname.stat().st_size < 63 * 1024 * 1024, pathname
            table.write(f'{pathname.name}\t{kernel}\t{ramdisk.name}\t{boot_args}\n')
            files.append(pathname.name)
    with (output / 'SHA256SUMS.txt').open('w') as sums:
        for name in files:
            with (output / name).open('rb') as file:
                digest = sha256()
                for chunk in iter(lambda: file.read(1024 * 1024), b''):
                    digest.update(chunk)
            sums.write(f'{digest.hexdigest()}  {name}\n')


if __name__ == '__main__':
    main()

