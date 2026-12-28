"""Build the isolated rear-camera candidate using the two archived images."""
import hashlib
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'v97i-dsu-fixed'))
import patch_camera_m2_userland_v3 as cam

BASE_SHA = '8c32293ec441b2b52ba030c4882ad59eaf7d9aa04b41c18d0f2a26d44e7b51c7'
DONOR_SHA = '8af7c1908c47d6c28799396e062aa306631818a185f478503fde24853432691d'
TABLES = {
    '/fw/camera-ovx9100-sunny-mode24.tab': 20696,
    '/fw/camera-ovx9100-ofilm-mode24.tab': 20696,
    '/fw/camera-ov32b40-front-mode5.tab': 9656,
}


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read(version, expected):
    p = cam.DEFAULT_BASE.with_name(cam.DEFAULT_BASE.name.replace('27h', version))
    if digest(p) != expected:
        raise ValueError(f'Unexpected {version} input')
    return cam.inventory(p)


def main():
    out = HERE / 'audio21-fix27p-camera.apfs'
    label, base = read('27p', BASE_SHA)
    _, donor = read('30e', DONOR_SHA)
    files = base.copy()
    for key, size in {**TABLES, cam.MEDIA_DYLIB: 205152}.items():
        if key in base or len(donor[key][3]) != size:
            raise ValueError(key)
        files[key] = donor[key]
    key = cam.INJECT_CONF
    raw = base[key][3]
    updated, removed, added = cam.patch_inject_conf(raw)
    old = f'{cam.LEGACY_TORCH_LIB} cameracaptured'
    if removed != [old] or added != [cam.MEDIA_ENTRY] or updated != donor[key][3]:
        raise ValueError('Unexpected camera target')
    if updated != cam.patch_inject_conf(updated)[0]:
        raise ValueError('Not idempotent')
    files[key] = (*base[key][:3], updated)
    changed = {k for k in files if files[k] != base.get(k)}
    if changed != set(TABLES) | {cam.MEDIA_DYLIB, key}:
        raise ValueError(changed)
    if not out.exists():
        with TemporaryDirectory(dir=HERE) as temp:
            scratch = Path(temp) / 'work'
            scratch.mkdir()
            candidate = Path(temp) / out.name
            cam.build_ramdisk(candidate, scratch, label, files, compress=True)
            if cam.inventory(candidate) != (label, files):
                raise ValueError('APFS readback failed')
            os.link(candidate, out)
    if cam.inventory(out) != (label, files):
        raise ValueError('Published image differs from expected inventory')
    print(digest(out), out.name)
    print('Verified entries', len(files), 'inject bytes', len(updated))
    print(*sorted(changed), sep='\n')


if __name__ == '__main__':
    main()
