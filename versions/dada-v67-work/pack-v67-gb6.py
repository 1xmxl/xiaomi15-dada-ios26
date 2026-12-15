import os
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory


def main() -> None:
    os.chdir("G:/15系统/ios26-dada")
    ref = run_path("F:/dada-v64-work/pack-v64.py")
    tools = run_path("F:/15-ios-2/metal-encode-20261204/pack.py")
    unpack, read_inv = tools["ctx"]["unpack"], tools["ctx"]["read_inventory"]

    src_img = Path("F:/dada-v67-out/dada-v67-usb.bin")
    out_img = Path("F:/dada-v67-out/dada-v67-usb-gb6.bin")
    gb6_bin = Path("F:/dada-v67-work/dada-install-geekbench6").read_bytes()

    base = unpack(src_img)
    cmd = base["cmdline"].rstrip(b"\0").decode("ascii")
    assert "bootcpu=2" in cmd.split()

    with TemporaryDirectory(dir="F:/dada-v67-out", prefix="gb6-pack-") as td:
        stage = Path(td)
        nodes, root, volume = read_inv(base["ramdisk"], stage / "v67.apfs")
        nodes["/bin/dada-install-geekbench6"] = (0o100755, 0, 0, gb6_bin)
        rc_lines = [l for l in nodes["/etc/rc.jobs"][3].decode("ascii").splitlines() if l.strip()]
        if "/redwood/bin/dada-install-geekbench6" not in rc_lines:
            rc_lines.append("/redwood/bin/dada-install-geekbench6")
        nodes["/etc/rc.jobs"] = (*nodes["/etc/rc.jobs"][:3], ("\n".join(rc_lines) + "\n").encode("ascii"))
        ram = tools["make_ram"](nodes, root, volume, stage)
        kfile = stage / "kernel"
        kfile.write_bytes(base["kernel"])
        data = ref["pack_payload"](
            ref["PACKER"], unpack, kfile, base["kernel"], ram, ram.read_bytes(), cmd, out_img, stage
        )
    print(f"Packed {out_img}: {len(data)} B sha256={sha256(data).hexdigest()[:16]}")


if __name__ == "__main__":
    main()
