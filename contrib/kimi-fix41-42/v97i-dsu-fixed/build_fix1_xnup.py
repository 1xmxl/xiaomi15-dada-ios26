"""Clone kernel-stage-cell-en3f-ap-d15-m5.xnup with zero-copy scanout and balanced CPU profile."""
from hashlib import sha256
from pathlib import Path
from time import time

from build_from_pair import MAX_STAGE_SIZE, pack_payload, unpack_payload

OUT = Path(__file__).resolve().parent.parent / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
BASE = OUT / 'kernel-stage-cell-en3f-ap-d15-m5.xnup'
DEST = OUT / 'kernel-stage-cell-en3f-fix1.xnup'

UPDATES = {
    'dadascan_zc': '1',
    'dadacpu_profile': '0',
    'exec_deny': 'PerfPowerServices,powerlogHelperd',
    'epoch': str(int(time())),
}


def main():
    entries = unpack_payload(BASE.read_bytes())
    flags, raw = entries['cmdline']
    tokens = raw.rstrip(b'\x00 ').decode('ascii').split()
    out_tokens = []
    seen = set()
    for tok in tokens:
        key = tok.split('=', 1)[0]
        if key == 'caenv':
            out_tokens.append(tok)
            continue
        if key in UPDATES:
            if key not in seen:
                out_tokens.append(f'{key}={UPDATES[key]}')
                seen.add(key)
        else:
            out_tokens.append(tok)
    for k, v in UPDATES.items():
        if k not in seen:
            out_tokens.append(f'{k}={v}')
    new_cmd = ' '.join(out_tokens).encode('ascii') + b'\x00'
    print(f'Old cmdline len={len(raw)} bytes, new cmdline len={len(new_cmd)} bytes (limit: {1024 - 91})')
    if len(new_cmd) + 91 >= 1024:
        raise ValueError(f'New cmdline too long: {len(new_cmd)} + 91 >= 1024')
    entries['cmdline'] = (flags, new_cmd)
    payload = pack_payload(entries)
    if len(payload) > MAX_STAGE_SIZE:
        raise ValueError(f'Stage too large: {len(payload)}')
    DEST.write_bytes(payload)
    print(f'WROTE {DEST} ({len(payload)} bytes, sha256={sha256(payload).hexdigest()})')
    print('CMDLINE:', new_cmd.rstrip(b'\x00').decode('ascii'))


if __name__ == '__main__':
    main()
