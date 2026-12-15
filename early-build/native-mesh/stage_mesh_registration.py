"""Stage a single-app LaunchServices diagnostic in the temporary boot volume."""

from pathlib import Path
import shutil
import struct
import sys

from verify_present_bundle import verify_bundle


def verify_executable(path):
    data = path.read_bytes()
    magic, cpu, subtype, kind, count, size = struct.unpack_from("<6I", data)
    if (magic, cpu, subtype, kind) != (0xfeedfacf, 0x100000c, 0x80000002, 2):
        raise ValueError(f"Expected an iOS arm64e PAC00 executable: {path}")

    offset = 32
    commands = {}
    for _ in range(count):
        command, length = struct.unpack_from("<II", data, offset)
        if length < 8 or offset + length > 32 + size:
            raise ValueError(f"Invalid load command: {path}")
        commands[command] = offset
        if command == 0xc:  # LC_LOAD_DYLIB
            (name_offset,) = struct.unpack_from("<I", data, offset + 8)
            name = data[offset + name_offset:offset + length].split(b"\0", 1)[0]
            if not name.startswith((b"/System/Library/Frameworks/", b"/usr/lib/")):
                raise ValueError(f"Unexpected runtime library {name!r}: {path}")
        offset += length

    required = {0x1d, 0x32, 0x80000034}  # signature, build version, chained fixups
    if offset != 32 + size or not required.issubset(commands):
        raise ValueError(f"Incomplete arm64e executable: {path}")
    platform, minimum = struct.unpack_from("<II", data, commands[0x32] + 8)
    if platform != 2 or minimum > 0x1a0602:
        raise ValueError(f"Incompatible iOS deployment target: {path}")


def stage(host, root, executable):
    source_app = host / "artifacts/performance-rpc-fixed/app-review/MeshPresent.app"
    verify_bundle(source_app)
    verify_executable(executable)

    destination = root / "Applications/MeshPresent.app"
    shutil.copytree(source_app, destination)
    (destination / "MeshPresent").chmod(0o755)
    verify_bundle(destination)

    program = "/redwood/bin/mesh-register"
    mesh_register = root / "bin/mesh-register"
    if mesh_register.exists():
        raise FileExistsError(mesh_register)
    shutil.copyfile(executable, mesh_register)
    mesh_register.chmod(0o755)
    registration = root / "etc/rc.mesh-registration"
    registration.write_text(
        f"{program} --self-test\n"
        "sleep 65\n"
        f"{program} --check\n"
        f"{program} --register\n"
        "sleep 3\n"
        f"{program} --check\n"
        "/redwood/bin/hello_dyn MESH_REGISTRATION_COMPLETE\n",
        encoding="utf-8",
        newline="\n",
    )


if __name__ == "__main__":
    stage(*(Path(arg) for arg in sys.argv[1:]))
