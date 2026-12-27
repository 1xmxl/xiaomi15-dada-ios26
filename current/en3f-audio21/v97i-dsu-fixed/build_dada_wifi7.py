"""Build the Dada QCC2072 station module from the pinned v97i cache and v31 overlay."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
V31 = ROOT.parent / 'wifi'
ORIGINAL = ROOT / 'toolchain/ios26-ath12k-sta-ps.o'


def prepare(cache, work):
    source, = cache.glob('wifi-build.*/xnu-deps/build/ath12k')
    driver = work / 'gen/ath12k-src'
    stack = work / 'ath12kwifi'
    for folder in ('gen/ath12k-src', 'gen/pinned', 'ath12kwifi', 'obj'):
        shutil.copytree(source / folder, work / folder, symlinks=folder == 'gen/pinned')
    for destination in (driver / 'wmi.c', driver / 'pci.c', stack / 'shim/src/lx_rt.c', stack / 'src/nw_sta.c'):
        destination.write_text((V31 / destination.name).read_text())
    subprocess.run(['git', 'apply', HERE / 'dada_wifi7.patch'], cwd=work, check=True)
    return source


def compile_flags(work):
    stack = work / 'ath12kwifi'
    driver = work / 'gen/ath12k-src'
    flags = ['-std=gnu11', '-DCONFIG_ATH12K_DEBUG', '-include', 'lx_pci.h',
             '-Wno-incompatible-pointer-types-discards-qualifiers', '-Wno-unused-value',
             '-Wno-gnu-variable-sized-type-not-at-end', '-Wno-pointer-sign']
    for folder in (stack / 'shim/include', stack / 'include', work / 'gen/pinned',
                   stack / 'src', driver, driver / 'wifi7'):
        flags.extend(['-I', folder])
    return flags


def build(work, source):
    tools = source.parents[1] / 'host/bin'
    clang = tools / 'clang'
    resource = Path(subprocess.check_output([clang, '-print-resource-dir'], text=True).strip())
    stack = work / 'ath12kwifi'
    driver = work / 'gen/ath12k-src'
    flags = [clang, '-target', 'arm64e-apple-ios16.5', '-mkernel', '-mgeneral-regs-only',
             '-fno-builtin', '-fno-common', '-ffreestanding', '-fno-strict-aliasing', '-nostdinc',
             '-isystem', stack / 'shim/libc', '-isystem', resource / 'include', '-O2', '-g0',
             *compile_flags(work)]
    objects = sorted((work / 'obj').glob('*.o'))
    # The object list selects the PCI transport. Rebuild every ath12k consumer of the RX layout.
    inputs = {'nw_sta': stack / 'src/nw_sta.c', 'lx_rt': stack / 'shim/src/lx_rt.c'}
    for obj in objects:
        if obj.stem.startswith('ath12k_'):
            name = obj.stem.removeprefix('ath12k_').replace('wifi7_', 'wifi7/')
            inputs[obj.stem] = driver / (name + '.c')

    def compile_one(pair):
        name, path = pair
        subprocess.run([*flags, '-c', path, '-o', work / 'obj' / (name + '.o')], check=True)

    with ThreadPoolExecutor(max_workers=6) as executor:
        list(executor.map(compile_one, inputs.items()))
    linker = [tools / 'ld64', '-r', '-arch', 'arm64e']
    full = work / 'wifi-unexported.o'
    result = work / 'ios26-ath12k-wifi7.o'
    subprocess.run([*linker, *objects, '-o', full], check=True)
    subprocess.run([*linker, '-exported_symbols_list', source / 'out/exported.txt', full, '-o', result], check=True)
    for option in ('--defined-only', '--undefined-only'):
        def symbols(path):
            data = subprocess.check_output([tools / 'nm', '-g', '-j', option, path], text=True)
            return set(data.splitlines())
        expected, actual = symbols(ORIGINAL), symbols(result)
        if actual != expected:
            raise ValueError(f'{option} mismatch: {sorted(expected ^ actual)}')
        print(option, len(actual), 'match v31')
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('cache', type=Path)
    parser.add_argument('--output', type=Path, default=OUT / 'ios26-ath12k-wifi7.o')
    args = parser.parse_args()
    with TemporaryDirectory(prefix='dada-ath12k-') as directory:
        work = Path(directory)
        source = prepare(args.cache.resolve(), work)
        result = build(work, source)
        with NamedTemporaryFile(dir=args.output.parent, delete=False) as stream:
            temp = Path(stream.name)
        try:
            shutil.copyfile(result, temp)
            temp.replace(args.output)
        finally:
            temp.unlink(missing_ok=True)
        print(args.output, sha256(result.read_bytes()).hexdigest())


if __name__ == '__main__':
    main()
