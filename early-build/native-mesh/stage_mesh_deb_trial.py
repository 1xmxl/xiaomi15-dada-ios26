"""Add the verified .deb and native trial tools to a temporary boot tree."""

from hashlib import sha256
from pathlib import Path
import shutil
import sys

from build_mesh_deb import CONTROL, read_deb, read_tar
from stage_mesh_registration import verify_executable


def stage(source, root, package_source=None):
    for directory in ("bin", "etc", "share"):
        (root / directory).mkdir(exist_ok=True)
    for name in ("mesh-deb-install", "mesh-deb-register"):
        binary = source / name
        verify_executable(binary)
        target = root / "bin" / name
        shutil.copyfile(binary, target)
        target.chmod(0o755)

    package_source = package_source or source
    package = (package_source / "mesh-present.deb").read_bytes()
    digest = sha256(package).hexdigest()
    if digest != (package_source / "SHA256SUMS.txt").read_text().split()[0]:
        raise ValueError("Unexpected package digest")
    control = read_tar(read_deb(package)["control.tar.gz"])
    if control.get("control", (None, None))[0] != CONTROL:
        raise ValueError("Unexpected .deb control metadata")
    (root / "share/mesh-present.deb").write_bytes(package)
    (root / "etc/rc.mesh-deb").write_text(
        "sleep 65\n"
        "/redwood/bin/mesh-deb-register --check\n"
        f"/redwood/bin/mesh-deb-install {digest}\n"
        "/redwood/bin/mesh-deb-install --probe-ramfs\n"
        "/redwood/bin/mesh-deb-register --register\n"
        "sleep 3\n"
        "/redwood/bin/mesh-deb-register --check\n"
        "/redwood/bin/mesh-deb-register --lookup-error\n"
        "/redwood/bin/hello_dyn MESH_DEB_TRIAL_COMPLETE\n",
        encoding="ascii",
        newline="\n",
    )


if __name__ == "__main__":
    stage(*(Path(arg) for arg in sys.argv[1:]))
