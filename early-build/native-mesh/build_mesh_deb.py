"""Build and independently read back a single-app Procursus-format package."""

from hashlib import md5
from io import BytesIO
from pathlib import Path
import gzip
import sys
import tarfile
import tempfile

from verify_present_bundle import verify_bundle

PREFIX = "var/jb/Applications/MeshPresent.app"
CONTROL = b"""Package: com.dada.meshpresent.debtrial
Name: Mesh Present
Version: 1.1.0
Architecture: iphoneos-arm64
Maintainer: dada project
Section: Utilities
Description: Mesh Present Metal display test for the dada development image.
"""


def tar_gzip(entries):
    data = BytesIO()
    with tarfile.open(fileobj=data, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, (payload, mode) in sorted(entries.items()):
            info = tarfile.TarInfo("./" + name)
            info.size = len(payload)
            info.mode = mode
            tar.addfile(info, BytesIO(payload))
    return gzip.compress(data.getvalue(), mtime=0)


def ar_member(name, payload):
    header = f"{name:<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(payload):<10}`\n"
    return header.encode("ascii") + payload + (b"\n" if len(payload) % 2 else b"")


def read_deb(blob):
    stream = BytesIO(blob)
    assert stream.read(8) == b"!<arch>\n"
    members = {}
    for expected in ("debian-binary", "control.tar.gz", "data.tar.gz"):
        header = stream.read(60)
        assert header[58:] == b"`\n"
        assert header[:16].strip().rstrip(b"/").decode() == expected
        size = int(header[48:58])
        data = stream.read(size)
        assert len(data) == size
        if size % 2:
            assert stream.read(1) == b"\n"
        members[expected] = data
    assert not stream.read(1) and members["debian-binary"] == b"2.0\n"
    return members


def read_tar(data):
    entries = {}
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as tar:
        for entry in tar:
            assert entry.isfile() and entry.name.startswith("./")
            assert entry.uid == entry.gid == 0
            name = entry.name[2:]
            assert name not in entries
            entries[name] = (tar.extractfile(entry).read(), entry.mode)
    return entries


def build(app, output):
    verify_bundle(app)
    files = {
        f"{PREFIX}/{path.relative_to(app).as_posix()}":
            (path.read_bytes(), 0o755 if path.name == "MeshPresent" else 0o644)
        for path in app.rglob("*") if path.is_file()
    }
    checksums = "".join(f"{md5(data, usedforsecurity=False).hexdigest()}  {name}\n"
                        for name, (data, _) in sorted(files.items())).encode("ascii")
    control = {"control": (CONTROL, 0o644), "md5sums": (checksums, 0o644)}
    blob = b"!<arch>\n" + b"".join(ar_member(name, payload) for name, payload in (
        ("debian-binary", b"2.0\n"),
        ("control.tar.gz", tar_gzip(control)),
        ("data.tar.gz", tar_gzip(files)),
    ))
    members = read_deb(blob)
    assert read_tar(members["control.tar.gz"]) == control
    extracted = read_tar(members["data.tar.gz"])
    assert extracted == files
    with tempfile.TemporaryDirectory() as directory:
        installed = Path(directory) / app.name
        for name, (data, mode) in extracted.items():
            path = installed / name.removeprefix(PREFIX + "/")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            path.chmod(mode)
        verify_bundle(installed)
    output.write_bytes(blob)
    print(f"Verified {len(files)} packaged files and the extracted app signature")


if __name__ == "__main__":
    build(*(Path(arg) for arg in sys.argv[1:]))
