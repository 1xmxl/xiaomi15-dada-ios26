"""Build fix42 kernel = fix41 + P1Cellular unconditional IPA UL batch flush.

Preserves fix41 untouched. Adds ONLY patch_ipa_flush_only() from
build_fix33c_ipa_flush_kernel.py to bsd/dev/hakios_ipa_v55.c.
"""
import difflib
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_fix41_kernel as f41  # noqa: E402
from build_fix33c_ipa_flush_kernel import patch_ipa_flush_only  # noqa: E402

KERNEL_OUT = f41.OUT / 'xnu-dada-v97i-cell-en3f-fix42.macho'
XNUP_OUT = f41.OUT / 'kernel-stage-cell-en3f-fix42.xnup'


def main():
    f41.KERNEL_OUT = KERNEL_OUT
    f41.XNUP_OUT = XNUP_OUT

    def logged_ipa_patch(s: str) -> str:
        new = patch_ipa_flush_only(s)
        diff = ''.join(difflib.unified_diff(
            s.splitlines(True), new.splitlines(True),
            'a/bsd/dev/hakios_ipa_v55.c', 'b/bsd/dev/hakios_ipa_v55.c',
        ))
        assert diff.count('-		if (batch_err && g_ipa.tx_ul_pending_tres > 0u) {') == 1
        assert diff.count('-	if (last_rc != 0 && g_ipa.tx_ul_pending_tres > 0u) {') == 1
        print('fix42: verified 2-hunk ipa-flush diff:\n' + diff)
        return new

    f41.f4.PATCHERS[Path('bsd/dev/hakios_ipa_v55.c')] = logged_ipa_patch
    f41.main()
    kb = KERNEL_OUT.read_bytes()
    pb = XNUP_OUT.read_bytes()
    print(f'FIX42 READY: kernel={len(kb)} B sha256={sha256(kb).hexdigest()}')
    print(f'FIX42 READY: xnup={len(pb)} B sha256={sha256(pb).hexdigest()}')


if __name__ == '__main__':
    main()
