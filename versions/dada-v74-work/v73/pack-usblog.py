from pathlib import Path
import tempfile, os, runpy, hashlib
if __name__=='__main__':
    w=Path(__file__).resolve().parent
    out=w.parents[1]/'outputs'
    os.chdir('G:/15系统/ios26-dada')
    tools=runpy.run_path('F:/15-ios-2/metal-encode-20261204/pack.py')
    ref=runpy.run_path('F:/dada-v64-work/pack-v64.py')
    unpack=tools['ctx']['unpack']
    src=out/'dada-v73-7core-usb.bin'
    assert hashlib.sha256(src.read_bytes()).hexdigest()=='a1124d98f74dccb21ce8ab57606f938c97b9e2136fc28c34cf8102e70a9c764e'
    orig=unpack(src)
    k=w/'dada-v73-usblog-kernel'
    data=k.read_bytes()
    assert b'v73 gemfail us=' in data and b'v73 gpu us=' in data
    with tempfile.TemporaryDirectory(dir=w) as td:
        p=Path(td)
        r=p/'ram.apfs'
        r.write_bytes(orig['ramdisk'])
        dest=w/'dada-v73-7core-usblog.bin'
        ref['pack_payload'](ref['PACKER'],unpack,k,data,r,orig['ramdisk'],orig['cmdline'].rstrip(b'\0').decode(),dest,p)
        assert unpack(dest)=={**orig,'kernel':data}
        print(hashlib.sha256(dest.read_bytes()).hexdigest())
