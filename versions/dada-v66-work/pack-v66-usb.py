
from hashlib import sha256
import os
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory

def main():
    os.chdir("G:/15系统/ios26-dada")
    source = Path("F:/dada-v65-out/dada-v65-usb.bin")
    assert sha256(source.read_bytes()).hexdigest() == "6cfe30149178d7efdbd3e2cddd970b9d433a2ba6310d3c384993b3d65e8d1781"
    stage_root = Path("F:/dada-v66-work")
    output = Path("F:/dada-v66-out/dada-v66-usb.bin")
    output.parent.mkdir(exist_ok=True)
    unpack = run_path("F:/15-ios-2/metal-encode-20261204/pack.py")["ctx"]["unpack"]
    pack = run_path("F:/dada-v64-work/pack-v64.py")
    original = unpack(source)
    kernel = stage_root / "dada-v66-kernel"
    kernel_bytes = kernel.read_bytes()
    assert kernel_bytes != original["kernel"]
    assert b"dadafasttime" in kernel_bytes
    with TemporaryDirectory(dir=stage_root, prefix="pack-") as tmp:
        stage = Path(tmp)
        ramdisk = stage / "ramdisk.apfs"
        ramdisk.write_bytes(original["ramdisk"])
        cmd = original["cmdline"].rstrip(b"\0").decode("ascii")
        assert "dadagpu_mhz=0" in cmd.split() and "dadacpu_khz=0" in cmd.split()
        data = pack["pack_payload"](pack["PACKER"], unpack, kernel, kernel_bytes,
            ramdisk, original["ramdisk"], cmd, output, stage)
        assert unpack(output)["cmdline"] == original["cmdline"]
    print(f"{output}: {len(data)} bytes sha256={sha256(data).hexdigest()}")

if __name__ == "__main__":
    main()

