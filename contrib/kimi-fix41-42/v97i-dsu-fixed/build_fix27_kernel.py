"""Build fix27 kernel (kernel-stage-cell-en3f-fix27.xnup) from fix26.

Merges safe SM8750 boot-arg wins verified in GIT-LINCC/nx789j-hakios-ios26:
1. Drops `dadagpu_preempt=0` -> restores hakios_dada_gpu.c default `dadagpu_preempt=1`
   (hardware dual-ring GPU preemption: Ring 0 exclusive to backboardd, Ring 1 everyone else;
    already verified smoother/fault-free on dada in g2k44/g2k45/g2k46; frees 18 B cmdline!).
2. Adds `tu-autotune=0` (legacy Turnip bandwidth mode; lower desktop latency on SM8750).
3. Keeps `dadagpu_mhz=900` thermal-safe cap (do NOT raise to 1100 MHz on fanless Xiaomi 15).
4. Reuses exact verified fix26 kernel binary (all 28 markers intact: zero-tearing flip ring,
   CL5 unlock + prime_rest, kern.hakios.untouched, read-only SMMU probe, ZC_META, sid=2 filter,
   4-sensor read-only M2 camera probe, mclkcc dump, cmd_db check, log noise cuts).

Note: `CA_DISABLE_FILTER_MERGING=1` is applied with 0 cmdline bytes via
`libdada-ca-filter.dylib` in `audio21-fix21.apfs`.
"""
from hashlib import sha256
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE_XNUP = OUT / 'kernel-stage-cell-en3f-fix26.xnup'
OUTPUT_XNUP = OUT / 'kernel-stage-cell-en3f-fix27.xnup'

sys.path.insert(0, str(HERE))
import build_fix4_kernel as f4  # noqa: E402


def main():
    entries = f4.unpack_payload(SOURCE_XNUP.read_bytes())
    flags, raw = entries['cmdline']
    tokens = raw.rstrip(b'\x00 ').decode('ascii').split()

    out_tokens = []
    dropped_preempt = False
    for tok in tokens:
        key = tok.split('=', 1)[0]
        if key == 'dadagpu_preempt':
            dropped_preempt = True
            continue
        if key == 'tu-autotune':
            continue
        if key == 'epoch':
            out_tokens.append(f'epoch={int(time.time())}')
            continue
        out_tokens.append(tok)

    assert dropped_preempt, 'expected dadagpu_preempt=0 in fix26 cmdline'
    out_tokens.append('tu-autotune=0')

    text = ' '.join(out_tokens)
    new_cmd = text.encode('ascii') + b'\x00'
    assert len(new_cmd) < 920, f'cmdline too long for loader prefix: {len(new_cmd)}'
    assert 'dadagpu_preempt=' not in text
    assert 'tu-autotune=0' in text
    assert 'dadacam_probe=1' in text

    entries['cmdline'] = (flags, new_cmd)
    payload = f4.pack_payload(entries)
    assert len(payload) <= f4.MAX_STAGE_SIZE
    OUTPUT_XNUP.write_bytes(payload)
    print(f'FIX27 cmdline ({len(new_cmd)}/920 B): dropped dadagpu_preempt=0 (-> default 1), added tu-autotune=0')
    print(f'WROTE {OUTPUT_XNUP} ({len(payload)} B, sha256={sha256(payload).hexdigest()})')


if __name__ == '__main__':
    main()
