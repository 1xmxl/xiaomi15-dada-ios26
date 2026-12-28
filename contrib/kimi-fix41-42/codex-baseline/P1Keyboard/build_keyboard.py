"""Reproduce only the InputUI override from 27q on the 27p boot baseline."""
import hashlib
import os
import plistlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'v97i-dsu-fixed'))
import patch_inputui_jetsam as patch
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory

apfs.open_image = RawApfsFile
BASE = patch.DEFAULT_BASE.with_name(patch.DEFAULT_BASE.name.replace('27h', '27p'))
DONOR = HERE.parent / 'ramdisks/audio21-fix27q.apfs'
OUT = HERE / 'audio21-fix27p-keyboard.apfs'


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def main():
    if digest(BASE) != '8c32293ec441b2b52ba030c4882ad59eaf7d9aa04b41c18d0f2a26d44e7b51c7':
        raise ValueError('27p mismatch')
    if digest(DONOR) != 'af726530c84fb84d7eb7558bc118dccc2bbb95e8d4bab94bb9ff5ab28341c837':
        raise ValueError('27q mismatch')
    label, base = inventory(BASE)
    key = patch.JETSAM_PATH
    original = base[key][3]
    donor = inventory(DONOR)[1][key][3]
    updated, changes = patch.patch_jetsam_bytes(original)
    print(*changes, sep='\n')
    if not changes or patch.patch_jetsam_bytes(updated) != (updated, []):
        raise ValueError('Expected an idempotent patch')
    expected = plistlib.loads(original)
    source = plistlib.loads(donor)
    for category in ('Daemon', 'Angel'):
        expected['Version4'][category]['Override'][patch.INPUTUI_LABEL] = (
            source['Version4'][category]['Override'][patch.INPUTUI_LABEL])
    if plistlib.loads(updated) != expected:
        raise ValueError('Unexpected plist changes')
    files = base.copy()
    files[key] = (*base[key][:3], updated)
    if not OUT.exists():
        with TemporaryDirectory(dir=HERE) as tmp:
            scratch = Path(tmp) / 'work'
            scratch.mkdir()
            candidate = Path(tmp) / OUT.name
            build_ramdisk(candidate, scratch, label, files, compress=True)
            if inventory(candidate) != (label, files):
                raise ValueError('Readback mismatch')
            os.link(candidate, OUT)
    if inventory(OUT) != (label, files):
        raise ValueError('Unexpected output')
    print('Verified', len(files), 'entries, sole modified file', key)
    print(digest(OUT), OUT.name)


if __name__ == '__main__':
    main()
