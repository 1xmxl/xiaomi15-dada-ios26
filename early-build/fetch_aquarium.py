"""Fetch only the assets required by the upstream WebGL Aquarium."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha1
import json
from pathlib import Path
import subprocess
import sys

REPO = 'WebGLSamples/WebGLSamples.github.io'
TREES = {
    'aquarium': 'f657b00f4477c708c40b637528cdd87c0c6b141b',
    'tdl': '263105b1cb449d552b7f3db2101eef246f7443a6',
    'khronos': '356ce874d48b844afa32a1a339d3c98814c1d3e5',
    'jquery-ui-1.8.2.custom': '4c8421f5852ccf3e8d8bcf8db25d9372c0f9565f',
}
AQUARIUM = {
    'aquarium.html', 'aquarium-config.js', 'aquarium-common.js', 'aquarium.js', 'readme.txt',
}


def get(url):
    return subprocess.check_output([
        'curl.exe', '--ssl-revoke-best-effort', '--fail', '--silent', '--show-error',
        '--location', '--connect-timeout', '8', '--max-time', '12', url,
    ])


def main():
    target = Path(sys.argv[1])
    api = f'https://api.github.com/repos/{REPO}'
    repository = json.loads(get(api))
    branch = repository['default_branch']
    entries = {}
    for base, tree in TREES.items():
        data = json.loads(get(f'{api}/git/trees/{tree}?recursive=1'))
        assert not data['truncated'], base
        for item in data['tree']:
            if item['type'] != 'blob':
                continue
            name = item['path']
            if base == 'aquarium' and name not in AQUARIUM and not name.startswith(('assets/', 'static_assets/')):
                continue
            if base == 'khronos' and name != 'webgl-debug.js':
                continue
            if base == 'jquery-ui-1.8.2.custom' and not (
                name.startswith('css/ui-lightness/') or name.endswith('.min.js')
            ):
                continue
            entries[f'{base}/{name}'] = item['sha']

    def save(pair):
        name, expected = pair
        path = target / name

        def digest(raw):
            return sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()

        if path.is_file() and digest(path.read_bytes()) == expected:
            return
        for url in (f'https://webglsamples.org/{name}',
                    f'https://cdn.jsdelivr.net/gh/{REPO}@{branch}/{name}',
                    f'https://raw.githubusercontent.com/{REPO}/{branch}/{name}'):
            try:
                raw = get(url)
            except subprocess.CalledProcessError:
                continue
            if digest(raw) == expected:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
                return
        raise OSError(f'Could not verify {name} from the upstream mirrors')

    print(f'{len(entries)} original files', flush=True)
    with ThreadPoolExecutor(max_workers=12) as pool:
        for _ in pool.map(save, entries.items()):
            pass
    (target / 'source-blobs.json').write_text(json.dumps(entries, sort_keys=True, indent=2))
    print(target / 'aquarium/aquarium.html', flush=True)


if __name__ == '__main__':
    main()

