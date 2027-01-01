"""Build and return just the named files in one build-VM session."""
from io import BytesIO
from pathlib import Path
import shlex
import subprocess
import tarfile

WORK = Path(__file__).resolve().parent
KEY = Path.home() / '.ssh/LOCAL_BUILD_KEY'
KH = Path(r'C:\Users\LOCAL_USER\Documents\Codex\2026-12-29\read-thread-01a2b75e-5ecc-73f1-80ce\work\v99\vm.known_hosts')
HOST = 'BUILD_USER@BUILD_HOST'


def build(inputs, command, outputs):
    if isinstance(inputs, Path):
        payload = inputs.read_bytes()
    else:
        payload = BytesIO()
        with tarfile.open(fileobj=payload, mode='w:gz') as tf:
            for path in inputs:
                tf.add(path, path.name, recursive=False)
        payload = payload.getvalue()
    # /dev/shm is private to the SSH session on this VM. Keep build logs
    # on stderr, reserving stdout for the result archive.
    script = '''set -eu
tmp=$(mktemp -d /dev/shm/dada-build.XXXXXXXX)
cleanup() { python3 -c 'import shutil,sys; shutil.rmtree(sys.argv[1])' "$tmp"; }
trap cleanup EXIT
cd "$tmp"
export TMPDIR="$tmp" TMP="$tmp" TEMP="$tmp" CLANG_MODULE_CACHE_PATH="$tmp/modules" PYTHONDONTWRITEBYTECODE=1
tar xzf -
(
''' + command + '\n) >&2\ntar cf - -- ' + shlex.join(outputs)
    reply = subprocess.run(['ssh', '-T', '-o', 'UpdateHostKeys=no', '-i', str(KEY), '-o', f'UserKnownHostsFile={KH}',
                            '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=8',
                            '-o', 'BatchMode=yes', HOST, script],
                           input=payload, stdout=subprocess.PIPE, check=True)
    with tarfile.open(fileobj=BytesIO(reply.stdout), mode='r:') as tf:
        if tf.getnames() != list(outputs) or any(not m.isfile() or not m.size for m in tf):
            raise ValueError('unexpected build output')
        return {name: tf.extractfile(name).read() for name in outputs}


if __name__ == '__main__':
    name = 'v103/radio103-dual32-kernel'
    kernel = build(WORK/'v103-inputs.tgz', '''
ln -s ~/v103-build/kern/ios26-firehose.a .
ln -s ~/v103-build/kern/ios26-pthread.a .
LD64=/home/BUILD_USER/.cache/codex-dada-ios26-20261202/linker/bin/arm64-apple-darwin20.0.0-ld python3 link_v103.py
''', [name])[name]
    if kernel[:8] != bytes.fromhex('cffaedfe0c000001'):
        raise ValueError('unexpected kernel architecture')
    target = WORK / Path(name).name
    tmp = target.with_suffix('.new')
    tmp.write_bytes(kernel)
    tmp.replace(target)
