
from hashlib import sha256
import os
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory

def main():
    project = Path("G:/15系统/ios26-dada")
    work = Path("F:/dada-v65-work")
    out = Path("F:/dada-v65-out")
    source = Path("F:/dada-v64-bootfix-work/dada-v64-bootfix-usb.bin")
    metal_path = "/lib/RedwoodMetal.bundle/RedwoodMetal"
    metal = (work / "RedwoodMetal").read_bytes()
    assert b"adrenometal-v65-dada-perf" in metal
    os.chdir(project)
    reference = run_path("F:/dada-v64-work/pack-v64.py")
    tools = run_path("F:/15-ios-2/metal-encode-20261204/pack.py")
    unpack, inventory = (tools["ctx"][key] for key in ("unpack", "read_inventory"))

    out.mkdir(exist_ok=True)
    before = unpack(source)
    assert before["kernel"] == Path("F:/dada-v64-bootfix-work/dada-v64-kernel").read_bytes()
    assert b"bootcpu=2" in before["cmdline"]
    with TemporaryDirectory(dir=work / "tmp", prefix="pack-") as tmp:
        stage = Path(tmp)
        nodes, root, volume = inventory(before["ramdisk"], stage / "v64.apfs")
        assert b"adrenometal-v64-dada-perf" in nodes[metal_path][3]
        originals = {path: sha256(node[3]).digest() for path, node in nodes.items()
                     if path != metal_path and isinstance(node[3], bytes)}
        nodes[metal_path] = (*nodes[metal_path][:3], metal)
        ramdisk = tools["make_ram"](nodes, root, volume, stage)
        ramdisk_bytes = ramdisk.read_bytes()
        fixed, _, _ = inventory(ramdisk_bytes, stage / "v65-check.apfs")
        assert fixed[metal_path][3] == metal
        assert {path: sha256(node[3]).digest() for path, node in fixed.items()
                if path != metal_path and isinstance(node[3], bytes)} == originals

        kernel = stage / "kernel"
        kernel.write_bytes(before["kernel"])
        output = out / "dada-v65-usb.bin"
        ref_cmdline = before["cmdline"].rstrip(b"\0").decode("ascii")
        data = reference["pack_payload"](reference["PACKER"], unpack, kernel,
                before["kernel"], ramdisk, ramdisk_bytes, ref_cmdline, output, stage)
    print(f"{output}: {len(data)} bytes sha256={sha256(data).hexdigest()}")

if __name__ == "__main__":
    main()

