"""Update the known 12 GiB iOS 26 DSU system image using verified loader writes."""
import argparse
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from run_dada_trial import cmd, verify, wait_for

MIB = 1 << 20
SLOT = 12 << 30
BEFORE = '5ad1d8bfe55e7efeed2ed9550cb8c6135b5716b2a0afe235e8049859b591301d'
AFTER = '1844cb6337e60df780b47bde09b23b54a07eb7ac1ef6f2e649cfc821f96e21ee'
LOADER = 'f83fc0765fa5ae2fc3789e95efcaa1f8083aff47caa3486b395f34c30596903b'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fastboot', type=Path)
    parser.add_argument('serial')
    parser.add_argument('loader', type=Path)
    parser.add_argument('base', type=Path)
    parser.add_argument('target', type=Path)
    parser.add_argument('blocks', type=Path)
    parser.add_argument('earlier_loader_log', type=Path)
    args = parser.parse_args()
    verify(args.loader, LOADER)
    verify(args.base, BEFORE)
    verify(args.target, AFTER)
    assert args.target.stat().st_size == args.base.stat().st_size
    indices = [int(n) for n in args.blocks.read_text().split()]
    assert indices == sorted(set(indices)) and len(indices) == 154 and indices[0] == 0
    assert (indices[-1] + 1) * MIB < args.target.stat().st_size

    def fb(*parts, timeout=30):
        return cmd(args.fastboot, '-s', 'xnuloader', *parts, timeout=timeout)

    entries = cmd(args.fastboot, 'devices')
    if not re.search(r'^xnuloader\s', entries, re.M):
        product = cmd(args.fastboot, '-s', args.serial, 'getvar', 'product')
        assert 'product: dada' in product
        print(cmd(args.fastboot, '-s', args.serial, 'boot', args.loader), flush=True)
        wait_for(args.fastboot, 'xnuloader', 75)
    result = fb('getvar', 'result')
    assert 'result: running' not in result
    pattern = r'system_gsi (\d+) bytes in (\d+) extents, the first at sector ([0-9a-f]+)'
    expected = set(re.findall(pattern, args.earlier_loader_log.read_bytes().decode(errors='replace')))
    assert len(expected) == 1
    with TemporaryDirectory(prefix='dada-dsu-patch-', dir=args.blocks.parent) as temp:
        patch = Path(temp) / 'chunk.bin'
        fb('oem', 'dsu')
        fb('oem', 'log')
        fb('get_staged', patch)
        assert set(re.findall(pattern, patch.read_bytes().decode(errors='replace'))) == expected
        total, _, sector = next(iter(expected))
        assert int(total) == SLOT
        offset = int(sector, 16) * 512
        fb('oem', 'read', 'userdata', f'{offset:x}', '1000')
        fb('get_staged', patch)
        with args.base.open('rb') as old, args.target.open('rb') as updated:
            assert patch.read_bytes() in (old.read(4096), updated.read(4096)), 'different DSU system header'
            groups = []
            for index in indices:
                if groups and groups[-1][-1] + 1 == index and len(groups[-1]) < 8:
                    groups[-1].append(index)
                else:
                    groups.append([index])
            for number, group in enumerate(groups, 1):
                start = group[0] * MIB
                updated.seek(start)
                chunk = updated.read(len(group) * MIB)
                assert len(chunk) == len(group) * MIB
                patch.write_bytes(chunk)
                fb('oem', 'dsu', 'patch', f'{start:x}')
                fb('stage', patch, timeout=75)
                print(f'Verified readback {number}/{len(groups)}: {len(group)} MiB at {group[0]} MiB', flush=True)
        fb('oem', 'read', 'userdata', f'{offset:x}', '1000')
        fb('get_staged', patch)
        with args.target.open('rb') as updated:
            assert patch.read_bytes() == updated.read(4096)
    print('DSU update and header readback verified.', flush=True)


if __name__ == '__main__':
    main()

