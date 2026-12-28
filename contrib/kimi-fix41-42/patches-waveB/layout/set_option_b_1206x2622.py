"""Create a NEW .xnup copy configured for Option B (fbwidth=1206 fbheight=2622).

Leaves the input .xnup (e.g. kernel-stage-cell-en3f-fix7.xnup) completely untouched.

IMPORTANT CAVEAT:
- Switching to 1206x2622 changes UIKit logical width from 400 pt -> 402 pt.
- That RE-ENABLES the layout shifts inside v97i-dsu-fixed/dada_statusbar_clock.c
  (guarded on `width >= 401 && width <= 403`: left=-27 pt, right=+13 pt, lift=-8 pt).
- On the 1200x2670 panel, hakios_dada_scanout_present_slot() centers 1206x2622
  unscaled (cx=3 px cropped per side, dy=24 px black bars top/bottom).
"""
import argparse
from hashlib import sha256
from pathlib import Path
import sys
from time import time

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[1]
sys.path.insert(0, str(WORKSPACE / 'v97i-dsu-fixed'))
from build_from_pair import MAX_STAGE_SIZE, pack_payload, unpack_payload  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument('src_xnup', type=Path)
    p.add_argument('dst_xnup', type=Path)
    p.add_argument('--fb-island', choices=('0', '1'), default='0')
    p.add_argument('--dry-run', action='store_true')
    args = p.parse_args()

    if args.src_xnup.resolve() == args.dst_xnup.resolve():
        raise ValueError('Refusing to overwrite source xnup in place.')
    if 'fix7.xnup' in args.dst_xnup.name or 'fix8' in args.dst_xnup.name:
        raise ValueError('Refusing to write to active fix7/fix8 output name.')

    entries = unpack_payload(args.src_xnup.read_bytes())
    flags, raw = entries['cmdline']
    tokens = raw.rstrip(b'\x00 ').decode('ascii').split()
    updates = {
        'fbwidth': '1206',
        'fbheight': '2622',
        'fb_island': args.fb_island,
        'epoch': str(int(time())),
    }
    out_tokens, seen = [], set()
    for tok in tokens:
        key = tok.split('=', 1)[0]
        if key in updates:
            if key not in seen:
                out_tokens.append(f'{key}={updates[key]}')
                seen.add(key)
        else:
            out_tokens.append(tok)
    for k, v in updates.items():
        if k not in seen:
            out_tokens.append(f'{k}={v}')
    new_cmd = ' '.join(out_tokens).encode('ascii') + b'\x00'
    print(f'cmdline ({len(new_cmd)} B / 933 max): {new_cmd.rstrip(b"\\x00").decode()}')
    if len(new_cmd) >= 933:
        raise ValueError(f'cmdline too long: {len(new_cmd)} >= 933')

    entries['cmdline'] = (flags, new_cmd)
    payload = pack_payload(entries)
    if len(payload) > MAX_STAGE_SIZE:
        raise ValueError(f'Stage too large: {len(payload)} > {MAX_STAGE_SIZE}')
    if args.dry_run:
        print(f'DRY RUN OK (would write {len(payload)} bytes to {args.dst_xnup})')
        return
    args.dst_xnup.write_bytes(payload)
    print(f'WROTE {args.dst_xnup} ({len(payload)} bytes, sha256={sha256(payload).hexdigest()})')


if __name__ == '__main__':
    main()
